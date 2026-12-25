"""MIDI on macOS and Windows, through RtMidi (Linux uses ALSA, in midi.py).

On a Mac, BeatPad makes its own ports, as it does on Linux: "BeatPad: clock in",
"BeatPad: clock out" and "BeatPad: drums out". Windows doesn't let apps make
ports, so there BeatPad uses ports with those names if a virtual MIDI cable
program (such as loopMIDI) provides them: any port whose name has "BeatPad" and
"clock in", "clock out" or "drums out" in it.
"""
from __future__ import annotations

import re
import sys
import threading
import time

HINTS = ("mpd218", "mpd 218", "mpd2")
STATUS = {"tick": 0xF8, "start": 0xFA, "stop": 0xFC}
CLOCK_KINDS = {0xF8: "tick", 0xFA: "start", 0xFB: "continue", 0xFC: "stop"}
OWN = "BeatPad"


def is_own(name: str, port: str = "") -> bool:
    text = name.lower()
    return OWN.lower() in text and port in text


def device(name: str) -> str:
    """A port's name to remember it by. On Windows RtMidi puts the port's number at the end,
    which changes when other gear is plugged in."""
    return re.sub(r" \d+$", "", name) if sys.platform == "win32" else name


class Midi:
    def __init__(self, on_note, on_cc, on_note_off=None, on_clock=None, virtual=None):
        import rtmidi            # here, so Linux packages don't need it
        self._rt = rtmidi
        self.on_note, self.on_cc, self.on_note_off = on_note, on_cc, on_note_off
        self.on_clock = on_clock
        self.virtual = sys.platform != "win32" if virtual is None else virtual
        self._lock = threading.Lock()
        self._closed = False
        self._inputs: dict = {}                       # port name → open controller
        self.wanted: set[str] = set()                 # other controllers to listen to, by name
        # these two only list the ports (making new ones every scan would leak)
        self._list_in, self._list_out = rtmidi.MidiIn(name=OWN), rtmidi.MidiOut(name=OWN)
        self._own: dict = {"clock in": None, "clock out": None, "drums out": None}
        if self.virtual:
            for port in self._own:
                dev = self._new_input(self._clock_msg) if port == "clock in" \
                    else rtmidi.MidiOut(name=OWN)
                dev.open_virtual_port(f"{OWN}: {port}")
                self._own[port] = dev

    # ------------------------------------------------------------ connections
    def _new_input(self, handler):
        dev = self._rt.MidiIn(name=OWN)
        dev.ignore_types(sysex=True, timing=False, active_sense=True)
        dev.set_callback(lambda event, _data=None: handler(event[0]))
        return dev

    def _open(self, dev, names: list[str], name: str):
        """Open a port by its name; None if it can't be (gone, or in use)."""
        try:
            dev.open_port(names.index(name), f"{OWN} port")
            return dev
        except (ValueError, self._rt.RtMidiError, OSError):
            dev.delete()
            return None

    @staticmethod
    def _shut(dev) -> None:
        dev.close_port()
        dev.delete()

    def scan(self) -> list[str]:
        """Connect to any MPD218 found and the other controllers you chose; returns the
        names of connected ones."""
        if self._closed:
            return []
        ins = self._list_in.get_ports()
        for name in [n for n in self._inputs if n not in ins or not self._takes(n)]:
            self._shut(self._inputs.pop(name))
        for name in ins:
            if name not in self._inputs and self._takes(name):
                dev = self._open(self._new_input(self._control_msg), ins, name)
                if dev:
                    self._inputs[name] = dev
        if not self.virtual:
            self._scan_cables(ins)
        return sorted(self._inputs)

    def _takes(self, name: str) -> bool:
        return not is_own(name) and (any(h in name.lower() for h in HINTS) or device(name) in self.wanted)

    def available(self) -> list[str]:
        """The other controllers that could be chosen (an MPD218 is always used)."""
        return sorted({device(n) for n in self._list_in.get_ports()
                       if not is_own(n) and not any(h in n.lower() for h in HINTS)}) if not self._closed else []

    def _scan_cables(self, ins: list[str]) -> None:
        outs = self._list_out.get_ports()
        for port, dev in list(self._own.items()):
            names = ins if port == "clock in" else outs
            found = next((n for n in names if is_own(n, port)), None)
            if dev and not found:
                with self._lock:
                    self._own[port] = None
                self._shut(dev)
            elif found and not dev:
                new = self._new_input(self._clock_msg) if port == "clock in" \
                    else self._rt.MidiOut(name=OWN)
                new = self._open(new, names, found)
                with self._lock:
                    self._own[port] = new

    # --------------------------------------------------------------- messages
    def _control_msg(self, msg) -> None:
        kind = msg[0] & 0xF0
        if kind == 0x90 and msg[2] > 0:
            self.on_note(msg[1], msg[2])
        elif kind in (0x80, 0x90):                    # note-on at 0 = note-off
            if self.on_note_off:
                self.on_note_off(msg[1])
        elif kind == 0xB0:
            self.on_cc(msg[1], msg[2])

    def _clock_msg(self, msg) -> None:
        if not self.on_clock:
            return
        if msg[0] in CLOCK_KINDS:
            self.on_clock(CLOCK_KINDS[msg[0]], 0, time.perf_counter())
        elif msg[0] == 0xF2:
            self.on_clock("spp", msg[1] | msg[2] << 7, time.perf_counter())

    def _send(self, port: str, *messages) -> None:
        with self._lock:
            dev = self._own[port]
            if dev is None:
                return
            try:
                for m in messages:
                    dev.send_message(m)
            except (self._rt.RtMidiError, OSError):
                pass

    def send_note(self, note: int, vel: int, channel: int) -> None:
        ch = channel - 1
        self._send("drums out", [0x90 | ch, note, vel], [0x80 | ch, note, 0])

    def send_clock(self, kind: str) -> None:
        """Send "tick", "start" or "stop" on the clock out port."""
        self._send("clock out", [STATUS[kind]])

    def close(self) -> None:
        self._closed = True
        with self._lock:
            own = [d for d in self._own.values() if d]
            self._own = dict.fromkeys(self._own)
        for dev in own + list(self._inputs.values()):
            self._shut(dev)
        self._inputs.clear()
