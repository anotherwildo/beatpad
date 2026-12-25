"""BeatPad – Qt interface."""
from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QAction, QColor, QDesktopServices, QFont, QIcon, QKeySequence,
                           QPainter, QPalette, QPen)
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox,
                               QComboBox, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFileDialog, QFormLayout,
                               QGridLayout, QGroupBox, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QMainWindow,
                               QMessageBox, QPushButton, QSizePolicy, QSlider,
                               QSpinBox, QVBoxLayout, QWidget)

from . import analog, chop, kits, padmap, sounds
from .controller import KNOBS, Controller
from .engine import Engine
from .audio import BLOCKS, asio_drivers
from .paths import config_base
from .support import add_support_actions
from .tutor import add_tutor_action
from .model import (ACCENT_VEL, APP_ID, APP_NAME, BANK_NAMES, BANK_SIZE,
                    DEFAULT_VEL, LEVELS, MAX_RATCHET, MAX_STEPS, N_BANKS, N_INST,
                    N_PATTERNS, REPEAT_RATES, Project, data_dir, format_chain, parse_chain,
                    pattern_label, starter_project)

HERE = Path(__file__).resolve().parent
ICON = HERE / "icons" / "beatpad.svg"
AUTOSAVE = data_dir() / "autosave.beatpad"
ACCENT = "#f0b429"   # amber, like the pads' lights
BLUE = "#3daee9"
REC_RED = "#da4453"
GROUP_TINTS = ["#3daee9", "#3daee9", "#3daee9", "#3daee9",
               "#27ae60", "#27ae60", "#9b59b6", "#9b59b6",
               "#9b59b6", "#f67400", "#f67400", "#f0b429",
               "#f0b429", "#f0b429", "#e05d8b", "#e05d8b"]


MACHINE = {"808": "TR-808 style", "909": "TR-909 style", "cr78": "CR-78 style",
           "linn": "LinnDrum style"}


def stock_names(i: int) -> set[str]:
    """Every name pad i has in the built-in kits (so a loaded sample can rename it)."""
    names = {sounds.BUILTIN[i][0]}
    for layout in kits.BUILTIN_KITS.values():
        if layout:
            names.add(layout[i][0])
    return names


def voice_label(inst) -> str:
    if inst.sample:
        return f"Sample: {Path(inst.sample).name}"
    if inst.voice:
        return f"Built-in: {MACHINE.get(inst.voice.split('/')[0], '')} {analog.display_name(inst.voice).lower()}"
    return "Built-in sound"


def app_icon() -> QIcon:
    return QIcon(str(ICON)) if ICON.exists() else QIcon.fromTheme("audio-x-generic")


_SYSTEM: dict = {}


def apply_theme(app: QApplication, theme: str) -> None:
    if not _SYSTEM:
        _SYSTEM["style"], _SYSTEM["palette"] = app.style().name(), QPalette(app.palette())
    if theme == "system":
        app.setStyle(_SYSTEM["style"])
        app.setPalette(_SYSTEM["palette"])
        return
    app.setStyle("Fusion")
    if theme == "light":
        pal = app.style().standardPalette()
        pal.setColor(QPalette.Highlight, QColor(BLUE))
        app.setPalette(pal)
        return
    pal = QPalette()
    for role, c in {
        QPalette.Window: "#232629", QPalette.WindowText: "#eff0f1",
        QPalette.Base: "#1b1e20", QPalette.AlternateBase: "#26292c",
        QPalette.Text: "#eff0f1", QPalette.Button: "#31363b",
        QPalette.ButtonText: "#eff0f1", QPalette.BrightText: "#ffffff",
        QPalette.Highlight: BLUE, QPalette.HighlightedText: "#ffffff",
        QPalette.ToolTipBase: "#31363b", QPalette.ToolTipText: "#eff0f1",
        QPalette.PlaceholderText: "#7f8c8d", QPalette.Link: BLUE,
        QPalette.Mid: "#3b4045", QPalette.Dark: "#141618",
        QPalette.Shadow: "#0a0b0c", QPalette.Light: "#4d5359",
    }.items():
        pal.setColor(role, QColor(c))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, role, QColor("#6e7378"))
    app.setPalette(pal)


PAD_GUIDE = """<h3>Using the MPD218</h3>
<p>Switch banks with the MPD218's <b>Pad Bank</b> button.</p>
<p><b>Bank A – play.</b> Each pad plays its sound (pad 1 is bottom-left). The pad you hit
last becomes the <i>selected</i> sound. While recording, your hits are written into the
pattern on the nearest step (after a bar of count-in if you start recording from stop).
With <b>note repeat</b> on, a held pad repeats in time. With <b>16 Levels</b> on, the pads
play the selected sound at 16 velocities or 16 pitches. In <b>Perform</b> mode, the pads
pick patterns 1–16 of the bank instead, switching at the end of the bar.</p>
<p><b>Bank B – step edit.</b> Pads 1–16 are steps 1–16 for the selected sound: hit a pad
to add or remove that step, like a classic drum machine. For patterns longer than 16 steps,
choose which 16 the pads edit with the Steps buttons on screen.</p>
<p><b>Bank C – patterns & transport.</b></p>
<ul>
<li>Pads 1–12 pick patterns 1–12 of the pattern bank you're in (it switches at the end of the bar).</li>
<li>Pad 13 play/stop (with an outro set, stop plays it first; press again to stop at once)
· 14 record.</li>
<li>Pad 15 <b>fill</b>: hold it and the pattern's fill plays from the next bar until you let go.
Tap it for a one-bar fill.</li>
<li>Pad 16: tap it a few times for <b>tap tempo</b>. Hold it as <b>Shift</b>:
<br>Shift + pads 1–4: pattern bank A–D
<br>Shift + 5 / 6: copy / paste the pattern
<br>Shift + 7: clear the selected sound
<br>Shift + 8: double the pattern's length
<br>Shift + 9–12: patterns 13–16 of the bank
<br>Shift + 13: switch between the A and B variations (through the fill)
<br>Shift + 14: note repeat on / off
<br>Shift + 15: 16 Levels off → velocity → tune</li>
</ul>
<p><b>Knobs:</b> K1 tempo · K2 swing · K3 level · K4 tune · K5 decay (for the selected
sound) · K6 master volume.</p>
<p>This uses the MPD218's factory preset 1. If your pads send other notes, set them in
Settings → MPD218 &amp; MIDI.</p>"""


# ------------------------------------------------------------ step grid
class StepGrid(QWidget):
    """The accent row and one row per sound × 16 steps (one page).
    Click a step to toggle it, Shift-click for an accent, right-click to cycle
    soft/normal/accent, Ctrl-click (or middle-click) for the step's settings.
    Click a name to select and hear it; M / S mute and solo."""
    selected = Signal(int)
    changed = Signal()

    NAME_W, MS_W, ROW_H = 120, 26, 26
    ROWS = N_INST + 1          # row 0 is the accent row

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.page = 0
        self.flash: dict[int, int] = {}
        self.setMinimumSize(self.NAME_W + 2 * self.MS_W + 16 * 30, self.ROWS * self.ROW_H + 24)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setToolTip("")

    @property
    def p(self) -> Project:
        return self.win.p

    def _geom(self):
        x0 = self.NAME_W + 2 * self.MS_W + 8
        cw = (self.width() - x0 - 2) / 16
        rh = (self.height() - 24) / self.ROWS
        return x0, cw, rh

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = self.palette()
        x0, cw, rh = self._geom()
        pat = self.p.patterns[self.p.current]
        eng = self.win.engine
        playing = eng.playing
        small = QFont(self.font())
        small.setPointSizeF(small.pointSizeF() * 0.85)
        tiny = QFont(self.font())
        tiny.setPointSizeF(tiny.pointSizeF() * 0.7)
        # step numbers
        p.setFont(small)
        for s in range(16):
            gs = self.page * 16 + s
            r = QRectF(x0 + s * cw, 0, cw, 20)
            on_page = gs < pat.length
            p.setPen(QColor(ACCENT) if playing and gs == eng.step else
                     pal.color(QPalette.PlaceholderText if on_page else QPalette.Mid))
            p.drawText(r, Qt.AlignCenter, str(gs + 1))

        # accent row
        y = 24
        nr = QRectF(2, y + 2, self.NAME_W + 2 * self.MS_W - 4, rh - 4)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(ACCENT).darker(300))
        p.drawRoundedRect(nr, 4, 4)
        p.setPen(QColor(ACCENT))
        p.setFont(self.font())
        p.drawText(nr.adjusted(8, 0, 0, 0), Qt.AlignVCenter,
                   f"Accent  +{int(self.p.accent_amount * 100)}%")
        for s in range(16):
            gs = self.page * 16 + s
            r = QRectF(x0 + s * cw + 2, y + 5, cw - 4, rh - 10)
            if gs >= pat.length:
                fill = pal.color(QPalette.Base)
            elif pat.accent[gs]:
                fill = QColor(ACCENT)
            else:
                fill = pal.color(QPalette.Button) if (s // 4) % 2 == 0 else pal.color(QPalette.AlternateBase)
            p.setPen(QPen(QColor(ACCENT), 2) if playing and gs == eng.step else Qt.NoPen)
            p.setBrush(fill)
            p.drawRoundedRect(r, 3, 3)

        sel = self.win.ctl.selected
        any_solo = any(k.solo for k in self.p.kit)
        for i in range(N_INST):
            y = 24 + (i + 1) * rh
            inst = self.p.kit[i]
            audible = (inst.solo if any_solo else not inst.mute)
            L = pat.length_of(i)
            play_step = eng.track_step(i) if playing else -1
            # name
            nr = QRectF(2, y + 2, self.NAME_W - 4, rh - 4)
            hot = self.flash.get(i, 0) > 0
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(GROUP_TINTS[i]).darker(250 if not hot else 110) if i == sel or hot
                       else pal.color(QPalette.AlternateBase))
            p.drawRoundedRect(nr, 4, 4)
            p.setPen(pal.color(QPalette.WindowText) if audible else pal.color(QPalette.PlaceholderText))
            p.setFont(self.font())
            label = f"{i + 1:>2}  {inst.name}"
            p.drawText(nr.adjusted(8, 0, -4, 0), Qt.AlignVCenter, label)
            if pat.track_len[i]:
                p.setFont(tiny)
                p.setPen(QColor(ACCENT))
                p.drawText(nr.adjusted(0, 0, -4, 0), Qt.AlignVCenter | Qt.AlignRight, f"/{L}")
            # M / S
            for k, (lbl, on, col) in enumerate((("M", inst.mute, REC_RED), ("S", inst.solo, ACCENT))):
                r = QRectF(self.NAME_W + k * self.MS_W + 2, y + 4, self.MS_W - 4, rh - 8)
                p.setPen(QPen(pal.color(QPalette.Mid)))
                p.setBrush(QColor(col) if on else pal.color(QPalette.Button))
                p.drawRoundedRect(r, 3, 3)
                p.setPen(QColor("#111") if on else pal.color(QPalette.ButtonText))
                p.setFont(small)
                p.drawText(r, Qt.AlignCenter, lbl)
            # steps
            for s in range(16):
                gs = self.page * 16 + s
                r = QRectF(x0 + s * cw + 2, y + 3, cw - 4, rh - 6)
                beat_shade = (s // 4) % 2 == 0
                base = pal.color(QPalette.Button) if beat_shade else pal.color(QPalette.AlternateBase)
                if gs >= L:
                    base = pal.color(QPalette.Base)
                v = int(pat.steps[i, gs]) if gs < L else 0
                lk = pat.locks.get((i, gs)) if v else None
                if v:
                    c = QColor(GROUP_TINTS[i])
                    if v >= ACCENT_VEL:
                        c = QColor(ACCENT)
                    alpha = 0.35 + 0.65 * v / 127
                    if lk and lk.get("prob", 100) < 100:
                        alpha *= 0.55
                    c.setAlphaF(alpha)
                    fill = c
                else:
                    fill = base
                p.setPen(QPen(QColor(ACCENT), 2) if gs == play_step else Qt.NoPen)
                p.setBrush(fill)
                p.drawRoundedRect(r, 4, 4)
                if lk:
                    self._marks(p, r, lk, pal)
        p.end()

    def _marks(self, p, r, lk, pal):
        """Small signs for a step's own settings."""
        ink = QColor("#ffffff")
        ink.setAlphaF(0.85)
        p.setPen(Qt.NoPen)
        p.setBrush(ink)
        n = int(lk.get("ratchet", 1))
        if n > 1:                                   # ratchet: one dot per hit
            for k in range(n):
                p.drawEllipse(QRectF(r.left() + 4 + k * 5, r.top() + 3, 3, 3))
        if lk.get("prob", 100) < 100:               # probability: bar along the bottom
            p.drawRect(QRectF(r.left() + 2, r.bottom() - 3, (r.width() - 4) * lk["prob"] / 100, 2))
        if lk.get("flam"):                          # flam: a second edge on the left
            p.drawRect(QRectF(r.left() + 2, r.top() + 3, 2, r.height() - 8))
        if lk.get("tune") or lk.get("decay") is not None:   # tune/decay: corner
            p.drawPolygon([r.topRight() + QPointF(-2, 2), r.topRight() + QPointF(-8, 2),
                           r.topRight() + QPointF(-2, 8)])

    def _hit(self, pos):
        x0, cw, rh = self._geom()
        if pos.y() < 24:
            return None
        row = int((pos.y() - 24) // rh)
        x = pos.x()
        step = None
        if x >= x0:
            s = int((x - x0) // cw)
            if 0 <= s < 16:
                step = self.page * 16 + s
        if row == 0:
            return ("accent", step) if step is not None else None
        i = row - 1
        if not 0 <= i < N_INST:
            return None
        if x < self.NAME_W:
            return ("name", i)
        if x < self.NAME_W + self.MS_W:
            return ("mute", i)
        if x < self.NAME_W + 2 * self.MS_W:
            return ("solo", i)
        if step is not None:
            return ("step", i, step)
        return None

    def mousePressEvent(self, e):
        h = self._hit(e.position())
        if not h:
            return
        kit = self.p.kit
        pat = self.p.patterns[self.p.current]
        if h[0] == "accent":
            if h[1] < pat.length:
                pat.accent[h[1]] = not pat.accent[h[1]]
        elif h[0] == "name":
            self.win.select(h[1], audition=True)
        elif h[0] == "mute":
            kit[h[1]].mute = not kit[h[1]].mute
        elif h[0] == "solo":
            kit[h[1]].solo = not kit[h[1]].solo
        elif h[0] == "step":
            i, s = h[1], h[2]
            if s >= pat.length_of(i):
                return
            cur = int(pat.steps[i, s])
            self.win.select(i, audition=False)
            if e.button() == Qt.MiddleButton or e.modifiers() & Qt.ControlModifier:
                self.win.edit_step(i, s)
                return
            if e.button() == Qt.RightButton:
                cycle = {0: 60, 60: DEFAULT_VEL, DEFAULT_VEL: ACCENT_VEL}
                pat.set_step(i, s, cycle.get(cur, 0))
            elif e.modifiers() & Qt.ShiftModifier:
                pat.set_step(i, s, 0 if cur == ACCENT_VEL else ACCENT_VEL)
            else:
                pat.set_step(i, s, 0 if cur else DEFAULT_VEL)
        self.changed.emit()
        self.update()

    def event(self, ev):
        if ev.type() == ev.Type.ToolTip:
            h = self._hit(ev.position() if hasattr(ev, "position") else ev.pos())
            text = ""
            if h and h[0] == "step":
                pat = self.p.patterns[self.p.current]
                i, s = h[1], h[2]
                if s < pat.length_of(i) and pat.steps[i, s]:
                    text = step_summary(pat, i, s)
            elif h and h[0] == "accent":
                text = "Accent: steps marked here play louder on every sound, like an 808/909."
            if text:
                from PySide6.QtWidgets import QToolTip
                QToolTip.showText(ev.globalPos(), text, self)
            else:
                from PySide6.QtWidgets import QToolTip
                QToolTip.hideText()
            return True
        return super().event(ev)


def step_summary(pat, i, s) -> str:
    lk = pat.lock(i, s)
    parts = [f"Step {s + 1} · velocity {int(pat.steps[i, s])}"]
    if lk["prob"] < 100:
        parts.append(f"plays {lk['prob']}% of the time")
    if lk["ratchet"] > 1:
        parts.append(f"ratchet ×{lk['ratchet']}")
    if lk["flam"]:
        parts.append("flam")
    if lk["tune"]:
        parts.append(f"tune {lk['tune']:+g}")
    if lk["decay"] is not None:
        parts.append(f"decay {int(lk['decay'] * 100)}%")
    return " · ".join(parts) + "\nCtrl-click to change"


class StepDialog(QDialog):
    """A step's own settings: velocity, chance, ratchet, flam, tune and decay."""

    def __init__(self, win, i: int, s: int):
        super().__init__(win)
        self.win, self.i, self.s = win, i, s
        pat = win.p.patterns[win.p.current]
        lk = pat.lock(i, s)
        self.setWindowTitle(f"{win.p.kit[i].name} – step {s + 1}")
        f = QFormLayout(self)
        self.vel = QSpinBox()
        self.vel.setRange(1, 127)
        self.vel.setValue(int(pat.steps[i, s]) or DEFAULT_VEL)
        f.addRow("Velocity:", self.vel)
        self.prob = QSpinBox()
        self.prob.setRange(1, 100)
        self.prob.setSuffix("%")
        self.prob.setValue(int(lk["prob"]))
        self.prob.setToolTip("How often this step plays. 100% = every time.")
        f.addRow("Chance:", self.prob)
        self.ratchet = QComboBox()
        for n in range(1, MAX_RATCHET + 1):
            self.ratchet.addItem("Off" if n == 1 else f"{n} hits", n)
        self.ratchet.setCurrentIndex(int(lk["ratchet"]) - 1)
        self.ratchet.setToolTip("Repeat the hit quickly inside the step (a roll).")
        f.addRow("Ratchet:", self.ratchet)
        self.flam = QCheckBox("Soft grace hit just before (909 flam)")
        self.flam.setChecked(bool(lk["flam"]))
        f.addRow("Flam:", self.flam)
        self.tune = QSpinBox()
        self.tune.setRange(-12, 12)
        self.tune.setPrefix("")
        self.tune.setSuffix(" semitones")
        self.tune.setValue(int(round(lk["tune"])))
        self.tune.setToolTip("Added to the sound's own tuning, on this step only.")
        f.addRow("Tune:", self.tune)
        self.decay = QSpinBox()
        self.decay.setRange(9, 100)
        self.decay.setSuffix("%")
        self.decay.setSpecialValueText("Sound's own")
        self.decay.setValue(9 if lk["decay"] is None else int(round(lk["decay"] * 100)))
        f.addRow("Decay:", self.decay)
        hear = QPushButton("Hear it")
        hear.clicked.connect(lambda: win.engine.hit(i, self.vel.value(), self._values()))
        f.addRow(hear)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel |
                              QDialogButtonBox.Reset)
        bb.button(QDialogButtonBox.Reset).setText("Reset settings")
        bb.button(QDialogButtonBox.Reset).clicked.connect(self._reset)
        remove = bb.addButton("Remove step", QDialogButtonBox.DestructiveRole)
        remove.clicked.connect(self._remove)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def _values(self) -> dict:
        d = self.decay.value()
        return {"prob": self.prob.value(), "ratchet": self.ratchet.currentData(),
                "flam": self.flam.isChecked(), "tune": float(self.tune.value()),
                "decay": None if d < 10 else d / 100}

    def _reset(self):
        self.prob.setValue(100)
        self.ratchet.setCurrentIndex(0)
        self.flam.setChecked(False)
        self.tune.setValue(0)
        self.decay.setValue(9)

    def _remove(self):
        self.win.p.patterns[self.win.p.current].set_step(self.i, self.s, 0)
        self.done(2)

    def apply(self):
        pat = self.win.p.patterns[self.win.p.current]
        pat.set_step(self.i, self.s, self.vel.value())
        pat.set_lock(self.i, self.s, **self._values())
        self.win.engine.prepare(pat)


# ------------------------------------------------------------ pad mirror
class PadMirror(QWidget):
    """The MPD218's 4×4 pads as they're laid out on the hardware
    (pad 1 bottom-left), showing what Bank A plays."""

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.flash: dict[int, int] = {}
        self.down = -1
        self.setFixedHeight(268)
        self.setMinimumWidth(240)
        self.setToolTip("Click a pad to play it (hold it down for note repeat)")

    def _pad_at(self, pos) -> int:
        s = min(self.width(), self.height()) / 4
        x = pos.x() - (self.width() - 4 * s) / 2
        col, row = int(x // s), int(pos.y() // s)
        if not (0 <= col < 4 and 0 <= row < 4):
            return -1
        return (3 - row) * 4 + col

    def mousePressEvent(self, e):
        i = self._pad_at(e.position())
        if i >= 0:
            self.down = i
            self.win.ctl.pad(i, DEFAULT_VEL)

    def mouseReleaseEvent(self, e):
        if self.down >= 0:
            self.win.ctl.pad_off(self.down)
            self.down = -1

    def label(self, i: int) -> str:
        p = self.win.p
        if p.mode == "perform":
            return pattern_label(self.win.ctl.bank * BANK_SIZE + i)
        if p.levels == "velocity":
            return f"vel {8 * (i + 1) - 1}"
        if p.levels == "tune":
            return f"{i - 8:+d} st" if i != 8 else "0 st"
        return p.kit[i].name

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = self.palette()
        s = min(self.width(), self.height()) / 4
        p.translate((self.width() - 4 * s) / 2, 0)
        small = QFont(self.font())
        small.setPointSizeF(small.pointSizeF() * 0.8)
        p.setFont(small)
        for i in range(16):
            row, col = 3 - i // 4, i % 4
            r = QRectF(col * s + 3, row * s + 3, s - 6, s - 6)
            hot = self.flash.get(i, 0) > 0
            c = QColor(ACCENT) if hot else QColor(GROUP_TINTS[i]).darker(280)
            if i == self.win.ctl.selected and not hot:
                c = QColor(GROUP_TINTS[i]).darker(160)
            p.setPen(QPen(pal.color(QPalette.Mid)))
            p.setBrush(c)
            p.drawRoundedRect(r, 6, 6)
            p.setPen(QColor("#111") if hot else pal.color(QPalette.WindowText))
            p.drawText(r.adjusted(4, 4, -4, -4), Qt.AlignLeft | Qt.AlignTop, str(i + 1))
            p.drawText(r.adjusted(4, 4, -4, -4), Qt.AlignCenter | Qt.TextWordWrap, self.label(i))
        p.end()


class ChopDialog(QDialog):
    def __init__(self, win, name: str, seconds: float):
        super().__init__(win)
        self.setWindowTitle("Chop a sample")
        f = QFormLayout(self)
        f.addRow(QLabel(f"<b>{name}</b> ({seconds:.1f} s)"))
        self.slices = QSpinBox()
        self.slices.setRange(2, chop.MAX_SLICES)
        self.slices.setValue(16)
        f.addRow("Slices (at most):", self.slices)
        self.mode = QComboBox()
        self.mode.addItem("At each hit (transients)", "transient")
        self.mode.addItem("Equal lengths", "equal")
        f.addRow("Cut:", self.mode)
        self.first = QSpinBox()
        self.first.setRange(1, N_INST)
        self.first.setValue(1)
        f.addRow("Starting at pad:", self.first)
        note = QLabel("The slices replace the sounds on those pads. They're saved in "
                      "BeatPad's folder, so the project keeps them.")
        note.setWordWrap(True)
        note.setForegroundRole(QPalette.PlaceholderText)
        f.addRow(note)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Chop")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def values(self):
        return self.slices.value(), self.mode.currentData(), self.first.value() - 1


class SettingsDialog(QDialog):
    def __init__(self, p: Project, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Controllers & MIDI")
        f = QFormLayout(self)
        # any controller works, not just the MPD218
        self.controllers = []
        midi = getattr(parent, "midi", None)
        if midi:
            box = QVBoxLayout()
            wanted = set(midi.wanted)
            names = midi.available()
            for name in names + sorted(wanted - set(names)):
                c = QCheckBox(name if name in names else f"{name} (not connected)")
                c.setChecked(name in wanted)
                self.controllers.append((name, c))
                box.addWidget(c)
            if not self.controllers:
                box.addWidget(QLabel("Plug a controller in, then open this window again."))
            f.addRow("Play from:", box)
            f.addRow("", QLabel("An MPD218 is always used. Tick any other controller you play from."))
        f.addRow(QLabel("Notes the pads send on each bank. MPD218 factory preset 1 uses "
                        "36, 52 and 68. Hit a pad and watch the status bar to check."))
        self.a, self.b, self.c = (self._spin(v) for v in (p.bank_a, p.bank_b, p.bank_c))
        f.addRow("Bank A first note (play):", self.a)
        f.addRow("Bank B first note (step edit):", self.b)
        f.addRow("Bank C first note (patterns):", self.c)
        self.knobs = []
        grid = QGridLayout()
        for k, name in enumerate(KNOBS):
            sp = self._spin(p.knob_ccs[k] if k < len(p.knob_ccs) else 0)
            self.knobs.append(sp)
            grid.addWidget(QLabel(f"K{k + 1} {name}"), k // 3, (k % 3) * 2)
            grid.addWidget(sp, k // 3, (k % 3) * 2 + 1)
        f.addRow("Knob CCs:", grid)
        row = QHBoxLayout()
        for text, tip, fn in (
                ("Import a map…", "Load another controller's notes and CCs from a file", self.import_map),
                ("Export this map…", "Save these notes and CCs as a file", self.export_map),
                ("Find a map…", "Opens the controller map library on williammaitland.net. "
                                "Download a map there, then import it.",
                 lambda: QDesktopServices.openUrl(QUrl(f"{padmap.LIBRARY}?app=beatpad"))),
                ("Share your map…", "Export your map first, then upload it on the page this opens",
                 lambda: QDesktopServices.openUrl(QUrl(f"{padmap.LIBRARY}#share")))):
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, fn=fn: fn())
            row.addWidget(b)
        f.addRow("Other controllers:", row)
        self.ch = QSpinBox()
        self.ch.setRange(1, 16)
        self.ch.setValue(p.midi_channel)
        f.addRow("MIDI out channel:", self.ch)
        self.theme = QComboBox()
        for k, t in (("dark", "Dark"), ("light", "Light"), ("system", "Follow system (KDE)")):
            self.theme.addItem(t, k)
        self.theme.setCurrentIndex(max(0, self.theme.findData(p.theme)))
        f.addRow("Theme:", self.theme)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def import_map(self, path=None):
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Import a map", str(Path.home()), "Controller maps (*.json)")
        if not path:
            return
        try:
            found = padmap.load(path)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, APP_NAME, f"Couldn't import that map: {e}.")
            return
        # tick the controllers it's for
        for hint in found.get("controllers", []):
            for name, box in self.controllers:
                if hint.lower().replace(" ", "") in name.lower().replace(" ", ""):
                    box.setChecked(True)
        for name, spin in [*zip(padmap.BANKS, (self.a, self.b, self.c)), *zip(KNOBS, self.knobs)]:
            if name in found:
                spin.setValue(found[name])

    def export_map(self, path=None):
        if not path:
            path, _ = QFileDialog.getSaveFileName(self, "Export this map", str(Path.home() / "beatpad-pad-map.json"),
                                                  "Controller maps (*.json)")
        if not path:
            return
        names = [n.split(":")[0].strip() for n, box in self.controllers if box.isChecked()]
        try:
            padmap.save(path, padmap.make([x.value() for x in (self.a, self.b, self.c)],
                                          [x.value() for x in self.knobs], names))
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, f"Couldn't save the map: {e}")

    @staticmethod
    def _spin(v):
        s = QSpinBox()
        s.setRange(0, 127)
        s.setValue(v)
        return s

    def apply(self, p: Project):
        p.bank_a, p.bank_b, p.bank_c = self.a.value(), self.b.value(), self.c.value()
        p.knob_ccs = [s.value() for s in self.knobs]
        p.midi_channel = self.ch.value()
        p.theme = self.theme.currentData()


# ----------------------------------------------------- controllers and clock prefs
def _controllers_path() -> Path:
    return config_base() / "beatpad" / "controllers.json"


def load_controllers() -> set[str]:
    try:
        return {n for n in json.loads(_controllers_path().read_text(encoding="utf-8")) if isinstance(n, str)}
    except (OSError, ValueError, TypeError):
        return set()


def save_controllers(names: set[str]) -> None:
    try:
        p = _controllers_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(sorted(names)), encoding="utf-8")
    except OSError:
        pass


def _clock_prefs_path() -> Path:
    return config_base() / "beatpad" / "clock.json"


def load_clock_prefs() -> dict:
    prefs = {"send": True, "follow": False}
    try:
        prefs.update({k: bool(v) for k, v in json.loads(_clock_prefs_path().read_text(encoding="utf-8")).items()
                      if k in prefs})
    except (OSError, ValueError):
        pass
    return prefs


def save_clock_prefs(prefs: dict) -> None:
    try:
        p = _clock_prefs_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(prefs), encoding="utf-8")
    except OSError:
        pass


# ----------------------------------------------------------- main window
class MainWindow(QMainWindow):
    def __init__(self, project: Project, audio_factory=None, midi_factory=None):
        super().__init__()
        self.p = project
        self.path: Path | None = None
        self.engine = Engine(project)
        self.engine.prepare()
        self.ctl = Controller(self.engine)
        self._shown = (-1, -1, False)      # (pattern, bank, in fill) the buttons show
        self.audio = audio_factory(self.engine) if audio_factory else None
        self.midi = None
        self.clock_prefs = load_clock_prefs()
        self.engine.follow = self.clock_prefs["follow"]
        if midi_factory:
            try:
                try:
                    self.midi = midi_factory(self.ctl.note, self.ctl.cc, self.ctl.note_off,
                                             on_clock=self.engine.clock)
                except TypeError:
                    self.midi = midi_factory(self.ctl.note, self.ctl.cc, self.ctl.note_off)
            except Exception as e:  # noqa: BLE001
                self.midi_error = str(e)
        if self.midi:
            self.midi.wanted = load_controllers()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.resize(1280, 820)
        self._build()
        self._menu()
        self._load_inst_panel()
        QTimer(self, interval=30, timeout=self._tick).start()
        QTimer(self, interval=2000, timeout=self._scan).start()
        QTimer(self, interval=30000, timeout=self.autosave).start()
        self._scan()
        if self.midi:
            threading.Thread(target=self._midi_out_loop, daemon=True).start()
            if hasattr(self.midi, "send_clock"):
                threading.Thread(target=self._clock_out_loop, daemon=True).start()

    @property
    def pattern(self):
        return self.p.patterns[self.p.current]

    # ------------------------------------------------------------- build
    def _build(self):
        c = QWidget()
        root = QVBoxLayout(c)

        bar = QHBoxLayout()
        self.play_btn = QPushButton("▶  Play")
        self.play_btn.setCheckable(True)
        self.play_btn.setShortcut(Qt.Key_Space)
        self.play_btn.clicked.connect(self.toggle_play)
        self.rec_btn = QPushButton("●  Rec")
        self.rec_btn.setCheckable(True)
        self.rec_btn.setShortcut("R")
        self.rec_btn.clicked.connect(self.toggle_rec)
        for b, col in ((self.play_btn, "#27ae60"), (self.rec_btn, REC_RED)):
            b.setMinimumSize(96, 40)
            b.setStyleSheet(f"QPushButton:checked {{ background: {col}; color: white; font-weight: bold; }}")
        self.bpm = QDoubleSpinBox()
        self.bpm.setRange(40, 300)
        self.bpm.setDecimals(1)
        self.bpm.setSuffix(" BPM")
        self.bpm.setValue(self.p.bpm)
        self.bpm.valueChanged.connect(lambda v: setattr(self.p, "bpm", v))
        tap = QPushButton("Tap")
        tap.setShortcut("T")
        tap.clicked.connect(lambda: self.ctl.tap())
        self.swing = QSlider(Qt.Horizontal)
        self.swing.setRange(0, 50)
        self.swing.setValue(int(self.p.swing * 100))
        self.swing.setFixedWidth(100)
        self.swing.setToolTip("Delays every second 16th, like an MPC or a 909's shuffle.")
        self.swing_lbl = QLabel()
        self.swing.valueChanged.connect(self._swing)
        self.accent = QSlider(Qt.Horizontal)
        self.accent.setRange(0, 100)
        self.accent.setValue(int(self.p.accent_amount * 100))
        self.accent.setFixedWidth(90)
        self.accent.setToolTip("How much louder the steps in the Accent row play.")
        self.accent.valueChanged.connect(self._accent)
        self.master = QSlider(Qt.Horizontal)
        self.master.setRange(0, 100)
        self.master.setValue(int(self.p.master * 100))
        self.master.setFixedWidth(100)
        self.master.valueChanged.connect(lambda v: setattr(self.p, "master", v / 100))
        for w in (self.play_btn, self.rec_btn, QLabel("  Tempo"), self.bpm, tap,
                  QLabel("  Swing"), self.swing, self.swing_lbl, QLabel("  Accent"), self.accent,
                  QLabel("  Volume"), self.master):
            bar.addWidget(w)
        bar.addStretch()
        self.len_combo = QComboBox()
        for n in (16, 32, 48, 64):
            self.len_combo.addItem(f"{n} steps", n)
        self.len_combo.currentIndexChanged.connect(self._set_length)
        bar.addWidget(QLabel("Length"))
        bar.addWidget(self.len_combo)
        root.addLayout(bar)
        self._swing(self.swing.value())

        # pattern banks A–D and the 16 patterns of the bank shown
        pats = QHBoxLayout()
        pats.addWidget(QLabel("Bank"))
        self.bank_btns = []
        bg = QButtonGroup(self)
        for n in range(N_BANKS):
            b = QPushButton(BANK_NAMES[n])
            b.setCheckable(True)
            b.setFixedSize(34, 32)
            b.clicked.connect(lambda _=False, k=n: self.choose_bank(k))
            bg.addButton(b)
            self.bank_btns.append(b)
            pats.addWidget(b)
        pats.addSpacing(10)
        pats.addWidget(QLabel("Pattern"))
        self.pat_btns = []
        grp = QButtonGroup(self)
        for n in range(BANK_SIZE):
            b = QPushButton(str(n + 1))
            b.setCheckable(True)
            b.setFixedSize(36, 32)
            b.clicked.connect(lambda _=False, k=n: self.choose_pattern(k))
            grp.addButton(b)
            self.pat_btns.append(b)
            pats.addWidget(b)
        pats.addSpacing(10)
        self.fill_btn = QPushButton("Fill")
        self.fill_btn.setMinimumSize(64, 32)
        self.fill_btn.setToolTip("Hold to play this pattern's fill from the next bar "
                                 "(or hold F). Let go and it goes back.")
        self.fill_btn.pressed.connect(self._fill_down)
        self.fill_btn.released.connect(self._fill_up)
        pats.addWidget(self.fill_btn)
        pats.addStretch()
        root.addLayout(pats)

        tools = QHBoxLayout()
        self.cur_lbl = QLabel()
        f = self.cur_lbl.font()
        f.setBold(True)
        self.cur_lbl.setFont(f)
        tools.addWidget(self.cur_lbl)
        for text, tip, fn in (("Copy", "Copy this pattern", self.copy_pattern),
                              ("Paste", "Paste over this pattern", self.paste_pattern),
                              ("Clear", "Clear this pattern", self.clear_pattern),
                              ("×2", "Double the length, repeating what's there", self.double_pattern),
                              ("◀", "Move every step one earlier", lambda: self.shift_pattern(-1)),
                              ("▶", "Move every step one later", lambda: self.shift_pattern(1))):
            b = QPushButton(text)
            b.setToolTip(tip)
            if len(text) <= 2:
                b.setFixedWidth(36)
            b.clicked.connect(fn)
            tools.addWidget(b)
        tools.addSpacing(16)
        tools.addWidget(QLabel("Fill pattern"))
        self.fill_combo = QComboBox()
        self.fill_combo.addItem("None", -1)
        for n in range(N_PATTERNS):
            self.fill_combo.addItem(pattern_label(n), n)
        self.fill_combo.currentIndexChanged.connect(self._set_fill)
        tools.addWidget(self.fill_combo)
        make = QPushButton("Make fill")
        make.setToolTip("Copy this pattern into the next empty slot and use it as the fill, "
                        "ready for you to change.")
        make.clicked.connect(self.make_fill)
        tools.addWidget(make)
        tools.addStretch()
        self.song = QCheckBox("Song mode")
        self.song.setChecked(self.p.song_mode)
        self.song.toggled.connect(lambda on: setattr(self.p, "song_mode", on))
        self.chain = QLineEdit(format_chain(self.p.chain))
        self.chain.setPlaceholderText("Chain, e.g. A1 A1 A2 B1")
        self.chain.setFixedWidth(200)
        self.chain.editingFinished.connect(self._set_chain)
        tools.addWidget(self.song)
        tools.addWidget(self.chain)
        root.addLayout(tools)

        # SR-16 and MPC style playing
        perf = QHBoxLayout()
        perf.addWidget(QLabel("Mode"))
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Compose", "compose")
        self.mode_combo.addItem("Perform", "perform")
        self.mode_combo.setToolTip("Compose: the pads play sounds. Perform: the pads pick "
                                   "patterns of the bank, switching at the end of the bar.")
        self.mode_combo.currentIndexChanged.connect(self._set_mode)
        perf.addWidget(self.mode_combo)
        perf.addSpacing(10)
        self.ab_btn = QPushButton("A/B")
        self.ab_btn.setMinimumWidth(64)
        self.ab_btn.setToolTip("Switch to the other variation of this pattern, through its fill "
                               "if it has one (or press B)")
        self.ab_btn.setShortcut("B")
        self.ab_btn.clicked.connect(lambda: self.ctl.switch_variation())
        perf.addWidget(self.ab_btn)
        self.b_combo = QComboBox()
        self.b_combo.addItem("No B", -1)
        for n in range(N_PATTERNS):
            self.b_combo.addItem(pattern_label(n), n)
        self.b_combo.setToolTip("This pattern's other variation")
        self.b_combo.currentIndexChanged.connect(self._set_pair)
        perf.addWidget(self.b_combo)
        make_b = QPushButton("Make B")
        make_b.setToolTip("Copy this pattern (and its fill) into the next empty slot as its "
                          "B variation, ready to change")
        make_b.clicked.connect(self.make_variation)
        perf.addWidget(make_b)
        perf.addSpacing(10)
        self.intro_combo, self.outro_combo = QComboBox(), QComboBox()
        for label, combo, key in (("Intro", self.intro_combo, "intro"),
                                  ("Outro", self.outro_combo, "outro")):
            combo.addItem("None", -1)
            for n in range(N_PATTERNS):
                combo.addItem(pattern_label(n), n)
            combo.currentIndexChanged.connect(
                lambda _=0, c=combo, k=key: setattr(self.p, k, c.currentData()))
            perf.addWidget(QLabel(label))
            perf.addWidget(combo)
        self.intro_combo.setToolTip("Played once when you press Play")
        self.outro_combo.setToolTip("Stop plays this to the end of its bar first "
                                    "(press Stop again to stop at once)")
        perf.addSpacing(10)
        self.count_in = QCheckBox("Count-in")
        self.count_in.setToolTip("A bar of clicks before recording starts from stop")
        self.count_in.toggled.connect(lambda on: setattr(self.p, "count_in", on))
        self.click = QCheckBox("Click")
        self.click.setToolTip("A metronome while recording")
        self.click.toggled.connect(lambda on: setattr(self.p, "click", on))
        perf.addWidget(self.count_in)
        perf.addWidget(self.click)
        perf.addSpacing(10)
        self.repeat_btn = QPushButton("Note repeat")
        self.repeat_btn.setCheckable(True)
        self.repeat_btn.setToolTip("Held pads repeat at the rate chosen, in time (MPC style)")
        self.repeat_btn.toggled.connect(self._set_repeat)
        self.repeat_btn.setStyleSheet(f"QPushButton:checked {{ background: {ACCENT}; color: #111; }}")
        self.rate_combo = QComboBox()
        for r in REPEAT_RATES:
            self.rate_combo.addItem(r, r)
        self.rate_combo.currentIndexChanged.connect(
            lambda _: setattr(self.p, "repeat_rate", self.rate_combo.currentData()))
        perf.addWidget(self.repeat_btn)
        perf.addWidget(self.rate_combo)
        perf.addSpacing(10)
        perf.addWidget(QLabel("16 Levels"))
        self.levels_combo = QComboBox()
        for v, label in zip(LEVELS, ("Off", "Velocity", "Tune")):
            self.levels_combo.addItem(label, v)
        self.levels_combo.setToolTip("The 16 pads play the selected sound at 16 velocities "
                                     "or 16 pitches (MPC style)")
        self.levels_combo.currentIndexChanged.connect(
            lambda _: setattr(self.p, "levels", self.levels_combo.currentData()) or self.pads.update())
        perf.addWidget(self.levels_combo)
        perf.addStretch()
        root.addLayout(perf)

        mid = QHBoxLayout()
        left = QVBoxLayout()
        pages = QHBoxLayout()
        self.page_btns = []
        pg = QButtonGroup(self)
        for n in range(4):
            b = QPushButton(f"Steps {n * 16 + 1}–{n * 16 + 16}")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=n: self.set_page(k))
            pg.addButton(b)
            self.page_btns.append(b)
            pages.addWidget(b)
        pages.addStretch()
        self.follow = QCheckBox("Follow playback")
        self.follow.setChecked(True)
        pages.addWidget(self.follow)
        left.addLayout(pages)
        self.grid = StepGrid(self)
        self.grid.changed.connect(self._grid_changed)
        left.addWidget(self.grid, 1)
        hint = QLabel("Click a step to add or remove it · Shift-click accent · right-click soft / "
                      "normal / accent · Ctrl-click for chance, ratchet, flam, tune and decay · "
                      "hold F for a fill")
        hint.setForegroundRole(QPalette.PlaceholderText)
        hint.setWordWrap(True)
        left.addWidget(hint)
        mid.addLayout(left, 1)

        right = QVBoxLayout()
        ib = QGroupBox("Sound")
        f = QFormLayout(ib)
        self.kit_lbl = QLabel()
        self.kit_lbl.setForegroundRole(QPalette.PlaceholderText)
        f.addRow("Kit:", self.kit_lbl)
        self.inst_name = QLineEdit()
        self.inst_name.editingFinished.connect(self._rename)
        f.addRow("Name:", self.inst_name)
        self.sliders = {}
        for key, label, lo, hi in (("level", "Level", 0, 150), ("tune", "Tune", -12, 12),
                                   ("decay", "Decay", 10, 100), ("pan", "Pan", -100, 100)):
            s = QSlider(Qt.Horizontal)
            s.setRange(lo, hi)
            s.valueChanged.connect(lambda v, k=key: self._inst_param(k, v))
            s.sliderReleased.connect(lambda: self.engine.hit(self.ctl.selected, DEFAULT_VEL))
            self.sliders[key] = s
            f.addRow(label + ":", s)
        self.choke = QSpinBox()
        self.choke.setRange(0, 8)
        self.choke.setSpecialValueText("None")
        self.choke.valueChanged.connect(lambda v: setattr(self.p.kit[self.ctl.selected], "choke", v))
        f.addRow("Choke group:", self.choke)
        self.track_len = QSpinBox()
        self.track_len.setRange(0, MAX_STEPS)
        self.track_len.setSpecialValueText("Same as pattern")
        self.track_len.setSuffix(" steps")
        self.track_len.setToolTip("Let this sound loop at its own length in this pattern, "
                                  "e.g. 3 or 5 steps against 16, for polyrhythms.")
        self.track_len.valueChanged.connect(self._set_track_len)
        f.addRow("Track length:", self.track_len)
        self.note_spin = QSpinBox()
        self.note_spin.setRange(0, 127)
        self.note_spin.valueChanged.connect(
            lambda v: setattr(self.p.kit[self.ctl.selected], "midi_note", v))
        f.addRow("MIDI out note:", self.note_spin)
        self.dynamic = QCheckBox("Dynamic articulation")
        self.dynamic.setToolTip("Softer hits sound darker as well as quieter, like the Alesis SR-16")
        self.dynamic.toggled.connect(self._set_dynamic)
        f.addRow(self.dynamic)
        row = QHBoxLayout()
        load = QPushButton(QIcon.fromTheme("document-open"), "Load sample…")
        load.clicked.connect(self.load_sample)
        builtin = QPushButton("Built-in")
        builtin.clicked.connect(self.use_builtin)
        row.addWidget(load)
        row.addWidget(builtin)
        f.addRow(row)
        chop_btn = QPushButton(QIcon.fromTheme("edit-cut"), "Chop a sample onto pads…")
        chop_btn.setToolTip("Cut a loop into slices at its hits (or evenly) and put one "
                            "slice on each pad, MPC style")
        chop_btn.clicked.connect(self.chop_sample)
        f.addRow(chop_btn)
        self.sample_lbl = QLabel()
        self.sample_lbl.setForegroundRole(QPalette.PlaceholderText)
        self.sample_lbl.setWordWrap(True)
        f.addRow(self.sample_lbl)
        right.addWidget(ib)

        pb = QGroupBox("MPD218")
        pl = QVBoxLayout(pb)
        self.pads = PadMirror(self)
        pl.addWidget(self.pads)
        legend = QLabel("Click to play · Bank <b>A</b> play · <b>B</b> steps · <b>C</b> patterns · "
                        "<a href='#'>guide</a>")
        legend.setTextFormat(Qt.RichText)
        legend.linkActivated.connect(lambda _: self.pad_guide())
        pl.addWidget(legend)
        right.addWidget(pb)
        right.addStretch()
        rw = QWidget()
        rw.setLayout(right)
        rw.setFixedWidth(310)
        mid.addWidget(rw)
        root.addLayout(mid, 1)
        self.setCentralWidget(c)

        self.ctrl_lbl = QLabel()
        self.statusBar().addPermanentWidget(self.ctrl_lbl)
        self.set_page(0)
        self._sync_pattern_ui()
        self._sync_modes()

    def _sync_modes(self):
        p = self.p
        for w, v in ((self.mode_combo, self.mode_combo.findData(p.mode)),
                     (self.intro_combo, self.intro_combo.findData(p.intro)),
                     (self.outro_combo, self.outro_combo.findData(p.outro)),
                     (self.rate_combo, self.rate_combo.findData(p.repeat_rate)),
                     (self.levels_combo, self.levels_combo.findData(p.levels))):
            w.blockSignals(True)
            w.setCurrentIndex(max(0, v))
            w.blockSignals(False)
        for w, v in ((self.count_in, p.count_in), (self.click, p.click),
                     (self.repeat_btn, self.engine.repeat_on)):
            w.blockSignals(True)
            w.setChecked(v)
            w.blockSignals(False)
        self.pads.update()

    def _set_mode(self, _):
        self.p.mode = self.mode_combo.currentData()
        self.pads.update()

    def _set_repeat(self, on):
        self.engine.repeat_on = on

    def _set_pair(self, _):
        cur = self.engine.main_pattern if self.engine.in_fill else self.p.current
        pat = self.p.patterns[cur]
        old, new = pat.pair, self.b_combo.currentData()
        if new == cur:
            new = -1
        if 0 <= old < N_PATTERNS and self.p.patterns[old].pair == cur:
            self.p.patterns[old].pair = -1
        pat.pair = new
        if new >= 0:
            other = self.p.patterns[new]
            if 0 <= other.pair < N_PATTERNS and other.pair != cur:
                self.p.patterns[other.pair].pair = -1
            other.pair = cur
        self._sync_pattern_ui()

    def make_variation(self):
        cur = self.engine.main_pattern if self.engine.in_fill else self.p.current
        n = self.p.make_variation(cur)
        if n < 0:
            QMessageBox.information(self, APP_NAME, "There's no empty pattern slot left for a B variation.")
            return
        self.engine.prepare(self.p.patterns[n])
        self.statusBar().showMessage(f"{pattern_label(n)} is now the B variation of "
                                     f"{pattern_label(cur)}", 4000)
        self._sync_pattern_ui()

    def _set_dynamic(self, on):
        i = self.ctl.selected
        self.p.kit[i].dynamic = on
        self.engine.reshape(i)
        self.engine.prepare()

    def chop_sample(self):
        path, _ = QFileDialog.getOpenFileName(self, "Chop a sample", str(Path.home()),
                                              "WAV files (*.wav *.WAV)")
        if not path:
            return
        try:
            x = sounds.load_wav(path)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, APP_NAME, f"Couldn't load that file:\n{e}")
            return
        dlg = ChopDialog(self, Path(path).name, len(x) / sounds.SR)
        if dlg.exec() != QDialog.Accepted:
            return
        slices, mode, first = dlg.values()
        paths = chop.chop_to_files(x, Path(path).name, data_dir() / "chops", slices, mode)
        changed = chop.assign(self.p.kit, paths, first)
        for i in changed:
            self.engine.load_sound(i)
        self.engine.prepare()
        self.p.kit_name = self.p.kit_name if self.p.kit_name.endswith("(edited)") \
            else f"{self.p.kit_name} (edited)"
        self.statusBar().showMessage(f"{len(changed)} slices on pads {first + 1}–"
                                     f"{first + len(changed)}", 5000)
        if changed:
            self.select(changed[0], audition=True)

    def _menu(self):
        m = self.menuBar().addMenu("&File")
        for text, key, fn in (("&New", QKeySequence.New, self.new),
                              ("&Open…", QKeySequence.Open, self.open),
                              ("&Save", QKeySequence.Save, self.save),
                              ("Save &As…", QKeySequence.SaveAs, self.save_as),
                              (None, None, None),
                              ("&Export WAV…", "Ctrl+E", self.export_wav),
                              (None, None, None),
                              ("&Quit", QKeySequence.Quit, self.close)):
            if text is None:
                m.addSeparator()
                continue
            a = QAction(text, self)
            a.setShortcut(key)
            a.triggered.connect(fn)
            m.addAction(a)

        pm = self.menuBar().addMenu("&Pattern")
        for text, key, fn in (("&Copy pattern", "Ctrl+Shift+C", self.copy_pattern),
                              ("&Paste pattern", "Ctrl+Shift+V", self.paste_pattern),
                              ("C&lear pattern", None, self.clear_pattern),
                              (None, None, None),
                              ("&Double length", "Ctrl+D", self.double_pattern),
                              ("Move steps &earlier", "Ctrl+Left", lambda: self.shift_pattern(-1)),
                              ("Move steps &later", "Ctrl+Right", lambda: self.shift_pattern(1)),
                              (None, None, None),
                              ("&Make fill", None, self.make_fill),
                              ("Make &B variation", None, self.make_variation)):
            if text is None:
                pm.addSeparator()
                continue
            a = QAction(text, self)
            if key:
                a.setShortcut(key)
            a.triggered.connect(fn)
            pm.addAction(a)

        self.kit_menu = self.menuBar().addMenu("&Kit")
        self.kit_menu.aboutToShow.connect(self._fill_kit_menu)
        self._fill_kit_menu()

        s = self.menuBar().addMenu("&Settings")
        a = QAction("Controllers && MIDI…", self)
        a.triggered.connect(self.settings)
        s.addAction(a)
        s.addSeparator()
        for key, text, tip in (("send", "Send MIDI clock",
                                "Other apps (like the Ouroboros looper) can follow BeatPad's tempo and play/stop"),
                               ("follow", "Follow MIDI clock",
                                "Play and stop with another app's clock (connect it to BeatPad's \"clock in\" port)")):
            a = QAction(text, self, checkable=True)
            a.setChecked(self.clock_prefs[key])
            a.setToolTip(tip)
            a.toggled.connect(lambda on, k=key: self._toggle_clock(k, on))
            s.addAction(a)
        s.setToolTipsVisible(True)
        if sys.platform == "win32" and self.audio:
            self.audio_menu = s.addMenu("Audio output")
            self.audio_menu.aboutToShow.connect(self._fill_audio_menu)
            self._fill_audio_menu()
        h = self.menuBar().addMenu("&Help")
        a = QAction("MPD218 pad guide", self)
        a.setShortcut("F1")
        a.triggered.connect(self.pad_guide)
        h.addAction(a)
        a = QAction("About", self)
        a.triggered.connect(lambda: QMessageBox.about(
            self, APP_NAME, f"<h3>{APP_NAME}</h3><p>A drum machine for MIDI pads such as "
            "the Akai MPD218, with analog-modeled kits in the style of the TR-808, TR-909, CR-78 and "
            "LinnDrum, your own samples, 64 patterns with fills, per-step settings, song "
            "chains and live recording.</p><p>The machine kits are modeled from how the "
            "original circuits make their sounds; they aren't samples of the real machines.</p>"))
        h.addAction(a)
        add_tutor_action(h, self, APP_NAME, "beatpad", "beatpad")
        add_support_actions(h, self, APP_NAME)

    def _fill_audio_menu(self):
        """Windows: its own audio, or an interface's ASIO driver."""
        m, a = self.audio_menu, self.audio
        m.clear()
        chosen = a.prefs["asio"]

        def add(menu, text, on, **prefs):
            act = menu.addAction(text.replace("&", "&&"))
            act.setCheckable(True)
            act.setChecked(on)
            act.triggered.connect(lambda: self._choose_audio(**prefs))

        add(m, "Windows audio", not chosen, asio="")
        names = asio_drivers()
        for name in names + ([chosen] if chosen and chosen not in names else []):
            add(m, f"ASIO: {name}", chosen == name, asio=name)
        if not names and not chosen:
            m.addAction("No ASIO driver is installed").setEnabled(False)
        if a.asio:
            m.addSeparator()
            b = m.addMenu("Block size")
            for n in BLOCKS:
                add(b, f"{n} samples ({n / sounds.SR * 1000:.1f} ms)" if n else "The driver's own setting",
                    a.prefs["block"] == n, block=n)
            if a.outputs > 3:
                o = m.addMenu("Outputs")
                for n in range(0, a.outputs - 1, 2):
                    add(o, f"{n + 1} and {n + 2}", a.prefs["output"] == n, output=n)

    def _choose_audio(self, **prefs):
        self.audio.choose(**prefs)
        self._scan()
        if self.audio.problem:
            QMessageBox.warning(self, APP_NAME, f"{self.audio.problem}.\n\nUsing Windows audio for now. Choose the "
                                "driver again in Settings > Audio output once it's ready.")

    def _fill_kit_menu(self):
        m = self.kit_menu
        m.clear()
        m.addSection("Machine kits")
        for name in kits.BUILTIN_KITS:
            a = m.addAction(name)
            a.setCheckable(True)
            a.setChecked(name == self.p.kit_name)
            a.triggered.connect(lambda _=False, n=name: self.load_kit(n))
        mine = kits.saved_kits()
        if mine:
            m.addSection("Your kits")
            for name in mine:
                a = m.addAction(name)
                a.setCheckable(True)
                a.setChecked(name == self.p.kit_name)
                a.triggered.connect(lambda _=False, n=name: self.load_kit(n))
        m.addSeparator()
        a = m.addAction("Save kit as…")
        a.triggered.connect(self.save_kit)
        if mine:
            d = m.addMenu("Delete a saved kit")
            for name in mine:
                d.addAction(name).triggered.connect(lambda _=False, n=name: self.delete_kit(n))

    def pad_guide(self):
        QMessageBox.information(self, "MPD218 pad guide", PAD_GUIDE)

    # ------------------------------------------------------------ helpers
    def _swing(self, v):
        self.p.swing = v / 100
        self.swing_lbl.setText(f"{50 + v // 2}%")

    def _accent(self, v):
        self.p.accent_amount = v / 100
        self.grid.update()

    def _set_length(self):
        self.pattern.length = self.len_combo.currentData()
        self._sync_pattern_ui()

    def _set_chain(self):
        self.p.chain = parse_chain(self.chain.text())
        self.chain.setText(format_chain(self.p.chain))

    def _set_fill(self):
        self.pattern.fill = self.fill_combo.currentData()

    def _set_track_len(self, v):
        self.pattern.track_len[self.ctl.selected] = v
        self._sync_pattern_ui()

    def set_page(self, n):
        self.grid.page = self.ctl.page = n
        self.page_btns[n].setChecked(True)
        self.grid.update()

    def choose_bank(self, b):
        self.ctl.bank = b
        self._sync_pattern_ui()

    def choose_pattern(self, k):
        self.engine.queue_pattern(self.ctl.bank * BANK_SIZE + k)
        self._sync_pattern_ui()
        self._load_inst_panel()

    def _span(self, pat) -> int:
        """Steps the grid can show for a pattern (a track may run longer than the bar)."""
        return max(pat.length, int(pat.track_len.max()))

    def _sync_pattern_ui(self):
        cur = self.p.current
        q = self.engine.queued_pattern
        bank = self.ctl.bank
        self._shown = (cur, bank, self.engine.in_fill)
        for n, b in enumerate(self.bank_btns):
            b.setChecked(n == bank)
            used = any(not self.p.patterns[n * BANK_SIZE + k].is_empty() for k in range(BANK_SIZE))
            style = f"QPushButton {{ color: {ACCENT}; }}" if used and n != bank else ""
            if n == cur // BANK_SIZE:
                style += "QPushButton { font-weight: bold; }"
            style += "QPushButton:checked { background: #2a5d7c; color: white; }"
            b.setStyleSheet(style)
        for k, b in enumerate(self.pat_btns):
            n = bank * BANK_SIZE + k
            b.setChecked(n == cur)
            b.setToolTip(pattern_label(n))
            style = ""
            if n == q:
                style = f"QPushButton {{ border: 2px solid {ACCENT}; }}"
            elif not self.p.patterns[n].is_empty() and n != cur:
                style = f"QPushButton {{ color: {ACCENT}; }}"
            if n == cur:
                style += f"QPushButton:checked {{ background: {BLUE}; color: white; font-weight: bold; }}"
            b.setStyleSheet(style)
        pat = self.pattern
        e = self.engine
        state = f"  · fill (then {pattern_label(e.after_fill)})" if e.in_fill and e.after_fill is not None \
            else f"  · fill (back to {pattern_label(e.main_pattern)})" if e.in_fill \
            else "  · intro" if e.in_intro else "  · outro" if e.in_outro \
            else "  · outro next" if e.outro_req else ""
        if e.counting:
            state += "  · count-in"
        ab = e.variation()
        self.ab_btn.setText(f"A/B · {ab}" if ab else "A/B")
        base = e.main_pattern if e.in_fill else cur
        self.b_combo.blockSignals(True)
        self.b_combo.setCurrentIndex(max(0, self.b_combo.findData(self.p.patterns[base].pair)))
        self.b_combo.blockSignals(False)
        self.cur_lbl.setText(f"{pattern_label(cur)}{state}")
        self.fill_btn.setStyleSheet(
            f"QPushButton {{ background: {ACCENT}; color: #111; font-weight: bold; }}"
            if self.engine.in_fill or self.engine.fill_req else "")
        for w, v in ((self.len_combo, self.len_combo.findData(pat.length)),
                     (self.fill_combo, self.fill_combo.findData(pat.fill))):
            w.blockSignals(True)
            w.setCurrentIndex(max(0, v))
            w.blockSignals(False)
        span = self._span(pat)
        for k, b in enumerate(self.page_btns):
            b.setEnabled(k * 16 < span)
        if self.grid.page * 16 >= span:
            self.set_page(0)
        self.grid.update()

    def copy_pattern(self):
        self.ctl.copy()
        self.statusBar().showMessage(f"Copied {pattern_label(self.p.current)}", 2500)

    def paste_pattern(self):
        if self.ctl.clipboard is None:
            self.statusBar().showMessage("Copy a pattern first", 2500)
            return
        if not self.pattern.is_empty() and QMessageBox.question(
                self, "Paste", f"Replace what's in {pattern_label(self.p.current)}?") != QMessageBox.Yes:
            return
        self.ctl.paste()
        self._sync_pattern_ui()

    def clear_pattern(self):
        if QMessageBox.question(self, "Clear", f"Clear pattern {pattern_label(self.p.current)}?") \
                == QMessageBox.Yes:
            self.pattern.clear()
            self._sync_pattern_ui()

    def double_pattern(self):
        if not self.pattern.double():
            self.statusBar().showMessage("A pattern can be at most 64 steps", 3000)
        self._sync_pattern_ui()

    def shift_pattern(self, by):
        self.pattern.shift(by)
        self.grid.update()

    def make_fill(self):
        cur = self.p.current
        old = self.pattern.fill
        if old >= 0 and QMessageBox.question(
                self, "Make fill", f"{pattern_label(cur)} already uses {pattern_label(old)} as its "
                "fill. Make a new one?") != QMessageBox.Yes:
            return
        order = list(range(cur + 1, N_PATTERNS)) + list(range(0, cur))
        free = next((n for n in order if self.p.patterns[n].is_empty()
                     and n not in (p.fill for p in self.p.patterns)), None)
        if free is None:
            QMessageBox.information(self, "Make fill", "Every pattern slot is in use.")
            return
        self.p.patterns[free].copy_from(self.pattern)
        self.pattern.fill = free
        self._sync_pattern_ui()
        self.statusBar().showMessage(
            f"{pattern_label(free)} is now the fill for {pattern_label(cur)}. "
            f"Open {pattern_label(free)} to change it.", 6000)

    def _fill_down(self):
        if self.pattern.fill < 0 and not self.engine.in_fill:
            self.statusBar().showMessage("This pattern has no fill yet: choose one or press "
                                         "Make fill", 4000)
        self.engine.fill_press()
        self._sync_pattern_ui()

    def _fill_up(self):
        self.engine.fill_release()
        self._sync_pattern_ui()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_F and not e.isAutoRepeat():
            self._fill_down()
        else:
            super().keyPressEvent(e)

    def keyReleaseEvent(self, e):
        if e.key() == Qt.Key_F and not e.isAutoRepeat():
            self._fill_up()
        else:
            super().keyReleaseEvent(e)

    def _grid_changed(self):
        self._sync_pattern_ui()
        self._load_inst_panel()

    def edit_step(self, i, s):
        dlg = StepDialog(self, i, s)
        r = dlg.exec()
        if r == QDialog.Accepted:
            dlg.apply()
        self.grid.update()
        self._sync_pattern_ui()

    def select(self, i, audition=False):
        self.ctl.selected = i
        if audition:
            self.engine.hit(i, DEFAULT_VEL)
            self.grid.flash[i] = self.pads.flash[i] = 6
        self._load_inst_panel()
        self.grid.update()
        self.pads.update()

    def _load_inst_panel(self):
        inst = self.p.kit[self.ctl.selected]
        self.kit_lbl.setText(self.p.kit_name)
        self.inst_name.setText(inst.name)
        vals = {"level": inst.level * 100, "tune": inst.tune, "decay": inst.decay * 100,
                "pan": inst.pan * 100}
        for k, s in self.sliders.items():
            s.blockSignals(True)
            s.setValue(int(round(vals[k])))
            s.blockSignals(False)
        for w, v in ((self.choke, inst.choke), (self.note_spin, inst.midi_note),
                     (self.track_len, int(self.pattern.track_len[self.ctl.selected]))):
            w.blockSignals(True)
            w.setValue(v)
            w.blockSignals(False)
        self.sample_lbl.setText(voice_label(inst))
        self.dynamic.blockSignals(True)
        self.dynamic.setChecked(inst.dynamic)
        self.dynamic.blockSignals(False)

    def _inst_param(self, key, v):
        i = self.ctl.selected
        inst = self.p.kit[i]
        if key == "level":
            inst.level = v / 100
        elif key == "tune":
            inst.tune = float(v)
            self.engine.reshape(i)
        elif key == "decay":
            inst.decay = v / 100
            self.engine.reshape(i)
        elif key == "pan":
            inst.pan = v / 100

    def _rename(self):
        self.p.kit[self.ctl.selected].name = self.inst_name.text().strip() or "Sound"
        self.grid.update()
        self.pads.update()

    def load_sample(self):
        path, _ = QFileDialog.getOpenFileName(self, "Load sample", str(Path.home()),
                                              "WAV files (*.wav *.WAV)")
        if not path:
            return
        i = self.ctl.selected
        try:
            sounds.load_wav(path)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, APP_NAME, f"Couldn't load that file:\n{e}")
            return
        inst = self.p.kit[i]
        inst.sample = path
        if inst.name in stock_names(i):
            inst.name = Path(path).stem[:18]
        self.engine.load_sound(i)
        self.engine.prepare()
        self.select(i, audition=True)

    def use_builtin(self):
        i = self.ctl.selected
        inst = self.p.kit[i]
        inst.sample = ""
        layout = kits.BUILTIN_KITS.get(self.p.kit_name)
        if layout and layout[i][1] == inst.voice:
            inst.name = layout[i][0]
        elif inst.voice:
            inst.name = analog.display_name(inst.voice)
        else:
            inst.name = sounds.BUILTIN[i][0]
        self.engine.load_sound(i)
        self.engine.prepare()
        self.select(i, audition=True)

    # --------------------------------------------------------------- kits
    def load_kit(self, name):
        if name == self.p.kit_name and QMessageBox.question(
                self, "Kit", f"Reload {name}? Changes to the sounds will be lost.") != QMessageBox.Yes:
            return
        try:
            kit = kits.load_kit(name)
        except (KeyError, OSError, ValueError, TypeError) as e:
            QMessageBox.warning(self, APP_NAME, f"Couldn't load that kit:\n{e}")
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            with self.engine.lock:
                self.p.kit = kit
                self.p.kit_name = name
                self.engine.voices = []
            for i in range(N_INST):
                self.engine.load_sound(i)
            self.engine.prepare()
        finally:
            QApplication.restoreOverrideCursor()
        self._load_inst_panel()
        self.grid.update()
        self.pads.update()
        self.statusBar().showMessage(f"Loaded the {name} kit · your patterns are unchanged", 4000)

    def save_kit(self):
        default = self.p.kit_name if self.p.kit_name not in kits.BUILTIN_KITS else \
            f"My {self.p.kit_name.replace(' style', '')}"
        name, ok = QInputDialog.getText(self, "Save kit", "Kit name:", text=default)
        name = name.strip()
        if not ok or not name:
            return
        if name in kits.BUILTIN_KITS:
            QMessageBox.information(self, "Save kit", "That's the name of a built-in kit. "
                                    "Please choose another.")
            return
        if name in kits.saved_kits() and QMessageBox.question(
                self, "Save kit", f"Replace your kit “{name}”?") != QMessageBox.Yes:
            return
        try:
            kits.save_kit(name, self.p.kit)
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, f"Couldn't save the kit:\n{e}")
            return
        self.p.kit_name = name
        self._load_inst_panel()
        self.statusBar().showMessage(f"Saved kit “{name}”", 3000)

    def delete_kit(self, name):
        if QMessageBox.question(self, "Delete kit", f"Delete your kit “{name}”? "
                                "This can't be undone.") == QMessageBox.Yes:
            kits.delete_kit(name)

    # ---------------------------------------------------------- transport
    def toggle_play(self):
        self.ctl.play_stop()
        self._sync_transport()

    def toggle_rec(self):
        self.ctl.record()
        self._sync_transport()

    def _sync_transport(self):
        self.play_btn.setChecked(self.engine.playing)
        self.play_btn.setText("■  Stop" if self.engine.playing else "▶  Play")
        self.rec_btn.setChecked(self.engine.recording)
        self._sync_pattern_ui()

    # --------------------------------------------------------------- tick
    def _tick(self):
        if self.play_btn.isChecked() != self.engine.playing:
            self._sync_transport()      # started or stopped by the MIDI clock
        if self.engine.follow and self.engine.ext_bpm and abs(self.bpm.value() - self.engine.ext_bpm) > 0.05:
            self.bpm.blockSignals(True)
            self.bpm.setValue(self.engine.ext_bpm)
            self.bpm.blockSignals(False)
        while not self.ctl.events.empty():
            ev = self.ctl.events.get_nowait()
            kind = ev[0]
            if kind == "hit":
                self.grid.flash[ev[1]] = self.pads.flash[ev[1]] = 6
                self._load_inst_panel()
            elif kind == "transport":
                self._sync_transport()
            elif kind == "tempo":
                self.bpm.setValue(self.p.bpm)
            elif kind == "status":
                self.statusBar().showMessage(ev[1], 2500)
            elif kind == "knob":
                k = ev[1]
                self.statusBar().showMessage(f"K{k + 1} {KNOBS[k]}", 1500)
                self.bpm.blockSignals(True)
                self.bpm.setValue(self.p.bpm)
                self.bpm.blockSignals(False)
                self.swing.blockSignals(True)
                self.swing.setValue(int(self.p.swing * 100))
                self.swing.blockSignals(False)
                self.swing_lbl.setText(f"{50 + int(self.p.swing * 100) // 2}%")
                self.master.blockSignals(True)
                self.master.setValue(int(self.p.master * 100))
                self.master.blockSignals(False)
                self._load_inst_panel()
            elif kind == "modes":
                self._sync_modes()
            if kind in ("pattern", "bank", "fill"):
                self._sync_pattern_ui()
                self._load_inst_panel()
        for d in (self.grid.flash, self.pads.flash):
            for k in list(d):
                d[k] -= 1
                if d[k] <= 0:
                    del d[k]
        cur = self.p.current
        if cur != self._shown[0]:
            if self.engine.playing:            # the song or a fill moved on: show it
                self.ctl.bank = cur // BANK_SIZE
            self._sync_pattern_ui()
            self._load_inst_panel()
        elif self.engine.in_fill != self._shown[2] or self.ctl.bank != self._shown[1]:
            self._sync_pattern_ui()
        e = self.engine
        if self.engine.playing:
            pat = self.pattern
            if self.follow.isChecked() and self._span(pat) > 16:
                pg = self.engine.track_step(self.ctl.selected) // 16
                if pg != self.grid.page and self.page_btns[pg].isEnabled():
                    self.set_page(pg)
        state = (e.in_intro, e.in_outro, e.outro_req, e.counting > 0, e.after_fill)
        if self.engine.recording or state != getattr(self, "_perf_state", None):
            self._perf_state = state
            self._sync_pattern_ui()
        self.grid.update()
        self.pads.update()

    def _scan(self):
        parts = []
        if self.audio is None or not getattr(self.audio, "stream", None):
            err = getattr(self.audio, "error", "") if self.audio else "off"
            parts.append(f"<span style='color:{REC_RED}'>● No audio ({err[:60]})</span>")
        else:
            asio = getattr(self.audio, "asio", "")
            parts.append(f"<span style='color:#27ae60'>● Audio {self.audio.latency_ms:.0f} ms"
                         + (" (ASIO)" if asio else "") + "</span>")
            if getattr(self.audio, "problem", ""):
                parts.append("<span style='color:#f67400'>○ ASIO driver not available</span>")
        if self.midi:
            names = self.midi.scan()
            parts.append(f"<span style='color:#27ae60'>● {', '.join(names)}</span>" if names
                         else "<span style='color:#f67400'>○ No controller found (Settings &gt; Controllers)</span>")
        self.ctrl_lbl.setText("  ".join(parts))

    def _clock_out_loop(self):
        """Send MIDI clock (24 per beat) and start/stop while playing, so other
        apps (like the Ouroboros looper) can follow BeatPad."""
        was = False
        nxt = 0.0
        while True:
            send = self.clock_prefs["send"] and not self.engine.follow
            playing = self.engine.playing and send
            if playing and not was:
                self.midi.send_clock("start")
                nxt = time.perf_counter()
            elif was and not playing:
                self.midi.send_clock("stop")
            was = playing
            if not playing:
                time.sleep(0.005)
                continue
            now = time.perf_counter()
            if now >= nxt:
                self.midi.send_clock("tick")
                nxt += 60.0 / max(20.0, self.p.bpm) / 24
                if now - nxt > 0.1:      # fell far behind (tempo change, stall)
                    nxt = now
            else:
                time.sleep(min(0.001, nxt - now))

    def _toggle_clock(self, key: str, on: bool):
        self.clock_prefs[key] = on
        if key == "follow":
            self.engine.follow = on
            if not on:
                self.engine.ext_bpm = 0.0
        save_clock_prefs(self.clock_prefs)

    def _midi_out_loop(self):
        while True:
            inst, vel = self.engine.midi_out.get()
            if self.midi:
                self.midi.send_note(self.p.kit[inst].midi_note, vel, self.p.midi_channel)

    # --------------------------------------------------------------- files
    def new(self):
        if QMessageBox.question(self, "New", "Start a new, empty project?") != QMessageBox.Yes:
            return
        self._replace(Project())
        self.path = None

    def _replace(self, proj: Project):
        self.engine.stop()
        self.p.__dict__.update(proj.__dict__)
        self.engine.voices = []
        for i in range(N_INST):
            self.engine.load_sound(i)
        self.engine.prepare()
        self.ctl.bank = self.p.current // BANK_SIZE
        self.bpm.setValue(self.p.bpm)
        self.swing.setValue(int(self.p.swing * 100))
        self.accent.setValue(int(self.p.accent_amount * 100))
        self.master.setValue(int(self.p.master * 100))
        self.song.setChecked(self.p.song_mode)
        self.chain.setText(format_chain(self.p.chain))
        self._sync_transport()
        self._sync_pattern_ui()
        self._sync_modes()
        self._load_inst_panel()

    def open(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open", str(Path.home()),
                                              "BeatPad projects (*.beatpad)")
        if path:
            try:
                self._replace(Project.load(path))
                self.path = Path(path)
                self.setWindowTitle(f"{self.path.stem} – {APP_NAME}")
            except Exception as e:  # noqa: BLE001
                QMessageBox.warning(self, APP_NAME, f"Couldn't open that file:\n{e}")

    def save(self):
        if not self.path:
            return self.save_as()
        self.p.save(self.path)
        self.statusBar().showMessage(f"Saved {self.path.name}", 3000)

    def save_as(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save as", str(Path.home() / "beat.beatpad"),
                                              "BeatPad projects (*.beatpad)")
        if path:
            self.path = Path(path if path.endswith(".beatpad") else path + ".beatpad")
            self.setWindowTitle(f"{self.path.stem} – {APP_NAME}")
            self.save()

    def autosave(self):
        try:
            self.p.save(AUTOSAVE)
        except OSError:
            pass

    def export_wav(self):
        from PySide6.QtWidgets import QInputDialog
        what = "the song chain" if self.p.song_mode and self.p.chain else \
            f"pattern {pattern_label(self.p.current)}"
        loops, ok = QInputDialog.getInt(self, "Export WAV", f"How many times to play {what}?",
                                        4, 1, 64)
        if not ok:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export WAV", str(Path.home() / "beat.wav"),
                                              "WAV (*.wav)")
        if not path:
            return
        was_playing = self.engine.playing
        self.engine.stop()
        audio = self.engine.bounce(loops)
        sounds.write_wav(path, audio)
        if was_playing:
            self.engine.play()
        self.statusBar().showMessage(f"Exported {Path(path).name} "
                                     f"({len(audio) / sounds.SR:.1f} s)", 5000)

    def settings(self):
        dlg = SettingsDialog(self.p, self)
        if dlg.exec() == QDialog.Accepted:
            dlg.apply(self.p)
            if self.midi:
                self.midi.wanted = {name for name, box in dlg.controllers if box.isChecked()}
                save_controllers(self.midi.wanted)
                self._scan()
            apply_theme(QApplication.instance(), self.p.theme)

    def closeEvent(self, e):
        self.engine.stop()
        self.autosave()
        if self.audio:
            self.audio.close()
        if self.midi:
            self.midi.close()
        e.accept()


def main(argv=None) -> int:
    argv = list(sys.argv if argv is None else argv)
    app = QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName(APP_ID)
    app.setWindowIcon(app_icon())
    try:
        project = Project.load(AUTOSAVE)
    except Exception:  # noqa: BLE001
        project = starter_project()
    apply_theme(app, project.theme)
    from .audio import Audio
    midi_factory = None
    if "--demo" not in argv:
        if sys.platform.startswith("linux"):
            from .midi import Midi
        else:
            from .midi_portable import Midi
        midi_factory = Midi
    win = MainWindow(project, Audio, midi_factory)
    win.show()
    if win.audio and not win.audio.stream:
        QMessageBox.warning(win, APP_NAME, "No sound output could be opened:\n"
                            f"{win.audio.error}" + ("\n\nIs PortAudio installed (sudo dnf install portaudio)?"
                                                    if sys.platform.startswith("linux") else ""))
    return app.exec()
