"""Sequencer and mixer. `render(n)` produces the next n stereo frames and is
called from the audio callback, so step timing is sample-accurate."""
from __future__ import annotations

import math
import queue
import threading

import numpy as np

from . import analog, sounds
from .model import MAX_RATCHET, N_INST, N_PATTERNS, Project

SR = sounds.SR
MAX_VOICES = 64
FADE = 96               # samples (2 ms) used when a sound is choked
FLAM = int(SR * 0.018)  # the 909's flam: a soft grace hit, then the full hit 18 ms later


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
        self.lock_bufs: dict[tuple, np.ndarray] = {}   # sounds re-tuned/shortened by a step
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

    def buf_for(self, i: int, lk: dict | None) -> np.ndarray:
        """The sound for instrument i, re-tuned / shortened by a step's settings."""
        if not lk or (not lk.get("tune") and lk.get("decay") is None):
            return self.bufs[i]
        inst = self.p.kit[i]
        tune = round(inst.tune + float(lk.get("tune", 0.0)), 2)
        decay = round(float(lk["decay"]) if lk.get("decay") is not None else inst.decay, 2)
        key = (i, tune, decay)
        b = self.lock_bufs.get(key)
        if b is None:
            b = self.lock_bufs[key] = shape(self.raw[i], tune, decay)
        return b

    def prepare(self, pattern=None) -> None:
        """Work out the step-tuned sounds now, so the audio thread doesn't have to."""
        pats = [pattern] if pattern is not None else self.p.patterns
        for pat in pats:
            for (i, _), lk in list(pat.locks.items()):
                self.buf_for(i, lk)

    # --------------------------------------------------------- transport
    def play(self) -> None:
        with self.lock:
            if self.in_fill:
                self.p.current = self.main_pattern
            self.in_fill = self.fill_req = False
            if self.p.song_mode and self.p.chain:
                self.chain_pos = 0
                self.p.current = self.p.chain[0]
            self.next_step = 0
            self.tick = self.last_tick = 0
            self.countdown = 0.0
            self.skip.clear()
            self.playing = True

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
        if self.in_fill:
            self.p.current = self.main_pattern
        self.in_fill = self.fill_req = False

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

    def hit(self, inst: int, vel: int, lk: dict | None = None) -> None:
        """Pad played live (thread-safe). `lk`: play it with a step's settings."""
        self.live.put((inst, vel, lk))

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

    def _trigger(self, i: int, vel: int, offset: int, buf=None, boost: float = 1.0) -> None:
        inst = self.p.kit[i]
        if inst.choke:
            for v in self.voices:
                if (v.inst != i and self.p.kit[v.inst].choke == inst.choke
                        and -v.pos <= offset and v.choke_in is None):
                    v.choke_in = offset
        g = inst.level * (vel / 127.0) ** 1.4 * boost
        ang = (inst.pan + 1) * math.pi / 4
        self.voices.append(Voice(i, self.bufs[i] if buf is None else buf, -offset,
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

    def _advance_bar(self) -> bool:
        """At the end of a bar: start or end a fill, take a queued pattern or move
        along the song. Returns True if a different pattern starts."""
        before = self.p.current
        if self.in_fill:
            if self.fill_held:
                return False                       # keep playing the fill
            self.in_fill = False
            self.p.current = self.main_pattern
        elif self.fill_req:
            self.fill_req = False
            f = self.p.patterns[self.p.current].fill
            if 0 <= f < N_PATTERNS and f != self.p.current:
                self.main_pattern = self.p.current
                self.p.current = f
                self.in_fill = True
                return True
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
            buf = self.buf_for(i, lk)
            n = max(1, min(MAX_RATCHET, int(lk.get("ratchet", 1))))
            for k in range(n):
                at = offset + int(k * step_len / n)
                v = vel if k == 0 else max(1, int(vel * (0.9 - 0.08 * k)))
                if k == 0 and lk.get("flam"):
                    self._trigger(i, max(1, int(vel * 0.55)), at, buf, boost)
                    at += FLAM
                self._trigger(i, v, at, buf, boost)

    def _record(self, inst: int, vel: int) -> None:
        pat = self.p.patterns[self.p.current]
        if self.countdown > self._step_len(self.step) / 2:
            t = self.last_tick                 # closer to the step that just played
            s = t % pat.length_of(inst)
        else:
            t = self.tick                      # closer to the coming step
            s = t % pat.length_of(inst)
            self.skip.add((inst, s))
        pat.steps[inst, s] = max(1, min(127, vel))

    # ------------------------------------------------------------- render
    def render(self, n: int) -> np.ndarray:
        out = np.zeros((n, 2), np.float32)
        with self.lock:
            while not self.live.empty():
                inst, vel, lk = self.live.get_nowait()
                if lk:
                    self._trigger(inst, vel, 0, self.buf_for(inst, lk))
                    continue
                self._trigger(inst, vel, 0)
                if self.playing and self.recording:
                    self._record(inst, vel)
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
                    if self.countdown <= 0:
                        if self.follow:
                            self.ext_fired += 1
                        pat = self.p.patterns[self.p.current]
                        if self.next_step >= pat.length:
                            self.next_step = 0
                            if self._advance_bar():
                                self.tick = 0
                        self.step = self.next_step
                        self.last_tick = self.tick
                        self._fire(int(pos))
                        self.countdown += self._step_len(self.step)
                        self.next_step += 1
                        self.tick += 1
                    if pos + self.countdown >= n:
                        self.countdown -= n - pos
                        break
                    pos += self.countdown
                    self.countdown = 0
            self._mix(out, n)
        np.tanh(out * self.p.master * 1.2, out=out)
        return out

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
        self.play()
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
