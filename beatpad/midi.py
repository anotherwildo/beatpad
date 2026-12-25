"""MIDI: input from the MPD218 (or any pad controller) and MIDI out so the
drum machine can also play other gear."""
from __future__ import annotations

import threading

import time

from alsa_midi import (ALSAError, ClockEvent, NoteOffEvent, NoteOnEvent, PortCaps,
                       PortType, SequencerClient, StartEvent, StopEvent)

from .midi_portable import HINTS
from .model import MIDI_NAME

CLOCK_EVENTS = {"ClockEvent": "tick", "StartEvent": "start", "StopEvent": "stop",
                "ContinueEvent": "continue", "SongPositionPointerEvent": "spp"}


class Midi:
    def __init__(self, on_note, on_cc, on_note_off=None, on_clock=None):
        self.on_note, self.on_cc, self.on_note_off = on_note, on_cc, on_note_off
        self.on_clock = on_clock
        self.client = SequencerClient(MIDI_NAME)
        t = PortType.MIDI_GENERIC | PortType.APPLICATION
        self.inp = self.client.create_port("pads in", PortCaps.WRITE | PortCaps.SUBS_WRITE, t)
        self.out = self.client.create_port("drums out", PortCaps.READ | PortCaps.SUBS_READ, t)
        # MIDI clock, to lead or follow other apps (such as the Ouroboros looper)
        self.clock_in = self.client.create_port("clock in", PortCaps.WRITE | PortCaps.SUBS_WRITE, t)
        self.clock_out = self.client.create_port("clock out", PortCaps.READ | PortCaps.SUBS_READ, t)
        self.connected: set = set()
        self._chosen: set = set()         # the connected ones that are there because you chose them
        self.names: dict = {}
        self.wanted: set[str] = set()     # other controllers to listen to, by name
        self._lock = threading.Lock()
        self._running = True
        threading.Thread(target=self._loop, daemon=True).start()

    def scan(self) -> list[str]:
        """Connect to any MPD218 found and the other controllers you chose; returns the
        names of connected ones."""
        with self._lock:
            ports = self.client.list_ports(input=True)
        for p in ports:
            if p.client_id == self.client.client_id:
                continue
            text = f"{p.client_name} {p.name}".lower()
            addr = (p.client_id, p.port_id)
            if (any(h in text for h in HINTS) or p.client_name in self.wanted) and addr not in self.connected:
                try:
                    with self._lock:
                        self.inp.connect_from(addr)
                    self.connected.add(addr)
                    self.names[addr] = p.client_name
                    if not any(h in text for h in HINTS):
                        self._chosen.add(addr)
                except ALSAError:
                    pass
        live = {(p.client_id, p.port_id) for p in ports}
        for gone in self.connected - live:
            self.connected.discard(gone)
            self.names.pop(gone, None)
            self._chosen.discard(gone)
        for addr, name in list(self.names.items()):       # no longer chosen
            if name not in self.wanted and addr in self._chosen:
                try:
                    with self._lock:
                        self.inp.disconnect_from(addr)
                except ALSAError:
                    pass
                self.connected.discard(addr)
                self.names.pop(addr, None)
                self._chosen.discard(addr)
        return sorted(set(self.names.values()))

    def available(self) -> list[str]:
        """The other controllers that could be chosen (an MPD218 is always used)."""
        with self._lock:
            ports = self.client.list_ports(input=True)
        # client 0 is the system's timer, 14 "Midi Through"
        return sorted({p.client_name for p in ports if p.client_id not in (0, 14, self.client.client_id)
                       and not any(h in f"{p.client_name} {p.name}".lower() for h in HINTS)})

    def send_note(self, note: int, vel: int, channel: int) -> None:
        with self._lock:
            try:
                self.client.event_output(NoteOnEvent(note, channel - 1, vel), port=self.out)
                self.client.event_output(NoteOffEvent(note, channel - 1, 0), port=self.out)
                self.client.drain_output()
            except ALSAError:
                pass

    def send_clock(self, kind: str) -> None:
        """Send "tick", "start" or "stop" on the clock out port."""
        ev = {"tick": ClockEvent, "start": StartEvent, "stop": StopEvent}[kind]()
        with self._lock:
            try:
                self.client.event_output(ev, port=self.clock_out)
                self.client.drain_output()
            except ALSAError:
                pass

    def close(self):
        self._running = False
        try:
            self.client.close()
        except ALSAError:
            pass

    def _loop(self):
        while self._running:
            try:
                ev = self.client.event_input(timeout=0.2)
            except ALSAError:
                continue
            if ev is None:
                continue
            name = type(ev).__name__
            if name == "NoteOnEvent" and ev.velocity > 0:
                self.on_note(ev.note, ev.velocity)
            elif name in ("NoteOffEvent", "NoteOnEvent"):   # note-on at 0 = note-off
                if self.on_note_off:
                    self.on_note_off(ev.note)
            elif name == "ControlChangeEvent":
                self.on_cc(ev.param, ev.value)
            elif self.on_clock and name in CLOCK_EVENTS:
                value = getattr(ev, "value", 0) if name == "SongPositionPointerEvent" else 0
                self.on_clock(CLOCK_EVENTS[name], value, time.perf_counter())
