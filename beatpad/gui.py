"""BeatPad – Qt interface."""
from __future__ import annotations

import sys
import threading
from pathlib import Path

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QAction, QColor, QFont, QIcon, QKeySequence,
                           QPainter, QPalette, QPen)
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox,
                               QComboBox, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFileDialog, QFormLayout,
                               QGridLayout, QGroupBox, QHBoxLayout, QLabel,
                               QLineEdit, QMainWindow, QMessageBox,
                               QPushButton, QSizePolicy, QSlider, QSpinBox,
                               QVBoxLayout, QWidget)

from . import sounds
from .controller import KNOBS, Controller
from .engine import Engine
from .model import (ACCENT_VEL, APP_ID, APP_NAME, DEFAULT_VEL, N_INST,
                    N_PATTERNS, Project, data_dir, starter_project)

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
pattern on the nearest step.</p>
<p><b>Bank B – step edit.</b> Pads 1–16 are steps 1–16 for the selected sound: hit a pad
to add or remove that step, like a classic drum machine. For patterns longer than 16 steps,
choose which 16 the pads edit with the Steps buttons on screen.</p>
<p><b>Bank C – patterns & transport.</b> Pads 1–12 pick a pattern (it switches at the end
of the bar). Pad 13 play/stop, 14 record, 15 clears the selected sound from the pattern,
16 tap tempo.</p>
<p><b>Knobs:</b> K1 tempo · K2 swing · K3 level · K4 tune · K5 decay (for the selected
sound) · K6 master volume.</p>
<p>This uses the MPD218's factory preset 1. If your pads send other notes, set them in
Settings → MPD218 &amp; MIDI.</p>"""


# ------------------------------------------------------------ step grid
class StepGrid(QWidget):
    """Instrument rows × 16 steps (one page). Click a step to toggle it,
    Shift-click for an accent, right-click to cycle soft/normal/accent.
    Click a name to select and hear it; M / S mute and solo."""
    selected = Signal(int)
    changed = Signal()

    NAME_W, MS_W, ROW_H = 120, 26, 28

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.page = 0
        self.flash: dict[int, int] = {}
        self.setMinimumSize(self.NAME_W + 2 * self.MS_W + 16 * 30, N_INST * self.ROW_H + 24)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    @property
    def p(self) -> Project:
        return self.win.p

    def _geom(self):
        x0 = self.NAME_W + 2 * self.MS_W + 8
        cw = (self.width() - x0 - 2) / 16
        rh = (self.height() - 24) / N_INST
        return x0, cw, rh

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = self.palette()
        x0, cw, rh = self._geom()
        pat = self.p.patterns[self.p.current]
        eng = self.win.engine
        play_step = eng.step if eng.playing else -1
        small = QFont(self.font())
        small.setPointSizeF(small.pointSizeF() * 0.85)
        # step numbers
        p.setFont(small)
        for s in range(16):
            gs = self.page * 16 + s
            r = QRectF(x0 + s * cw, 0, cw, 20)
            on_page = gs < pat.length
            p.setPen(QColor(ACCENT) if gs == play_step else
                     pal.color(QPalette.PlaceholderText if on_page else QPalette.Mid))
            p.drawText(r, Qt.AlignCenter, str(gs + 1))
        sel = self.win.ctl.selected
        any_solo = any(k.solo for k in self.p.kit)
        for i in range(N_INST):
            y = 24 + i * rh
            inst = self.p.kit[i]
            audible = (inst.solo if any_solo else not inst.mute)
            # name
            nr = QRectF(2, y + 2, self.NAME_W - 4, rh - 4)
            hot = self.flash.get(i, 0) > 0
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(GROUP_TINTS[i]).darker(250 if not hot else 110) if i == sel or hot
                       else pal.color(QPalette.AlternateBase))
            p.drawRoundedRect(nr, 4, 4)
            p.setPen(pal.color(QPalette.WindowText) if audible else pal.color(QPalette.PlaceholderText))
            p.setFont(self.font())
            p.drawText(nr.adjusted(8, 0, 0, 0), Qt.AlignVCenter, f"{i + 1:>2}  {inst.name}")
            # M / S
            for k, (label, on, col) in enumerate((("M", inst.mute, REC_RED), ("S", inst.solo, ACCENT))):
                r = QRectF(self.NAME_W + k * self.MS_W + 2, y + 4, self.MS_W - 4, rh - 8)
                p.setPen(QPen(pal.color(QPalette.Mid)))
                p.setBrush(QColor(col) if on else pal.color(QPalette.Button))
                p.drawRoundedRect(r, 3, 3)
                p.setPen(QColor("#111") if on else pal.color(QPalette.ButtonText))
                p.setFont(small)
                p.drawText(r, Qt.AlignCenter, label)
            # steps
            for s in range(16):
                gs = self.page * 16 + s
                r = QRectF(x0 + s * cw + 2, y + 3, cw - 4, rh - 6)
                beat_shade = (s // 4) % 2 == 0
                base = pal.color(QPalette.Button) if beat_shade else pal.color(QPalette.AlternateBase)
                if gs >= pat.length:
                    base = pal.color(QPalette.Base)
                v = int(pat.steps[i, gs]) if gs < pat.length else 0
                if v:
                    c = QColor(GROUP_TINTS[i])
                    if v >= ACCENT_VEL:
                        c = QColor(ACCENT)
                    c.setAlphaF(0.35 + 0.65 * v / 127)
                    fill = c
                else:
                    fill = base
                p.setPen(QPen(QColor(ACCENT), 2) if gs == play_step else Qt.NoPen)
                p.setBrush(fill)
                p.drawRoundedRect(r, 4, 4)
        p.end()

    def _hit(self, pos):
        x0, cw, rh = self._geom()
        if pos.y() < 24:
            return None
        i = int((pos.y() - 24) // rh)
        if not 0 <= i < N_INST:
            return None
        x = pos.x()
        if x < self.NAME_W:
            return ("name", i)
        if x < self.NAME_W + self.MS_W:
            return ("mute", i)
        if x < self.NAME_W + 2 * self.MS_W:
            return ("solo", i)
        if x >= x0:
            s = int((x - x0) // cw)
            if 0 <= s < 16:
                return ("step", i, self.page * 16 + s)
        return None

    def mousePressEvent(self, e):
        h = self._hit(e.position())
        if not h:
            return
        kit = self.p.kit
        if h[0] == "name":
            self.win.select(h[1], audition=True)
        elif h[0] == "mute":
            kit[h[1]].mute = not kit[h[1]].mute
        elif h[0] == "solo":
            kit[h[1]].solo = not kit[h[1]].solo
        elif h[0] == "step":
            pat = self.p.patterns[self.p.current]
            i, s = h[1], h[2]
            if s >= pat.length:
                return
            cur = int(pat.steps[i, s])
            if e.button() == Qt.RightButton:
                cycle = {0: 60, 60: DEFAULT_VEL, DEFAULT_VEL: ACCENT_VEL}
                pat.steps[i, s] = cycle.get(cur, 0)
            elif e.modifiers() & Qt.ShiftModifier:
                pat.steps[i, s] = 0 if cur == ACCENT_VEL else ACCENT_VEL
            else:
                pat.steps[i, s] = 0 if cur else DEFAULT_VEL
            self.win.select(i, audition=False)
        self.changed.emit()
        self.update()


# ------------------------------------------------------------ pad mirror
class PadMirror(QWidget):
    """The MPD218's 4×4 pads as they're laid out on the hardware
    (pad 1 bottom-left), showing what Bank A plays."""

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.flash: dict[int, int] = {}
        self.setFixedHeight(268)
        self.setMinimumWidth(240)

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
            p.drawText(r.adjusted(4, 4, -4, -4), Qt.AlignCenter | Qt.TextWordWrap,
                       self.win.p.kit[i].name)
        p.end()


class SettingsDialog(QDialog):
    def __init__(self, p: Project, parent=None):
        super().__init__(parent)
        self.setWindowTitle("MPD218 & MIDI settings")
        f = QFormLayout(self)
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


# ----------------------------------------------------------- main window
class MainWindow(QMainWindow):
    def __init__(self, project: Project, audio_factory=None, midi_factory=None):
        super().__init__()
        self.p = project
        self.path: Path | None = None
        self.engine = Engine(project)
        self.ctl = Controller(self.engine)
        self.audio = audio_factory(self.engine) if audio_factory else None
        self.midi = None
        if midi_factory:
            try:
                self.midi = midi_factory(self.ctl.note, self.ctl.cc)
            except Exception as e:  # noqa: BLE001
                self.midi_error = str(e)
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.resize(1240, 760)
        self._build()
        self._menu()
        self._load_inst_panel()
        QTimer(self, interval=30, timeout=self._tick).start()
        QTimer(self, interval=2000, timeout=self._scan).start()
        QTimer(self, interval=30000, timeout=self.autosave).start()
        self._scan()
        if self.midi:
            threading.Thread(target=self._midi_out_loop, daemon=True).start()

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
        tap.clicked.connect(self.ctl.tap)
        self.swing = QSlider(Qt.Horizontal)
        self.swing.setRange(0, 50)
        self.swing.setValue(int(self.p.swing * 100))
        self.swing.setFixedWidth(110)
        self.swing_lbl = QLabel()
        self.swing.valueChanged.connect(self._swing)
        self.master = QSlider(Qt.Horizontal)
        self.master.setRange(0, 100)
        self.master.setValue(int(self.p.master * 100))
        self.master.setFixedWidth(110)
        self.master.valueChanged.connect(lambda v: setattr(self.p, "master", v / 100))
        for w in (self.play_btn, self.rec_btn, QLabel("  Tempo"), self.bpm, tap,
                  QLabel("  Swing"), self.swing, self.swing_lbl, QLabel("  Volume"), self.master):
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

        pats = QHBoxLayout()
        pats.addWidget(QLabel("Pattern"))
        self.pat_btns = []
        grp = QButtonGroup(self)
        for n in range(N_PATTERNS):
            b = QPushButton(str(n + 1))
            b.setCheckable(True)
            b.setFixedSize(38, 32)
            b.clicked.connect(lambda _=False, k=n: self.choose_pattern(k))
            grp.addButton(b)
            self.pat_btns.append(b)
            pats.addWidget(b)
        copy = QPushButton("Copy to…")
        copy.clicked.connect(self.copy_pattern)
        clear = QPushButton("Clear")
        clear.clicked.connect(self.clear_pattern)
        pats.addWidget(copy)
        pats.addWidget(clear)
        pats.addStretch()
        self.song = QCheckBox("Song mode")
        self.song.setChecked(self.p.song_mode)
        self.song.toggled.connect(lambda on: setattr(self.p, "song_mode", on))
        self.chain = QLineEdit(" ".join(str(n + 1) for n in self.p.chain))
        self.chain.setPlaceholderText("Chain, e.g. 1 1 2 3")
        self.chain.setFixedWidth(180)
        self.chain.editingFinished.connect(self._set_chain)
        pats.addWidget(self.song)
        pats.addWidget(self.chain)
        root.addLayout(pats)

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
        hint = QLabel("Click a step to add or remove it · Shift-click for an accent · "
                      "right-click for soft / normal / accent · Space = play · R = record")
        hint.setForegroundRole(QPalette.PlaceholderText)
        left.addWidget(hint)
        mid.addLayout(left, 1)

        right = QVBoxLayout()
        ib = QGroupBox("Sound")
        f = QFormLayout(ib)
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
        self.note_spin = QSpinBox()
        self.note_spin.setRange(0, 127)
        self.note_spin.valueChanged.connect(
            lambda v: setattr(self.p.kit[self.ctl.selected], "midi_note", v))
        f.addRow("MIDI out note:", self.note_spin)
        row = QHBoxLayout()
        load = QPushButton(QIcon.fromTheme("document-open"), "Load sample…")
        load.clicked.connect(self.load_sample)
        builtin = QPushButton("Built-in")
        builtin.clicked.connect(self.use_builtin)
        row.addWidget(load)
        row.addWidget(builtin)
        f.addRow(row)
        self.sample_lbl = QLabel()
        self.sample_lbl.setForegroundRole(QPalette.PlaceholderText)
        self.sample_lbl.setWordWrap(True)
        f.addRow(self.sample_lbl)
        right.addWidget(ib)

        pb = QGroupBox("MPD218")
        pl = QVBoxLayout(pb)
        self.pads = PadMirror(self)
        pl.addWidget(self.pads)
        legend = QLabel("Bank <b>A</b> play · <b>B</b> steps · <b>C</b> patterns · "
                        "<a href='#'>guide</a>")
        legend.setTextFormat(Qt.RichText)
        legend.linkActivated.connect(lambda _: self.pad_guide())
        pl.addWidget(legend)
        right.addWidget(pb)
        right.addStretch()
        rw = QWidget()
        rw.setLayout(right)
        rw.setFixedWidth(300)
        mid.addWidget(rw)
        root.addLayout(mid, 1)
        self.setCentralWidget(c)

        self.ctrl_lbl = QLabel()
        self.statusBar().addPermanentWidget(self.ctrl_lbl)
        self.set_page(0)
        self._sync_pattern_ui()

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
        s = self.menuBar().addMenu("&Settings")
        a = QAction("MPD218 && MIDI…", self)
        a.triggered.connect(self.settings)
        s.addAction(a)
        h = self.menuBar().addMenu("&Help")
        a = QAction("About", self)
        a.triggered.connect(lambda: QMessageBox.about(
            self, APP_NAME, f"<h3>{APP_NAME}</h3><p>A 16-step drum machine for the Akai "
            "MPD218 on Linux, with built-in sounds, your own samples, patterns, song "
            "chains and live recording.</p>"))
        h.addAction(a)
        a = QAction("MPD218 pad guide", self)
        a.setShortcut("F1")
        a.triggered.connect(self.pad_guide)
        h.insertAction(h.actions()[0], a)

    def pad_guide(self):
        QMessageBox.information(self, "MPD218 pad guide", PAD_GUIDE)

    # ------------------------------------------------------------ helpers
    def _swing(self, v):
        self.p.swing = v / 100
        self.swing_lbl.setText(f"{50 + v // 2}%")

    def _set_length(self):
        self.p.patterns[self.p.current].length = self.len_combo.currentData()
        self.grid.update()

    def _set_chain(self):
        nums = []
        for tok in self.chain.text().replace(",", " ").split():
            if tok.isdigit() and 1 <= int(tok) <= N_PATTERNS:
                nums.append(int(tok) - 1)
        self.p.chain = nums
        self.chain.setText(" ".join(str(n + 1) for n in nums))

    def set_page(self, n):
        self.grid.page = self.ctl.page = n
        self.page_btns[n].setChecked(True)
        self.grid.update()

    def choose_pattern(self, n):
        self.engine.queue_pattern(n)
        self._sync_pattern_ui()

    def _sync_pattern_ui(self):
        cur = self.p.current
        q = self.engine.queued_pattern
        for n, b in enumerate(self.pat_btns):
            b.setChecked(n == cur)
            has = bool(self.p.patterns[n].steps.any())
            style = ""
            if n == q:
                style = f"QPushButton {{ border: 2px solid {ACCENT}; }}"
            elif has and n != cur:
                style = f"QPushButton {{ color: {ACCENT}; }}"
            if n == cur:
                style += f"QPushButton:checked {{ background: {BLUE}; color: white; font-weight: bold; }}"
            b.setStyleSheet(style)
        self.len_combo.blockSignals(True)
        self.len_combo.setCurrentIndex(self.len_combo.findData(self.p.patterns[cur].length))
        self.len_combo.blockSignals(False)
        for k, b in enumerate(self.page_btns):
            b.setEnabled(k * 16 < self.p.patterns[cur].length)
        if self.grid.page * 16 >= self.p.patterns[cur].length:
            self.set_page(0)
        self.grid.update()

    def copy_pattern(self):
        from PySide6.QtWidgets import QInputDialog
        n, ok = QInputDialog.getInt(self, "Copy pattern", "Copy to pattern:",
                                    (self.p.current + 1) % N_PATTERNS + 1, 1, N_PATTERNS)
        if ok:
            src, dst = self.p.patterns[self.p.current], self.p.patterns[n - 1]
            dst.steps[:] = src.steps
            dst.length = src.length
            self._sync_pattern_ui()

    def clear_pattern(self):
        if QMessageBox.question(self, "Clear", f"Clear pattern {self.p.current + 1}?") == QMessageBox.Yes:
            self.p.patterns[self.p.current].steps[:] = 0
            self._sync_pattern_ui()

    def _grid_changed(self):
        self._sync_pattern_ui()
        self._load_inst_panel()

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
        self.inst_name.setText(inst.name)
        vals = {"level": inst.level * 100, "tune": inst.tune, "decay": inst.decay * 100,
                "pan": inst.pan * 100}
        for k, s in self.sliders.items():
            s.blockSignals(True)
            s.setValue(int(round(vals[k])))
            s.blockSignals(False)
        for w, v in ((self.choke, inst.choke), (self.note_spin, inst.midi_note)):
            w.blockSignals(True)
            w.setValue(v)
            w.blockSignals(False)
        self.sample_lbl.setText(f"Sample: {Path(inst.sample).name}" if inst.sample
                                else "Built-in sound")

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
        if inst.name == sounds.BUILTIN[i][0]:
            inst.name = Path(path).stem[:18]
        self.engine.load_sound(i)
        self.select(i, audition=True)

    def use_builtin(self):
        i = self.ctl.selected
        self.p.kit[i].sample = ""
        self.p.kit[i].name = sounds.BUILTIN[i][0]
        self.engine.load_sound(i)
        self.select(i, audition=True)

    # ---------------------------------------------------------- transport
    def toggle_play(self):
        if self.engine.playing:
            self.engine.stop()
        else:
            self.engine.play()
        self._sync_transport()

    def toggle_rec(self):
        self.engine.recording = not self.engine.recording
        if self.engine.recording and not self.engine.playing:
            self.engine.play()
        self._sync_transport()

    def _sync_transport(self):
        self.play_btn.setChecked(self.engine.playing)
        self.play_btn.setText("■  Stop" if self.engine.playing else "▶  Play")
        self.rec_btn.setChecked(self.engine.recording)

    # --------------------------------------------------------------- tick
    def _tick(self):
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
            if kind == "pattern":
                self._sync_pattern_ui()
        for d in (self.grid.flash, self.pads.flash):
            for k in list(d):
                d[k] -= 1
                if d[k] <= 0:
                    del d[k]
        if self.engine.playing:
            pat = self.p.patterns[self.p.current]
            if self.follow.isChecked() and pat.length > 16:
                pg = self.engine.step // 16
                if pg != self.grid.page:
                    self.set_page(pg)
            if self.engine.queued_pattern is None and not self.pat_btns[self.p.current].isChecked():
                self._sync_pattern_ui()
        if self.engine.recording:
            self._sync_pattern_ui()
        self.grid.update()
        self.pads.update()

    def _scan(self):
        parts = []
        if self.audio is None or not getattr(self.audio, "stream", None):
            err = getattr(self.audio, "error", "") if self.audio else "off"
            parts.append(f"<span style='color:{REC_RED}'>● No audio ({err[:60]})</span>")
        else:
            parts.append(f"<span style='color:#27ae60'>● Audio {self.audio.latency_ms:.0f} ms</span>")
        if self.midi:
            names = self.midi.scan()
            parts.append(f"<span style='color:#27ae60'>● {', '.join(names)}</span>" if names
                         else "<span style='color:#f67400'>○ MPD218 not found</span>")
        self.ctrl_lbl.setText("  ".join(parts))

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
        for i in range(N_INST):
            self.engine.load_sound(i)
        self.bpm.setValue(self.p.bpm)
        self.swing.setValue(int(self.p.swing * 100))
        self.master.setValue(int(self.p.master * 100))
        self.song.setChecked(self.p.song_mode)
        self.chain.setText(" ".join(str(n + 1) for n in self.p.chain))
        self._sync_transport()
        self._sync_pattern_ui()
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
            f"pattern {self.p.current + 1}"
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
        from .midi import Midi
        midi_factory = Midi
    win = MainWindow(project, Audio, midi_factory)
    win.show()
    if win.audio and not win.audio.stream:
        QMessageBox.warning(win, APP_NAME, "No sound output could be opened:\n"
                            f"{win.audio.error}\n\nIs PortAudio installed (sudo dnf install portaudio)?")
    return app.exec()
