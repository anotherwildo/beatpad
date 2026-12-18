"""Opens the window off screen and uses the new controls."""
import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def win(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    from PySide6.QtWidgets import QApplication, QMessageBox
    import beatpad.gui as g
    from beatpad.model import starter_project
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    w = g.MainWindow(starter_project())
    w.show()
    app.processEvents()
    yield w
    w.engine.stop()
    w.close()


def test_kits_banks_and_pattern_tools(win):
    import beatpad.gui as g
    win.load_kit("TR-909 style")
    assert win.p.kit[0].voice == "909/kick" and "TR-909" in win.kit_lbl.text()
    win.choose_bank(2)
    win.choose_pattern(4)
    assert win.p.current == 36 and win.cur_lbl.text().startswith("C5")
    win.choose_bank(0)
    win.choose_pattern(0)
    win.copy_pattern()
    win.choose_pattern(7)
    win.paste_pattern()
    assert (win.p.patterns[7].steps == win.p.patterns[0].steps).all()
    win.double_pattern()
    assert win.pattern.length == 32 and win.page_btns[1].isEnabled()
    win.chain.setText("a1 b2, 3")
    win._set_chain()
    assert win.p.chain == [0, 17, 2] and win.chain.text() == "A1 B2 A3"
    assert g.pattern_label(63) == "D16"


def test_step_dialog_track_length_and_fill(win):
    import beatpad.gui as g
    d = g.StepDialog(win, 1, 4)
    d.prob.setValue(60)
    d.ratchet.setCurrentIndex(2)
    d.flam.setChecked(True)
    d.tune.setValue(-5)
    d.decay.setValue(40)
    d.apply()
    assert win.pattern.lock(1, 4) == {"prob": 60, "ratchet": 3, "flam": True,
                                      "tune": -5.0, "decay": 0.4}
    assert "ratchet ×3" in g.step_summary(win.pattern, 1, 4)
    win.select(4)
    win.track_len.setValue(5)
    assert win.pattern.track_len[4] == 5
    win.p.patterns[0].fill = -1
    win.make_fill()
    f = win.p.patterns[0].fill
    assert f >= 0 and (win.p.patterns[f].steps == win.p.patterns[0].steps).all()
    win.toggle_play()
    win._fill_down()
    assert win.engine.fill_req
    win._fill_up()
    win.toggle_play()
    win.grab()                                # paints every row without errors


def test_perform_controls(win, tmp_path, monkeypatch):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QDialog
    from beatpad import gui
    w = win
    w.make_variation()
    b = w.p.patterns[0].pair
    assert b > 0 and w.b_combo.currentData() == b
    w.ab_btn.click()
    assert w.p.current == b and "B" in w.ab_btn.text()
    w.mode_combo.setCurrentIndex(w.mode_combo.findData("perform"))
    assert w.p.mode == "perform" and w.pads.label(3) == "A4"
    w.mode_combo.setCurrentIndex(0)
    w.levels_combo.setCurrentIndex(w.levels_combo.findData("tune"))
    assert w.p.levels == "tune" and w.pads.label(0) == "-8 st"
    w.repeat_btn.setChecked(True)
    assert w.engine.repeat_on
    w.intro_combo.setCurrentIndex(w.intro_combo.findData(5))
    assert w.p.intro == 5
    # pad click and release
    w.levels_combo.setCurrentIndex(0)
    s = min(w.pads.width(), w.pads.height()) / 4
    pos = QPointF((w.pads.width() - 4 * s) / 2 + s * 1.5, s * 3.5)     # pad 2
    for t in (QMouseEvent.MouseButtonPress, QMouseEvent.MouseButtonRelease):
        w.pads.mousePressEvent(QMouseEvent(t, pos, pos, Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)) \
            if t == QMouseEvent.MouseButtonPress else \
            w.pads.mouseReleaseEvent(QMouseEvent(t, pos, pos, Qt.LeftButton, Qt.NoButton, Qt.NoModifier))
    assert w.ctl.selected == 1
    # chop onto pads
    import numpy as np
    from beatpad import analog
    from beatpad.chop import write_wav16
    x = np.zeros(96000, np.float32)
    for k in range(8):
        v = analog.VOICES["sr16/kick" if k % 2 == 0 else "sr16/snare"][1]()[:9000]
        x[k * 12000:k * 12000 + len(v)] += v * 0.8
    wav = tmp_path / "break.wav"
    write_wav16(wav, x)
    monkeypatch.setattr(gui.QFileDialog, "getOpenFileName", lambda *a, **k: (str(wav), ""))
    monkeypatch.setattr(gui.ChopDialog, "exec", lambda self: QDialog.Accepted)
    w.chop_sample()
    assert w.p.kit[0].name == "break 01" and w.p.kit[7].name == "break 08"
    w._sync_modes()
