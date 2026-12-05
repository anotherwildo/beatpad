"""Sequencer and mixer. `render(n)` produces the next n stereo frames and is
called from the audio callback, so step timing is sample-accurate."""
from __future__ import annotations

import math
import queue
import threading

import numpy as np

from . import sounds
from .model import N_INST, Project

SR = sounds.SR
MAX_VOICES = 48
FADE = 96  # samples (2 ms) used when a sound is choked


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
    def __init__(self, project: Project):
        self.p = project
        self.raw: list[np.ndarray] = [np.zeros(1, np.float32)] * N_INST
        self.bufs: list[np.ndarray] = [np.zeros(1, np.float32)] * N_INST
        self.voices: list[Voice] = []
        self.live: queue.Queue = queue.Queue()
        self.midi_out: queue.Queue = queue.Queue()  # (inst, velocity)
        self.playing = False
        self.recording = False
        self.step = 0            # step that played last
        self.countdown = 0.0     # samples until the next step
        self.next_step = 0
        self.queued_pattern: int | None = None
        self.chain_pos = 0
        self.skip: set = set()   # (inst, step) already played live while recording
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
                self.raw[i] = sounds.builtin(i)
        else:
            self.raw[i] = sounds.builtin(i)
        self.reshape(i)

    def reshape(self, i: int) -> None:
        inst = self.p.kit[i]
        self.bufs[i] = shape(self.raw[i], inst.tune, inst.decay)

    # --------------------------------------------------------- transport
    def play(self) -> None:
        with self.lock:
            if self.p.song_mode and self.p.chain:
                self.chain_pos = 0
                self.p.current = self.p.chain[0]
            self.next_step = 0
            self.countdown = 0.0
            self.skip.clear()
            self.playing = True

    def stop(self) -> None:
        self.playing = False
        self.recording = False

    def queue_pattern(self, n: int) -> None:
        """Switch pattern at the end of the current bar (or now if stopped)."""
        if self.playing:
            self.queued_pattern = n
        else:
            self.p.current = n

    def hit(self, inst: int, vel: int) -> None:
        """Pad played live (thread-safe)."""
        self.live.put((inst, vel))

    # ------------------------------------------------------------ helpers
    def _audible(self, i: int) -> bool:
        kit = self.p.kit
        if any(k.solo for k in kit):
            return kit[i].solo
        return not kit[i].mute

    def _trigger(self, i: int, vel: int, offset: int) -> None:
        inst = self.p.kit[i]
        if inst.choke:
            for v in self.voices:
                if (v.inst != i and self.p.kit[v.inst].choke == inst.choke
                        and -v.pos <= offset and v.choke_in is None):
                    v.choke_in = offset
        g = inst.level * (vel / 127.0) ** 1.4
        ang = (inst.pan + 1) * math.pi / 4
        self.voices.append(Voice(i, self.bufs[i], -offset,
                                 g * math.cos(ang) * 1.41, g * math.sin(ang) * 1.41))
        if len(self.voices) > MAX_VOICES:
            self.voices.pop(0)
        self.midi_out.put((i, vel))

    def _step_len(self, step: int) -> float:
        base = SR * 60.0 / max(20.0, self.p.bpm) / 4
        sw = max(0.0, min(0.5, self.p.swing))
        return base * (1 + sw if step % 2 == 0 else 1 - sw)

    def _advance_bar(self) -> None:
        if self.queued_pattern is not None:
            self.p.current = self.queued_pattern
            self.queued_pattern = None
        elif self.p.song_mode and self.p.chain:
            self.chain_pos = (self.chain_pos + 1) % len(self.p.chain)
            self.p.current = self.p.chain[self.chain_pos]

    def _fire(self, step: int, offset: int) -> None:
        pat = self.p.patterns[self.p.current]
        col = pat.steps[:, step]
        for i in np.nonzero(col)[0]:
            i = int(i)
            if (i, step) in self.skip:
                self.skip.discard((i, step))
                continue
            if self._audible(i):
                self._trigger(i, int(col[i]), offset)

    def _record(self, inst: int, vel: int) -> None:
        pat = self.p.patterns[self.p.current]
        if self.countdown > self._step_len(self.step) / 2:
            s = self.step                      # closer to the step that just played
        else:
            s = self.next_step % pat.length    # closer to the coming step
            self.skip.add((inst, s))
        pat.steps[inst, s] = max(1, min(127, vel))

    # ------------------------------------------------------------- render
    def render(self, n: int) -> np.ndarray:
        out = np.zeros((n, 2), np.float32)
        with self.lock:
            while not self.live.empty():
                inst, vel = self.live.get_nowait()
                self._trigger(inst, vel, 0)
                if self.playing and self.recording:
                    self._record(inst, vel)
            if self.playing:
                pos = 0.0
                while True:
                    if self.countdown <= 0:
                        pat = self.p.patterns[self.p.current]
                        if self.next_step >= pat.length:
                            self.next_step = 0
                            self._advance_bar()
                            pat = self.p.patterns[self.p.current]
                        self.step = self.next_step
                        self._fire(self.step, int(pos))
                        self.countdown += self._step_len(self.step)
                        self.next_step += 1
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
