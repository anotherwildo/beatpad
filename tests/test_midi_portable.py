"""The macOS/Windows MIDI code, against a stand-in for RtMidi (no MIDI hardware needed)."""
import sys
import types

import pytest


class FakeError(Exception):
    pass


@pytest.fixture
def rt(monkeypatch):
    mod = types.SimpleNamespace(ins=[], outs=[], made=[], RtMidiError=FakeError)

    class Port:
        def __init__(self, name=""):
            self.opened, self.sent, self.deleted, self.cb = None, [], False, None
            mod.made.append(self)

        def get_ports(self):
            return list(mod.ins if isinstance(self, In) else mod.outs)

        def open_port(self, i, name):
            self.opened = self.get_ports()[i]

        def open_virtual_port(self, name):
            self.opened = name

        def send_message(self, m):
            self.sent.append(m)

        def close_port(self):
            pass

        def delete(self):
            self.deleted = True

    class In(Port):
        def ignore_types(self, sysex, timing, active_sense):
            assert not timing

        def set_callback(self, cb):
            self.cb = lambda msg: cb((msg, 0.0), None)

    mod.MidiIn, mod.MidiOut = In, type("Out", (Port,), {})
    mod.at = lambda name: next(p for p in mod.made if p.opened == name and not p.deleted)
    monkeypatch.setitem(sys.modules, "rtmidi", mod)
    return mod


def make(rt, **kw):
    from beatpad.midi_portable import Midi
    got = []
    m = Midi(lambda n, v: got.append(("on", n, v)), lambda c, v: got.append(("cc", c, v)),
             lambda n: got.append(("off", n)), lambda k, v, t: got.append((k, v)), **kw)
    return m, got


def test_controller_is_found_used_and_dropped(rt):
    m, got = make(rt, virtual=True)
    assert m.scan() == []
    rt.ins = ["Keystation 49", "Akai MPD218 0"]
    assert m.scan() == ["Akai MPD218 0"] == m.scan()
    dev = rt.at("Akai MPD218 0")
    for msg in ([0x99, 36, 100], [0x99, 36, 0], [0x89, 37, 64], [0xB0, 3, 90], [0xD9, 5]):
        dev.cb(msg)
    assert got == [("on", 36, 100), ("off", 36), ("off", 37), ("cc", 3, 90)]
    rt.ins = []
    assert m.scan() == [] and dev.deleted
    m.close()
    assert m.scan() == []


def test_mac_ports_send_and_follow(rt):
    m, got = make(rt, virtual=True)
    m.send_note(36, 100, 10)
    assert rt.at("BeatPad: drums out").sent == [[0x99, 36, 100], [0x89, 36, 0]]
    for k in ("start", "tick", "stop"):
        m.send_clock(k)
    assert rt.at("BeatPad: clock out").sent == [[0xFA], [0xF8], [0xFC]]
    cb = rt.at("BeatPad: clock in").cb
    for msg in ([0xF2, 4, 1], [0xFB], [0xF8], [0xFC]):
        cb(msg)
    assert got == [("spp", 132), ("continue", 0), ("tick", 0), ("stop", 0)]
    m.close()
    m.send_clock("tick")


def test_windows_uses_named_cables_when_there_are_any(rt):
    m, got = make(rt, virtual=False)
    m.scan()
    m.send_clock("tick")                       # no cable: nothing to send to, no error
    rt.outs = ["Microsoft GS Wavetable Synth 0", "BeatPad clock out 1"]
    rt.ins = ["BeatPad clock in 0", "BeatPad clock out 1"]
    assert m.scan() == []
    m.send_clock("tick")
    assert rt.at("BeatPad clock out 1").sent == [[0xF8]]
    rt.at("BeatPad clock in 0").cb([0xFA])
    assert got == [("start", 0)]
    rt.outs = []
    m.scan()
    m.send_clock("tick")


def test_files_go_where_each_system_keeps_them(monkeypatch, tmp_path):
    from beatpad import paths
    for v in ("XDG_DATA_HOME", "XDG_CONFIG_HOME"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setattr(paths.Path, "home", classmethod(lambda c: tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setattr(sys, "platform", "darwin")
    assert paths.data_base() == paths.config_base() == tmp_path / "Library" / "Application Support"
    monkeypatch.setattr(sys, "platform", "win32")
    assert paths.data_base() == tmp_path / "Roaming"
    monkeypatch.setattr(sys, "platform", "linux")
    assert paths.data_base() == tmp_path / ".local" / "share"
    assert paths.config_base() == tmp_path / ".config"


def test_any_controller_you_choose(rt, monkeypatch):
    m, got = make(rt, virtual=False)
    rt.ins = ["LPD8 0", "MPD218 1", "BeatPad clock in 2"]
    assert m.scan() == ["MPD218 1"]
    monkeypatch.setattr(sys, "platform", "win32")
    assert m.available() == ["LPD8"]
    m.wanted = {"LPD8"}
    assert m.scan() == ["LPD8 0", "MPD218 1"]
    rt.at("LPD8 0").cb([0x99, 40, 90])
    assert got == [("on", 40, 90)]
    # Windows renumbers the ports when something else is plugged in
    rt.ins = ["Other 0", "LPD8 1", "MPD218 2"]
    assert m.scan() == ["LPD8 1", "MPD218 2"]
    m.wanted = set()
    assert m.scan() == ["MPD218 2"]
    m.close()
