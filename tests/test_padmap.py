"""Controller maps, and choosing controllers."""
import json
import os

import pytest

from beatpad import padmap
from beatpad.controller import KNOBS


def test_a_map_there_and_back():
    d = padmap.make((36, 52, 68), (3, 9, 12, 13, 14, 15), ["LPD8", ""])
    found = padmap.parse(json.dumps(d))
    assert found.pop("controllers") == ["LPD8"]
    assert found == {"Bank A": 36, "Bank B": 52, "Bank C": 68, **dict(zip(KNOBS, (3, 9, 12, 13, 14, 15)))}


def test_wrong_files_say_why():
    for text, why in (("nonsense", "map file"), ("[]", "BeatPad map"),
                      ('{"format": "ouroboros-midi-map"}', "another app"),
                      ('{"format": "beatpad-pad-map", "version": 2}', "newer"),
                      ('{"format": "beatpad-pad-map", "bindings": [{"control": "Bank A", "note": 200}, 3]}', "no controls")):
        with pytest.raises(ValueError, match=why):
            padmap.parse(text)


@pytest.fixture
def dialog(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    from PySide6.QtWidgets import QApplication
    import beatpad.gui as g
    from beatpad.model import starter_project

    class Midi:
        wanted: set = set()

        def __init__(self, *_a, **_k):
            pass

        def scan(self):
            return sorted(self.wanted)

        def available(self):
            return ["Akai LPD8", "Launchkey"]

        def send_clock(self, *_a):
            pass

        def close(self):
            pass
    app = QApplication.instance() or QApplication([])
    g.save_controllers({"Launchkey"})
    w = g.MainWindow(starter_project(), midi_factory=Midi)
    app.processEvents()
    yield g, w, tmp_path
    w.engine.stop()
    w.close()


def test_import_sets_the_notes_and_ticks_the_controller(dialog):
    g, w, tmp = dialog
    assert w.midi.wanted == {"Launchkey"}
    d = g.SettingsDialog(w.p, w)
    assert [(n, b.isChecked()) for n, b in d.controllers] == [("Akai LPD8", False), ("Launchkey", True)]
    f = tmp / "map.json"
    padmap.save(f, padmap.make((40, 56, 72), (1, 2, 3, 4, 5, 6), ["lpd8"]))
    d.import_map(f)
    d.apply(w.p)
    assert (w.p.bank_a, w.p.bank_b, w.p.bank_c, w.p.knob_ccs) == (40, 56, 72, [1, 2, 3, 4, 5, 6])
    assert all(b.isChecked() for _n, b in d.controllers)
    d.export_map(tmp / "out.json")
    out = json.loads((tmp / "out.json").read_text())
    assert out["controllers"] == ["Akai LPD8", "Launchkey"] and len(out["bindings"]) == 9
