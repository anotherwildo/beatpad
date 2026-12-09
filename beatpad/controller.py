"""What the MPD218's pads and knobs do. Called from the MIDI thread; changes
for the screen are posted to `events` for the GUI to pick up.

Bank C, the pattern bank:
  pads 1–12   pick pattern 1–12 of the current pattern bank (A–D)
  pad 13      play / stop
  pad 14      record
  pad 15      fill: hold it and the pattern's fill plays from the next bar
              until you let go (tap it for a one-bar fill)
  pad 16      tap it for tap tempo; hold it for SHIFT:
                + pads 1–4    pattern bank A–D
                + pad 5 / 6   copy / paste the pattern
                + pad 7       clear the selected sound from the pattern
                + pad 8       double the pattern's length
                + pads 9–12   patterns 13–16 of the bank
"""
from __future__ import annotations

import queue
import time

from .model import BANK_SIZE, DEFAULT_VEL, N_BANKS

# Bank C pads 13-16 (0-based)
PAD_PLAY, PAD_REC, PAD_FILL, PAD_SHIFT = 12, 13, 14, 15
PAD_TAP = PAD_SHIFT     # a quick tap on the shift pad taps the tempo
KNOBS = ["Tempo", "Swing", "Level", "Tune", "Decay", "Master"]


class Controller:
    def __init__(self, engine):
        self.e = engine
        self.p = engine.p
        self.selected = 0
        self.page = 0
        self.bank = self.p.current // BANK_SIZE     # pattern bank the pads pick from
        self.clipboard = None                      # a copied Pattern
        self.events: queue.Queue = queue.Queue()
        self._taps: list[float] = []
        self._shift = False
        self._shift_used = False
        self._shift_at = 0.0

    def post(self, *ev):
        self.events.put(ev)

    @property
    def pattern(self):
        return self.p.patterns[self.p.current]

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

    def note_off(self, note: int) -> None:
        n = note - self.p.bank_c
        if n == PAD_FILL:
            self.e.fill_release()
            self.post("fill")
        elif n == PAD_SHIFT and self._shift:
            self._shift = False
            if not self._shift_used:
                self.tap(self._shift_at)

    def toggle_step(self, inst: int, step: int, vel: int = DEFAULT_VEL) -> None:
        pat = self.pattern
        if step >= pat.length_of(inst):
            return
        pat.set_step(inst, step, 0 if pat.steps[inst, step] else vel)
        self.post("pattern")

    def bank_c(self, n: int) -> None:
        if self._shift and n != PAD_SHIFT:
            self._shift_used = True
            self.shifted(n)
        elif n < 12:
            self.choose(self.bank * BANK_SIZE + n)
        elif n == PAD_PLAY:
            self.e.stop() if self.e.playing else self.e.play()
            self.post("transport")
        elif n == PAD_REC:
            self.e.recording = not self.e.recording
            if self.e.recording and not self.e.playing:
                self.e.play()
            self.post("transport")
        elif n == PAD_FILL:
            self.e.fill_press()
            self.post("fill")
        elif n == PAD_SHIFT:
            self._shift, self._shift_used, self._shift_at = True, False, time.monotonic()

    def shifted(self, n: int) -> None:
        """Pad n (0-based) pressed while the shift pad is held."""
        if n < N_BANKS:
            self.bank = n
            self.post("bank")
        elif n == 4:
            self.copy()
        elif n == 5:
            self.paste()
        elif n == 6:
            self.pattern.clear_track(self.selected)
            self.post("pattern")
        elif n == 7:
            if self.pattern.double():
                self.post("pattern")
        elif 8 <= n < 12:
            self.choose(self.bank * BANK_SIZE + 12 + n - 8)

    def choose(self, n: int) -> None:
        self.e.queue_pattern(n)
        self.post("pattern")

    def copy(self) -> None:
        self.clipboard = self.pattern.copy()
        self.post("status", "Pattern copied")

    def paste(self) -> bool:
        if self.clipboard is None:
            self.post("status", "Nothing copied yet")
            return False
        self.pattern.copy_from(self.clipboard)
        self.e.prepare(self.pattern)
        self.post("pattern")
        return True

    def tap(self, at: float | None = None) -> None:
        now = time.monotonic() if at is None else at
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
