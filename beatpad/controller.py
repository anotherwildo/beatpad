"""What the MPD218's pads and knobs do. Called from the MIDI thread; changes
for the screen are posted to `events` for the GUI to pick up."""
from __future__ import annotations

import queue
import time

from .model import DEFAULT_VEL

# Bank C pads 13-16
PAD_PLAY, PAD_REC, PAD_CLEAR, PAD_TAP = 12, 13, 14, 15
KNOBS = ["Tempo", "Swing", "Level", "Tune", "Decay", "Master"]


class Controller:
    def __init__(self, engine):
        self.e = engine
        self.p = engine.p
        self.selected = 0
        self.page = 0
        self.events: queue.Queue = queue.Queue()
        self._taps: list[float] = []

    def post(self, *ev):
        self.events.put(ev)

    # ------------------------------------------------------------- pads
    def note(self, note: int, vel: int) -> None:
        p = self.p
        if 0 <= note - p.bank_a < 16:
            i = note - p.bank_a
            self.e.hit(i, vel)
            self.selected = i
            self.post("hit", i)
        elif 0 <= note - p.bank_b < 16:
            self.toggle_step(self.selected, self.page * 16 + note - p.bank_b)
        elif 0 <= note - p.bank_c < 16:
            self.bank_c(note - p.bank_c)

    def toggle_step(self, inst: int, step: int, vel: int = DEFAULT_VEL) -> None:
        pat = self.p.patterns[self.p.current]
        if step >= pat.length:
            return
        pat.steps[inst, step] = 0 if pat.steps[inst, step] else vel
        self.post("pattern")

    def bank_c(self, n: int) -> None:
        if n < 12:
            self.e.queue_pattern(n)
            self.post("pattern")
        elif n == PAD_PLAY:
            self.e.stop() if self.e.playing else self.e.play()
            self.post("transport")
        elif n == PAD_REC:
            self.e.recording = not self.e.recording
            if self.e.recording and not self.e.playing:
                self.e.play()
            self.post("transport")
        elif n == PAD_CLEAR:
            self.p.patterns[self.p.current].steps[self.selected] = 0
            self.post("pattern")
        elif n == PAD_TAP:
            self.tap()

    def tap(self) -> None:
        now = time.monotonic()
        self._taps = [t for t in self._taps if now - t < 2.5] + [now]
        if len(self._taps) >= 3:
            gaps = [b - a for a, b in zip(self._taps, self._taps[1:])]
            self.p.bpm = round(60 / (sum(gaps) / len(gaps)), 1)
            self.post("tempo")

    # ------------------------------------------------------------- knobs
    def cc(self, cc: int, val: int) -> None:
        if cc not in self.p.knob_ccs:
            return
        k = self.p.knob_ccs.index(cc)
        x = val / 127
        inst = self.p.kit[self.selected]
        if k == 0:
            self.p.bpm = round(60 + x * 140)
        elif k == 1:
            self.p.swing = round(x * 0.5, 3)
        elif k == 2:
            inst.level = round(x * 1.5, 2)
        elif k == 3:
            inst.tune = round(-12 + x * 24)
            self.e.reshape(self.selected)
        elif k == 4:
            inst.decay = round(0.1 + 0.9 * x, 2)
            self.e.reshape(self.selected)
        elif k == 5:
            self.p.master = round(x, 2)
        self.post("knob", k)
