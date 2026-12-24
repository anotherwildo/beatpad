"""Patterns, kit settings and the saved project."""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

from .paths import data_base
from .sounds import BUILTIN

APP_NAME = "Ouroboros BeatPad"
# what other programs see as its MIDI name; saved connections depend on it
MIDI_NAME = "BeatPad"
APP_ID = "beatpad"
N_INST = 16
BANK_SIZE = 16
N_BANKS = 4
N_PATTERNS = BANK_SIZE * N_BANKS     # banks A–D, 16 patterns each
BANK_NAMES = "ABCD"
MAX_STEPS = 64
DEFAULT_VEL = 100
ACCENT_VEL = 127
MAX_RATCHET = 4

MODES = ("compose", "perform")
# 16 Levels: the pads play the selected sound at 16 velocities or 16 pitches.
LEVELS = ("off", "velocity", "tune")
# Note repeat rates, in 16th-note steps.
REPEAT_RATES = {"1/8": 2.0, "1/8T": 4 / 3, "1/16": 1.0, "1/16T": 2 / 3, "1/32": 0.5, "1/32T": 1 / 3}

# What a step can override (a "lock"), and the value each one has when not set.
LOCK_DEFAULTS = {"prob": 100, "ratchet": 1, "flam": False, "tune": 0.0, "decay": None}


def data_dir() -> Path:
    p = data_base() / APP_ID
    p.mkdir(parents=True, exist_ok=True)
    return p


def pattern_label(n: int) -> str:
    """0 → 'A1', 17 → 'B2'."""
    return f"{BANK_NAMES[n // BANK_SIZE]}{n % BANK_SIZE + 1}"


def parse_pattern(tok: str) -> int | None:
    """'B2' → 17. A plain number counts on from A1, so '17' is B1 (older
    projects wrote chains as plain numbers)."""
    tok = tok.strip().upper()
    m = re.fullmatch(r"([A-D])(\d{1,2})", tok)
    if m:
        k = int(m.group(2))
        return BANK_NAMES.index(m.group(1)) * BANK_SIZE + k - 1 if 1 <= k <= BANK_SIZE else None
    if tok.isdigit() and 1 <= int(tok) <= N_PATTERNS:
        return int(tok) - 1
    return None


def parse_chain(text: str) -> list[int]:
    out = []
    for tok in text.replace(",", " ").split():
        n = parse_pattern(tok)
        if n is not None:
            out.append(n)
    return out


def format_chain(chain: list[int]) -> str:
    return " ".join(pattern_label(n) for n in chain)


@dataclass
class Instrument:
    name: str
    sample: str = ""        # path to a WAV; "" = built-in sound
    voice: str = ""         # built-in sound, e.g. "808/kick"; "" = BeatPad's own for this pad
    level: float = 0.8      # 0..1.5
    tune: float = 0.0       # semitones, -12..12
    decay: float = 1.0      # 0.1..1 (fraction of the sound kept)
    pan: float = 0.0        # -1 (left) .. 1 (right)
    mute: bool = False
    solo: bool = False
    choke: int = 0          # instruments with the same non-zero group cut each other off
    midi_note: int = 36     # note sent on MIDI out (GM drum map by default)
    dynamic: bool = False   # dynamic articulation: softer hits sound darker, like the SR-16


def default_kit() -> list[Instrument]:
    kit = [Instrument(name, midi_note=note) for name, _, note in BUILTIN]
    kit[4].choke = kit[5].choke = 1  # closed hat chokes open hat
    kit[4].pan, kit[5].pan = 0.15, 0.15
    kit[6].pan, kit[8].pan = -0.3, 0.3
    kit[14].pan, kit[15].pan = -0.25, 0.25
    return kit


class Pattern:
    """Velocity per instrument per step (0 = off), plus the accent row,
    per-sound track lengths, per-step settings ("locks") and a fill."""

    def __init__(self, length: int = 16):
        self.length = length
        self.steps = np.zeros((N_INST, MAX_STEPS), np.uint8)
        self.accent = np.zeros(MAX_STEPS, bool)
        self.track_len = np.zeros(N_INST, np.uint8)   # 0 = same as the pattern
        self.locks: dict[tuple[int, int], dict] = {}
        self.fill = -1                                  # pattern played as this one's fill
        self.pair = -1                                  # its other variation (A <-> B)

    # ------------------------------------------------------------ queries
    def length_of(self, inst: int) -> int:
        return int(self.track_len[inst]) or self.length

    def is_empty(self) -> bool:
        return not self.steps.any() and not self.accent.any()

    def lock(self, inst: int, step: int) -> dict:
        """All step settings, with defaults filled in."""
        return {**LOCK_DEFAULTS, **self.locks.get((inst, step), {})}

    # ------------------------------------------------------------ editing
    def set_step(self, inst: int, step: int, vel: int) -> None:
        self.steps[inst, step] = max(0, min(127, vel))
        if not vel:
            self.locks.pop((inst, step), None)

    def set_lock(self, inst: int, step: int, **values) -> None:
        """Set step settings; a value equal to its default removes it."""
        cur = dict(self.locks.get((inst, step), {}))
        for k, v in values.items():
            if k not in LOCK_DEFAULTS:
                raise KeyError(k)
            if v is None or v == LOCK_DEFAULTS[k]:
                cur.pop(k, None)
            else:
                cur[k] = v
        if cur:
            self.locks[(inst, step)] = cur
        else:
            self.locks.pop((inst, step), None)

    def clear(self) -> None:
        self.steps[:] = 0
        self.accent[:] = False
        self.track_len[:] = 0
        self.locks.clear()

    def clear_track(self, inst: int) -> None:
        self.steps[inst] = 0
        self.locks = {k: v for k, v in self.locks.items() if k[0] != inst}

    def copy(self) -> "Pattern":
        p = Pattern(self.length)
        p.copy_from(self)
        return p

    def copy_from(self, other: "Pattern", with_fill: bool = False) -> None:
        self.length = other.length
        self.steps[:] = other.steps
        self.accent[:] = other.accent
        self.track_len[:] = other.track_len
        self.locks = {k: dict(v) for k, v in other.locks.items()}
        if with_fill:
            self.fill = other.fill
            self.pair = other.pair

    def double(self) -> bool:
        """Make the pattern twice as long, repeating what's there. False if it
        would go past 64 steps."""
        n = self.length
        if n * 2 > MAX_STEPS:
            return False
        self.steps[:, n:2 * n] = self.steps[:, :n]
        self.accent[n:2 * n] = self.accent[:n]
        for (i, s), v in list(self.locks.items()):
            if s < n and not self.track_len[i]:
                self.locks[(i, s + n)] = dict(v)
        self.length = n * 2
        return True

    def shift(self, by: int) -> None:
        """Move every step `by` steps later (negative = earlier), wrapping round."""
        n = self.length
        self.accent[:n] = np.roll(self.accent[:n], by)
        locks = {}
        for i in range(N_INST):
            L = self.length_of(i)
            self.steps[i, :L] = np.roll(self.steps[i, :L], by)
            for (j, s), v in self.locks.items():
                if j == i and s < L:
                    locks[(i, (s + by) % L)] = v
        self.locks = locks

    # -------------------------------------------------------- save / load
    def to_dict(self) -> dict:
        rows = {}
        for i in range(N_INST):
            nz = np.nonzero(self.steps[i])[0]
            if len(nz):
                rows[str(i)] = {str(int(s)): int(self.steps[i, s]) for s in nz}
        d = {"length": self.length, "steps": rows}
        if self.accent.any():
            d["accent"] = [int(s) for s in np.nonzero(self.accent)[0]]
        if self.track_len.any():
            d["track_len"] = {str(i): int(v) for i, v in enumerate(self.track_len) if v}
        if self.locks:
            d["locks"] = {f"{i}:{s}": v for (i, s), v in sorted(self.locks.items())}
        if self.fill >= 0:
            d["fill"] = self.fill
        if self.pair >= 0:
            d["pair"] = self.pair
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Pattern":
        p = cls(max(1, min(MAX_STEPS, int(d.get("length", 16)))))
        for i, row in d.get("steps", {}).items():
            for s, v in row.items():
                if int(i) < N_INST and int(s) < MAX_STEPS:
                    p.steps[int(i), int(s)] = min(127, int(v))
        for s in d.get("accent", []):
            if 0 <= int(s) < MAX_STEPS:
                p.accent[int(s)] = True
        for i, v in d.get("track_len", {}).items():
            if int(i) < N_INST:
                p.track_len[int(i)] = max(0, min(MAX_STEPS, int(v)))
        for key, v in d.get("locks", {}).items():
            i, s = (int(x) for x in key.split(":"))
            if i < N_INST and s < MAX_STEPS and isinstance(v, dict):
                p.locks[(i, s)] = {k: v[k] for k in v if k in LOCK_DEFAULTS}
        f = int(d.get("fill", -1))
        p.fill = f if 0 <= f < N_PATTERNS else -1
        b = int(d.get("pair", -1))
        p.pair = b if 0 <= b < N_PATTERNS else -1
        return p


@dataclass
class Project:
    bpm: float = 100.0
    swing: float = 0.0          # 0..0.5 (0 = straight, 0.5 = heavy shuffle)
    accent_amount: float = 0.5  # how much louder accented steps are (0..1)
    master: float = 0.8
    kit_name: str = "BeatPad"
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
    mode: str = "compose"       # "perform": bank A pads pick patterns instead of playing sounds
    count_in: bool = True       # one bar of clicks before recording from a stop
    click: bool = True          # metronome click while recording
    intro: int = -1             # pattern played once before the beat starts (-1 = none)
    outro: int = -1             # pattern played once when you press stop (-1 = none)
    levels: str = "off"         # 16 Levels: "off", "velocity" or "tune"
    repeat_rate: str = "1/16"   # note repeat rate

    def to_json(self) -> str:
        d = {k: v for k, v in asdict(self).items() if k not in ("kit", "patterns")}
        d["kit"] = [asdict(i) for i in self.kit]
        d["patterns"] = [p.to_dict() for p in self.patterns]
        d["format"] = "beatpad-2"
        return json.dumps(d, indent=1)

    @classmethod
    def from_json(cls, text: str) -> "Project":
        d = json.loads(text)
        p = cls()
        for k in ("bpm", "swing", "accent_amount", "master", "kit_name", "current", "chain",
                  "song_mode", "bank_a", "bank_b", "bank_c", "knob_ccs", "midi_channel", "theme",
                  "mode", "count_in", "click", "intro", "outro", "levels", "repeat_rate"):
            if k in d:
                setattr(p, k, d[k])
        if "kit" in d:
            base = default_kit()
            names = set(Instrument.__dataclass_fields__)
            for i, inst in enumerate(d["kit"][:N_INST]):
                base[i] = Instrument(**{**asdict(base[i]),
                                        **{k: v for k, v in inst.items() if k in names}})
            p.kit = base
        if "patterns" in d:
            pats = [Pattern.from_dict(x) for x in d["patterns"][:N_PATTERNS]]
            p.patterns = pats + [Pattern() for _ in range(N_PATTERNS - len(pats))]
        p.current = max(0, min(N_PATTERNS - 1, int(p.current)))
        p.chain = [int(n) for n in p.chain if 0 <= int(n) < N_PATTERNS]
        p.mode = p.mode if p.mode in MODES else "compose"
        p.levels = p.levels if p.levels in LEVELS else "off"
        p.repeat_rate = p.repeat_rate if p.repeat_rate in REPEAT_RATES else "1/16"
        p.intro = int(p.intro) if 0 <= int(p.intro) < N_PATTERNS else -1
        p.outro = int(p.outro) if 0 <= int(p.outro) < N_PATTERNS else -1
        return p

    def make_variation(self, n: int) -> int:
        """Give pattern n a B variation: a copy of it in the first empty slot,
        linked both ways. Returns the new pattern's number, or -1 if every slot
        is in use. If n already has one, returns that."""
        pat = self.patterns[n]
        if pat.pair >= 0:
            return pat.pair
        used = {n} | {p.fill for p in self.patterns} | {p.pair for p in self.patterns}
        used |= set(self.chain) | {self.intro, self.outro}
        for k in range(N_PATTERNS):
            if k not in used and self.patterns[k].is_empty():
                b = self.patterns[k]
                b.copy_from(pat)
                b.fill = pat.fill
                pat.pair, b.pair = k, n
                return k
        return -1

    def save(self, path: str | Path) -> None:
        tmp = Path(str(path) + ".tmp")
        tmp.write_text(self.to_json(), encoding="utf-8")
        tmp.replace(path)

    @classmethod
    def load(cls, path: str | Path) -> "Project":
        return cls.from_json(Path(path).read_text(encoding="utf-8"))


def starter_project() -> Project:
    """A simple beat in pattern A1, with A2 as its fill, so there's something
    to hear right away."""
    p = Project()
    s = p.patterns[0].steps
    for st in (0, 8, 10):
        s[0, st] = 120
    for st in (4, 12):
        s[1, st] = 110
    for st in range(0, 16, 2):
        s[4, st] = 127 if st % 4 == 0 else 80
    s[5, 14] = 90
    p.patterns[0].accent[[0, 8]] = True
    s2 = p.patterns[1].steps
    s2[:, :16] = s[:, :16]
    s2[2, 12] = 115
    s2[6, 13], s2[7, 14], s2[8, 15] = 100, 105, 110
    p.patterns[0].fill = 1
    return p
