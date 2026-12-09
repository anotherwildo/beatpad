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
