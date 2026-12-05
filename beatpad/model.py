"""Patterns, kit settings and the saved project."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

from .sounds import BUILTIN

APP_NAME = "BeatPad"
APP_ID = "beatpad"
N_INST = 16
N_PATTERNS = 16
MAX_STEPS = 64
DEFAULT_VEL = 100
ACCENT_VEL = 127


def data_dir() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"))
    p = base / APP_ID
    p.mkdir(parents=True, exist_ok=True)
    return p


@dataclass
class Instrument:
    name: str
    sample: str = ""        # path to a WAV; "" = built-in sound
    level: float = 0.8      # 0..1.5
    tune: float = 0.0       # semitones, -12..12
    decay: float = 1.0      # 0.1..1 (fraction of the sound kept)
    pan: float = 0.0        # -1 (left) .. 1 (right)
    mute: bool = False
    solo: bool = False
    choke: int = 0          # instruments with the same non-zero group cut each other off
    midi_note: int = 36     # note sent on MIDI out (GM drum map by default)


def default_kit() -> list[Instrument]:
    kit = [Instrument(name, midi_note=note) for name, _, note in BUILTIN]
    kit[4].choke = kit[5].choke = 1  # closed hat chokes open hat
    kit[4].pan, kit[5].pan = 0.15, 0.15
    kit[6].pan, kit[8].pan = -0.3, 0.3
    kit[14].pan, kit[15].pan = -0.25, 0.25
    return kit


class Pattern:
    """Velocity per instrument per step (0 = off)."""

    def __init__(self, length: int = 16):
        self.length = length
        self.steps = np.zeros((N_INST, MAX_STEPS), np.uint8)

    def to_dict(self) -> dict:
        rows = {}
        for i in range(N_INST):
            nz = np.nonzero(self.steps[i])[0]
            if len(nz):
                rows[str(i)] = {str(int(s)): int(self.steps[i, s]) for s in nz}
        return {"length": self.length, "steps": rows}

    @classmethod
    def from_dict(cls, d: dict) -> "Pattern":
        p = cls(int(d.get("length", 16)))
        for i, row in d.get("steps", {}).items():
            for s, v in row.items():
                if int(i) < N_INST and int(s) < MAX_STEPS:
                    p.steps[int(i), int(s)] = min(127, int(v))
        return p


@dataclass
class Project:
    bpm: float = 100.0
    swing: float = 0.0          # 0..0.5 (0 = straight, 0.5 = heavy shuffle)
    master: float = 0.8
    kit: list = field(default_factory=default_kit)
    patterns: list = field(default_factory=lambda: [Pattern() for _ in range(N_PATTERNS)])
    current: int = 0            # pattern being edited/played
    chain: list = field(default_factory=list)  # song: pattern numbers, 0-based
    song_mode: bool = False
    # MPD218 mapping (factory preset 1)
    bank_a: int = 36            # play pads
    bank_b: int = 52            # step-edit pads
    bank_c: int = 68            # pattern / transport pads
    knob_ccs: list = field(default_factory=lambda: [3, 9, 12, 13, 14, 15])
    midi_channel: int = 10      # for MIDI out
    theme: str = "dark"

    def to_json(self) -> str:
        d = {k: v for k, v in asdict(self).items() if k not in ("kit", "patterns")}
        d["kit"] = [asdict(i) for i in self.kit]
        d["patterns"] = [p.to_dict() for p in self.patterns]
        d["format"] = "beatpad-1"
        return json.dumps(d, indent=1)

    @classmethod
    def from_json(cls, text: str) -> "Project":
        d = json.loads(text)
        p = cls()
        for k in ("bpm", "swing", "master", "current", "chain", "song_mode", "bank_a",
                  "bank_b", "bank_c", "knob_ccs", "midi_channel", "theme"):
            if k in d:
                setattr(p, k, d[k])
        if "kit" in d:
            base = default_kit()
            for i, inst in enumerate(d["kit"][:N_INST]):
                base[i] = Instrument(**{**asdict(base[i]), **inst})
            p.kit = base
        if "patterns" in d:
            pats = [Pattern.from_dict(x) for x in d["patterns"][:N_PATTERNS]]
            p.patterns = pats + [Pattern() for _ in range(N_PATTERNS - len(pats))]
        return p

    def save(self, path: str | Path) -> None:
        tmp = Path(str(path) + ".tmp")
        tmp.write_text(self.to_json())
        tmp.replace(path)

    @classmethod
    def load(cls, path: str | Path) -> "Project":
        return cls.from_json(Path(path).read_text())


def starter_project() -> Project:
    """A simple beat in pattern 1 so there's something to hear right away."""
    p = Project()
    s = p.patterns[0].steps
    for st in (0, 8, 10):
        s[0, st] = 120
    for st in (4, 12):
        s[1, st] = 110
    for st in range(0, 16, 2):
        s[4, st] = 127 if st % 4 == 0 else 80
    s[5, 14] = 90
    s2 = p.patterns[1].steps
    s2[:, :16] = s[:, :16]
    s2[2, 12] = 115
    s2[6, 13], s2[7, 14], s2[8, 15] = 100, 105, 110
    return p
