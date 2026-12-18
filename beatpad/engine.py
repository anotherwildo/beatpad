"""Sequencer and mixer. `render(n)` produces the next n stereo frames and is
called from the audio callback, so step timing is sample-accurate."""
from __future__ import annotations

import math
import queue
import threading

import numpy as np

from . import analog, sounds
from .model import MAX_RATCHET, N_INST, N_PATTERNS, REPEAT_RATES, Project

SR = sounds.SR
MAX_VOICES = 64
FADE = 96               # samples (2 ms) used when a sound is choked
FLAM = int(SR * 0.018)  # the 909's flam: a soft grace hit, then the full hit 18 ms later
CLICK = N_INST          # voice number used for the metronome click
COUNT_IN_STEPS = 16     # one bar of 16ths
# Dynamic articulation (as on the Alesis SR-16): softer hits play a darker
# version of the sound. Velocity layers from hardest to softest, each a
# moving-average low-pass of this many samples.
ARTIC_WIDTHS = (1, 3, 6, 12)


def artic_layer(vel: int) -> int:
    """Which articulation layer a velocity plays (0 = brightest)."""
    if vel >= 112:
        return 0
    if vel >= 80:
        return 1
    if vel >= 48:
        return 2
    return 3


def soften(x: np.ndarray, width: int) -> np.ndarray:
    """Causal moving average over `width` samples (a gentle low-pass)."""
    if width <= 1:
        return x
    c = np.concatenate([np.zeros(width, np.float64), np.cumsum(x, dtype=np.float64)])
    return ((c[width:] - c[:-width]) / width).astype(np.float32)


def click_sound(accent: bool) -> np.ndarray:
    t = np.arange(int(SR * 0.03)) / SR
    f = 1600.0 if accent else 1100.0
    return (np.sin(2 * np.pi * f * t) * np.exp(-t / 0.006) * 0.5).astype(np.float32)


class Voice:
    __slots__ = ("inst", "buf", "pos", "gl", "gr", "choke_in")

    def __init__(self, inst, buf, pos, gl, gr):
        self.inst, self.buf, self.pos, self.gl, self.gr = inst, buf, pos, gl, gr
        self.choke_in = None  # samples from block start until a choke fade begins


def shape(raw: np.ndarray, tune: float, decay: float) -> np.ndarray:
    """Apply tuning (resampling) and decay (shorten with a fade) to a sound."""
    x = raw
    if abs(tune) > 1e-3 and len(x) > 1:
        ratio = 2 ** (tune / 12)
        n = max(1, int(len(x) / ratio))
        x = np.interp(np.arange(n) * ratio, np.arange(len(x)), x).astype(np.float32)
    if decay < 0.999:
        n = max(64, int(len(x) * decay))
        x = x[:n].copy()
        f = max(32, int(n * 0.35))
        x[-f:] *= np.linspace(1, 0, f, dtype=np.float32) ** 2
    return x


class Engine:
    def __init__(self, project: Project, seed: int | None = None):
        self.p = project
        self.raw: list[np.ndarray] = [np.zeros(1, np.float32)] * N_INST
        self.bufs: list[np.ndarray] = [np.zeros(1, np.float32)] * N_INST
        self.lock_bufs: dict[tuple, np.ndarray] = {}   # sounds re-tuned/shortened/softened
        self.clicks = (click_sound(True), click_sound(False))
        self.voices: list[Voice] = []
        self.live: queue.Queue = queue.Queue()
        self.midi_out: queue.Queue = queue.Queue()  # (inst, velocity)
        self.rng = np.random.default_rng(seed)
        self.playing = False
        self.recording = False
        self.step = 0            # pattern step that played last
        self.tick = 0            # steps played since the pattern started (for track lengths)
        self.last_tick = 0
        self.countdown = 0.0     # samples until the next step
        self.next_step = 0
        self.queued_pattern: int | None = None
        self.chain_pos = 0
        self.fill_held = False   # fill pad/button is down
        self.fill_req = False    # a fill was asked for and hasn't started yet
        self.in_fill = False
        self.main_pattern = 0    # the pattern a fill returns to
        self.skip: set = set()   # (inst, step) already played live while recording
        self.after_fill: int | None = None   # A/B: the variation to go to after the fill
        self.in_intro = False
        self.after_intro = 0
        self.in_outro = False
        self.outro_req = False
        self.before_outro = 0
        self.counting = 0        # count-in steps still to go
        # note repeat: pads held down (key -> [inst, vel, lk, next due sample])
        self.repeat_on = False
        self.held: dict = {}
        self.clock_pos = 0.0     # samples rendered since play started
        # MIDI clock: follow another app's clock (e.g. the Ouroboros looper)
        self.follow = False
        self.ext_ticks = 0       # clock ticks since Start (24 per beat)
        self.ext_fired = 0       # steps played since Start
        self.ext_bpm = 0.0
        self._tick_times: list[float] = []
        self.lock = threading.Lock()
        for i in range(N_INST):
            self.load_sound(i)

    # ------------------------------------------------------------ sounds
    def load_sound(self, i: int) -> None:
        inst = self.p.kit[i]
        if inst.sample:
            try:
                self.raw[i] = sounds.load_wav(inst.sample)
            except (OSError, ValueError):
                inst.sample = ""
                self.raw[i] = self._builtin(i)
        else:
            self.raw[i] = self._builtin(i)
        self.reshape(i)

    def _builtin(self, i: int) -> np.ndarray:
        v = self.p.kit[i].voice
        if v:
            try:
                return analog.voice(v)
            except KeyError:
                self.p.kit[i].voice = ""
        return sounds.builtin(i)

    def reshape(self, i: int) -> None:
        inst = self.p.kit[i]
        self.bufs[i] = shape(self.raw[i], inst.tune, inst.decay)
        self.lock_bufs = {k: v for k, v in self.lock_bufs.items() if k[0] != i}
        if inst.dynamic:
            for k in range(1, len(ARTIC_WIDTHS)):
                self.buf_for(i, None, k)

    def buf_for(self, i: int, lk: dict | None, layer: int = 0) -> np.ndarray:
        """The sound for instrument i, re-tuned / shortened by a step's settings
        and softened for its articulation layer."""
        plain = not lk or (not lk.get("tune") and lk.get("decay") is None)
        if plain and layer == 0:
            return self.bufs[i]
        inst = self.p.kit[i]
        lk = lk or {}
        tune = round(inst.tune + float(lk.get("tune", 0.0)), 2)
        decay = round(float(lk["decay"]) if lk.get("decay") is not None else inst.decay, 2)
        key = (i, tune, decay, layer)
        b = self.lock_bufs.get(key)
        if b is None:
            b = self.lock_bufs[key] = shape(soften(self.raw[i], ARTIC_WIDTHS[layer]), tune, decay)
        return b

    def prepare(self, pattern=None) -> None:
        """Work out the step-tuned sounds now, so the audio thread doesn't have to."""
        pats = [pattern] if pattern is not None else self.p.patterns
        for pat in pats:
            for (i, _), lk in list(pat.locks.items()):
                for k in (range(len(ARTIC_WIDTHS)) if self.p.kit[i].dynamic else (0,)):
                    self.buf_for(i, lk, k)

    # --------------------------------------------------------- transport
    def play(self, count_in: bool = False, intro: bool = True) -> None:
        """Start from the top: the intro if there is one, after a bar of
        count-in clicks if asked for."""
        with self.lock:
            self._restore()
            self.in_fill = self.fill_req = False
            self.after_fill = None
            if self.p.song_mode and self.p.chain:
                self.chain_pos = 0
                self.p.current = self.p.chain[0]
            start = self.p.current
            if intro and 0 <= self.p.intro < N_PATTERNS and self.p.intro != start:
                self.after_intro = start
                self.p.current = self.p.intro
                self.in_intro = True
            self.counting = COUNT_IN_STEPS if count_in and not self.follow else 0
            self.next_step = 0
            self.tick = self.last_tick = 0
            self.countdown = 0.0
            self.clock_pos = 0.0
            self.skip.clear()
            self.playing = True

    def _restore(self) -> None:
        """Leave a fill, intro or outro: back to the pattern it stood in for."""
        if self.in_fill:
            self.p.current = self.main_pattern
        if self.in_intro:
            self.p.current = self.after_intro
        if self.in_outro:
            self.p.current = self.before_outro
        self.in_fill = self.in_intro = self.in_outro = self.outro_req = False

    def clock(self, kind: str, value: int = 0, now: float | None = None) -> None:
        """MIDI clock in: "tick", "start", "stop", "continue" or "spp" (16ths).
        Only acts while following."""
        if not self.follow:
            return
        if kind == "tick":
            self.ext_ticks += 1
            if now is not None:
                self._tick_times.append(now)
                del self._tick_times[:-48]
                if len(self._tick_times) >= 12:
                    span = self._tick_times[-1] - self._tick_times[0]
                    if span > 0:
                        bpm = 60.0 / (span / (len(self._tick_times) - 1) * 24)
                        bpm = round(bpm, 1)
                        if abs(bpm - round(bpm)) <= 0.15:
                            bpm = float(round(bpm))
                        if abs(bpm - self.ext_bpm) >= 0.3:
                            self.ext_bpm = bpm
        elif kind == "start":
            self.ext_ticks = self.ext_fired = 0
            self.play()
        elif kind == "continue":
            with self.lock:
                self.playing = True
        elif kind == "stop":
            self.stop()
        elif kind == "spp":
            self.ext_ticks = value * 6
            self.ext_fired = value
            self.next_step = value % max(1, self.p.patterns[self.p.current].length)

    def stop(self) -> None:
        self.playing = False
        self.recording = False
        self.counting = 0
        self._restore()
        self.fill_req = False
        self.after_fill = None

    def request_stop(self) -> bool:
        """Stop pressed: play the outro first if there is one (True), else stop
        now (False). A second press while the outro is coming stops at once."""
        if (self.playing and 0 <= self.p.outro < N_PATTERNS and not self.in_outro
                and not self.outro_req and not self.counting):
            self.outro_req = True
            return True
        self.stop()
        return False

    def switch_variation(self) -> bool:
        """SR-16 style A/B: play the pattern's fill, then carry on with its other
        variation (straight away if stopped; at the bar end if it has no fill)."""
        base = self.main_pattern if self.in_fill else self.p.current
        target = self.p.patterns[base].pair
        if not 0 <= target < N_PATTERNS:
            return False
        if not self.playing:
            self.p.current = target
            return True
        if self.in_fill:
            self.after_fill = target
            return True
        f = self.p.patterns[base].fill
        if 0 <= f < N_PATTERNS and f != base:
            self.fill_req = True
            self.after_fill = target
        else:
            self.queued_pattern = target
        return True

    def variation(self) -> str:
        """'A' or 'B' for the pattern playing (the lower number of a pair is A),
        '' if it has no other variation."""
        n = self.main_pattern if self.in_fill else self.p.current
        b = self.p.patterns[n].pair
        return "" if b < 0 else ("A" if n < b else "B")

    def queue_pattern(self, n: int) -> None:
        """Switch pattern at the end of the current bar (or now if stopped)."""
        if self.playing:
            self.queued_pattern = n
        else:
            self.p.current = n

    def fill_press(self) -> None:
        """Play the pattern's fill from the next bar, for as long as it's held."""
        self.fill_held = True
        if self.playing and not self.in_fill:
            self.fill_req = True

    def fill_release(self) -> None:
        self.fill_held = False

    def hit(self, inst: int, vel: int, lk: dict | None = None, key=None) -> None:
        """Pad played live (thread-safe). `lk`: play it with a step's settings.
        `key`: the pad, if its release will follow (for note repeat)."""
        self.live.put(("hit", inst, vel, lk, key))

    def release(self, key) -> None:
        """A pad given to hit() as `key` was let go."""
        self.live.put(("release", key))

    def repeat_interval(self) -> float:
        """Samples between note repeats (straight, ignoring swing)."""
        base = SR * 60.0 / max(20.0, self.tempo()) / 4
        return base * REPEAT_RATES.get(self.p.repeat_rate, 1.0)

    def track_step(self, i: int) -> int:
        """Step that instrument i played last (each sound can loop at its own length)."""
        pat = self.p.patterns[self.p.current]
        return self.last_tick % pat.length_of(i)

    # ------------------------------------------------------------ helpers
    def _audible(self, i: int) -> bool:
        kit = self.p.kit
        if any(k.solo for k in kit):
            return kit[i].solo
        return not kit[i].mute

    def _click(self, offset: int, accent: bool) -> None:
        g = 0.6
        self.voices.append(Voice(CLICK, self.clicks[0 if accent else 1], -offset, g, g))

    def _trigger(self, i: int, vel: int, offset: int, lk: dict | None = None,
                 boost: float = 1.0) -> None:
        inst = self.p.kit[i]
        layer = artic_layer(min(127, int(vel * boost))) if inst.dynamic else 0
        buf = self.buf_for(i, lk, layer)
        if inst.choke:
            for v in self.voices:
                if (v.inst != i and v.inst < N_INST and self.p.kit[v.inst].choke == inst.choke
                        and -v.pos <= offset and v.choke_in is None):
                    v.choke_in = offset
        g = inst.level * (vel / 127.0) ** 1.4 * boost
        ang = (inst.pan + 1) * math.pi / 4
        self.voices.append(Voice(i, buf, -offset,
                                 g * math.cos(ang) * 1.41, g * math.sin(ang) * 1.41))
        if len(self.voices) > MAX_VOICES:
            self.voices.pop(0)
        self.midi_out.put((i, min(127, int(vel * boost))))

    def tempo(self) -> float:
        return self.ext_bpm if self.follow and self.ext_bpm > 0 else self.p.bpm

    def _step_len(self, step: int) -> float:
        base = SR * 60.0 / max(20.0, self.tempo()) / 4
        sw = max(0.0, min(0.5, self.p.swing))
        return base * (1 + sw if step % 2 == 0 else 1 - sw)

    def _advance_bar(self) -> bool | None:
        """At the end of a bar: end the intro, start or end a fill, start the
        outro, take a queued pattern or move along the song. Returns True if a
        different pattern starts, None if it's time to stop (the outro ended)."""
        before = self.p.current
        if self.in_outro:
            return None
        if self.in_intro:
            self.in_intro = False
            self.p.current = self.after_intro
            if not self.outro_req:
                return self.p.current != before
        switched = False
        if self.in_fill:
            if self.fill_held:
                return False                       # keep playing the fill
            self.in_fill = False
            if self.after_fill is not None:
                self.p.current = self.after_fill
                self.after_fill = None
                switched = True
            else:
                self.p.current = self.main_pattern
        elif self.fill_req and not self.outro_req:
            self.fill_req = False
            f = self.p.patterns[self.p.current].fill
            if 0 <= f < N_PATTERNS and f != self.p.current:
                self.main_pattern = self.p.current
                self.p.current = f
                self.in_fill = True
                return True
            if self.after_fill is not None:        # no fill after all: switch now
                self.p.current = self.after_fill
                self.after_fill = None
                switched = True
        if self.outro_req:
            self.outro_req = False
            if 0 <= self.p.outro < N_PATTERNS:
                self.before_outro = self.p.current
                self.p.current = self.p.outro
                self.in_outro = True
                return True
            return None
        if switched:
            return self.p.current != before
        if self.queued_pattern is not None:
            self.p.current = self.queued_pattern
            self.queued_pattern = None
        elif self.p.song_mode and self.p.chain:
            self.chain_pos = (self.chain_pos + 1) % len(self.p.chain)
            self.p.current = self.p.chain[self.chain_pos]
        return self.p.current != before

    def _fire(self, offset: int) -> None:
        pat = self.p.patterns[self.p.current]
        boost = 1.0 + max(0.0, min(1.0, self.p.accent_amount)) if pat.accent[self.step] else 1.0
        step_len = self._step_len(self.step)
        for i in range(N_INST):
            s = self.tick % pat.length_of(i)
            vel = int(pat.steps[i, s])
            if not vel:
                continue
            if (i, s) in self.skip:
                self.skip.discard((i, s))
                continue
            if not self._audible(i):
                continue
            lk = pat.locks.get((i, s))
            if not lk:
                self._trigger(i, vel, offset, None, boost)
                continue
            if lk.get("prob", 100) < 100 and self.rng.random() * 100 >= lk["prob"]:
                continue
            n = max(1, min(MAX_RATCHET, int(lk.get("ratchet", 1))))
            for k in range(n):
                at = offset + int(k * step_len / n)
                v = vel if k == 0 else max(1, int(vel * (0.9 - 0.08 * k)))
                if k == 0 and lk.get("flam"):
                    self._trigger(i, max(1, int(vel * 0.55)), at, lk, boost)
                    at += FLAM
                self._trigger(i, v, at, lk, boost)

    def _record(self, inst: int, vel: int, lk: dict | None = None) -> None:
        if self.counting or self.in_intro or self.in_outro:
            return
        pat = self.p.patterns[self.p.current]
        if self.countdown > self._step_len(self.step) / 2:
            t = self.last_tick                 # closer to the step that just played
            s = t % pat.length_of(inst)
        else:
            t = self.tick                      # closer to the coming step
            s = t % pat.length_of(inst)
            self.skip.add((inst, s))
        pat.steps[inst, s] = max(1, min(127, vel))
        if lk and lk.get("tune"):
            pat.set_lock(inst, s, tune=float(lk["tune"]))

    # ------------------------------------------------------------- render
    def render(self, n: int) -> np.ndarray:
        out = np.zeros((n, 2), np.float32)
        with self.lock:
            while not self.live.empty():
                ev = self.live.get_nowait()
                if ev[0] == "release":
                    self.held.pop(ev[1], None)
                    continue
                _, inst, vel, lk, key = ev
                self._trigger(inst, vel, 0, lk)
                if self.playing and self.recording:
                    self._record(inst, vel, lk)
                if key is not None:
                    iv = self.repeat_interval()
                    due = (math.floor(self.clock_pos / iv) + 1) * iv if self.playing \
                        else self.clock_pos + iv
                    self.held[key] = [inst, vel, lk, due]
            self._repeats(n)
            if self.playing:
                pos = 0.0
                while True:
                    if self.countdown <= 0 and self.follow:
                        # stay locked to the clock: wait when a step ahead,
                        # catch up when two behind (6 ticks per 16th step)
                        due = self.ext_ticks // 6
                        if self.ext_fired > due:
                            self.countdown = 32.0
                        elif due - self.ext_fired >= 2:
                            self.ext_fired = due
                    if self.countdown <= 0 and self.counting:
                        k = COUNT_IN_STEPS - self.counting
                        if k % 4 == 0:
                            self._click(int(pos), k == 0)
                        self.counting -= 1
                        self.countdown += self._step_len(k)
                    elif self.countdown <= 0:
                        if self.follow:
                            self.ext_fired += 1
                        pat = self.p.patterns[self.p.current]
                        if self.next_step >= pat.length:
                            self.next_step = 0
                            adv = self._advance_bar()
                            if adv is None:         # the outro has ended
                                self.stop()
                                break
                            if adv:
                                self.tick = 0
                        self.step = self.next_step
                        self.last_tick = self.tick
                        self._fire(int(pos))
                        if self.recording and self.p.click and self.step % 4 == 0:
                            self._click(int(pos), self.step % 16 == 0)
                        self.countdown += self._step_len(self.step)
                        self.next_step += 1
                        self.tick += 1
                    if pos + self.countdown >= n:
                        self.countdown -= n - pos
                        break
                    pos += self.countdown
                    self.countdown = 0
            self._mix(out, n)
            self.clock_pos += n
        np.tanh(out * self.p.master * 1.2, out=out)
        return out

    def _repeats(self, n: int) -> None:
        """Note repeat: retrigger held pads on the repeat grid."""
        if not self.held:
            return
        iv = self.repeat_interval()
        end = self.clock_pos + n
        for h in self.held.values():
            inst, vel, lk, due = h
            while due < end:
                if self.repeat_on:
                    self._trigger(inst, vel, max(0, int(due - self.clock_pos)), lk)
                    if self.playing and self.recording:
                        self._record(inst, vel, lk)
                due += iv
            h[3] = due

    def _mix(self, out: np.ndarray, n: int) -> None:
        keep = []
        for v in self.voices:
            start = max(0, -v.pos)
            src = max(0, v.pos)
            length = min(n - start, len(v.buf) - src)
            done = src + length >= len(v.buf)
            if v.choke_in is not None and v.choke_in < start:
                done = True                                   # cut before it began
                length = 0
            if length > 0:
                seg = v.buf[src:src + length]
                if v.choke_in is not None and v.choke_in < start + length:
                    c = max(0, v.choke_in - start)          # fade starts here in seg
                    f = min(FADE, length - c)
                    seg = seg[:c + f].copy()
                    seg[c:] *= np.linspace(1, 0, f, dtype=np.float32)
                    length = c + f
                    done = True
                out[start:start + length, 0] += seg * v.gl
                out[start:start + length, 1] += seg * v.gr
            if v.choke_in is not None:
                v.choke_in -= n
            v.pos += n
            if not done:
                keep.append(v)
        self.voices = keep

    # -------------------------------------------------------------- export
    def bounce(self, bars: int = 1, tail: float = 1.0) -> np.ndarray:
        """Render the current pattern (or song) offline."""
        saved = (self.playing, self.recording, list(self.voices), self.p.current)
        self.voices = []
        self.prepare()
        self.play(intro=False)
        steps = 0
        if self.p.song_mode and self.p.chain:
            steps = sum(self.p.patterns[c].length for c in self.p.chain) * bars
        else:
            steps = self.p.patterns[self.p.current].length * bars
        total = sum(self._step_len(s) for s in range(steps))
        frames = int(total + tail * SR)
        chunks = []
        done = 0
        while done < frames:
            k = min(1024, frames - done)
            if done >= total:
                self.playing = False
            chunks.append(self.render(k))
            done += k
        self.playing, self.recording, self.voices, self.p.current = saved
        return np.concatenate(chunks)
