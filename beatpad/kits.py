"""Kits: the built-in machine kits and the kits you save yourself."""
from __future__ import annotations

import json
import re
from dataclasses import asdict
from pathlib import Path

from .model import N_INST, Instrument, data_dir, default_kit

# Pad 1 (bottom-left on the MPD218) to pad 16, in the same layout as the
# BeatPad kit so patterns sound sensible whichever kit plays them:
# (name, voice, MIDI note)
_808 = [
    ("Kick", "808/kick", 36), ("Snare", "808/snare", 38), ("Clap", "808/clap", 39),
    ("Rim", "808/rim", 37), ("Closed Hat", "808/closed_hat", 42),
    ("Open Hat", "808/open_hat", 46), ("Low Tom", "808/low_tom", 41),
    ("Mid Tom", "808/mid_tom", 45), ("High Tom", "808/high_tom", 48),
    ("Cymbal", "808/cymbal", 49), ("Short Cymbal", "808/cymbal_short", 51),
    ("Cowbell", "808/cowbell", 56), ("Clave", "808/clave", 75),
    ("Maracas", "808/maracas", 70), ("Low Conga", "808/low_conga", 64),
    ("High Conga", "808/high_conga", 63),
]
_909 = [
    ("Kick", "909/kick", 36), ("Snare", "909/snare", 38), ("Clap", "909/clap", 39),
    ("Rim", "909/rim", 37), ("Closed Hat", "909/closed_hat", 42),
    ("Open Hat", "909/open_hat", 46), ("Low Tom", "909/low_tom", 41),
    ("Mid Tom", "909/mid_tom", 45), ("High Tom", "909/high_tom", 48),
    ("Crash", "909/crash", 49), ("Ride", "909/ride", 51),
    ("Cowbell", "909/cowbell", 56), ("Clave", "909/clave", 75),
    ("Maracas", "909/maracas", 70), ("Low Conga", "909/low_conga", 64),
    ("High Conga", "909/high_conga", 63),
]
_CR78 = [
    ("Kick", "cr78/kick", 36), ("Snare", "cr78/snare", 38), ("Guiro", "cr78/guiro", 73),
    ("Rim", "cr78/rim", 37), ("Closed Hat", "cr78/closed_hat", 42),
    ("Open Hat", "cr78/open_hat", 46), ("Low Bongo", "cr78/low_bongo", 61),
    ("High Bongo", "cr78/high_bongo", 60), ("Metal Beat", "cr78/metal_beat", 81),
    ("Cymbal", "cr78/cymbal", 49), ("Tambourine", "cr78/tambourine", 54),
    ("Cowbell", "cr78/cowbell", 56), ("Clave", "cr78/clave", 75),
    ("Maracas", "cr78/maracas", 70), ("Low Conga", "cr78/low_conga", 64),
    ("High Conga", "cr78/high_conga", 63),
]
_LINN = [
    ("Kick", "linn/kick", 36), ("Snare", "linn/snare", 38), ("Clap", "linn/clap", 39),
    ("Sidestick", "linn/sidestick", 37), ("Closed Hat", "linn/closed_hat", 42),
    ("Open Hat", "linn/open_hat", 46), ("Low Tom", "linn/low_tom", 41),
    ("Mid Tom", "linn/mid_tom", 45), ("High Tom", "linn/high_tom", 48),
    ("Crash", "linn/crash", 49), ("Ride", "linn/ride", 51),
    ("Cowbell", "linn/cowbell", 56), ("Tambourine", "linn/tambourine", 54),
    ("Cabasa", "linn/cabasa", 69), ("Low Conga", "linn/low_conga", 64),
    ("High Conga", "linn/high_conga", 63),
]

# SR-16 style: an acoustic kit with dynamic articulation on every drum.
_SR16 = [
    ("Kick", "sr16/kick", 36), ("Snare", "sr16/snare", 38),
    ("Ambient Snare", "sr16/ambient_snare", 40), ("Sidestick", "sr16/sidestick", 37),
    ("Closed Hat", "sr16/closed_hat", 42), ("Open Hat", "sr16/open_hat", 46),
    ("Low Tom", "sr16/low_tom", 41), ("Mid Tom", "sr16/mid_tom", 45),
    ("High Tom", "sr16/high_tom", 48), ("Crash", "sr16/crash", 49), ("Ride", "sr16/ride", 51),
    ("Cowbell", "sr16/cowbell", 56), ("Tambourine", "sr16/tambourine", 54),
    ("Shaker", "sr16/shaker", 70), ("Low Conga", "sr16/low_conga", 64),
    ("High Conga", "sr16/high_conga", 63),
]

BUILTIN_KITS = {
    "BeatPad": None,
    "TR-808 style": _808,
    "TR-909 style": _909,
    "CR-78 style": _CR78,
    "LinnDrum style": _LINN,
    "SR-16 style": _SR16,
}

# Settings kept in a kit file (mute and solo belong to the moment, not the kit).
_KIT_FIELDS = ("name", "sample", "voice", "level", "tune", "decay", "pan", "choke", "midi_note",
               "dynamic")


def builtin_kit(name: str) -> list[Instrument]:
    layout = BUILTIN_KITS[name]
    kit = default_kit()              # same pans and hat choke for every machine
    if layout:
        for inst, (label, voice, note) in zip(kit, layout):
            inst.name, inst.voice, inst.midi_note = label, voice, note
            inst.dynamic = layout is _SR16
    return kit


def kits_dir() -> Path:
    d = data_dir() / "kits"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _file_for(name: str) -> Path:
    safe = re.sub(r"[^\w .-]", "", name).strip() or "Kit"
    return kits_dir() / f"{safe}.json"


def saved_kits() -> list[str]:
    out = []
    for f in sorted(kits_dir().glob("*.json")):
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")).get("name") or f.stem)
        except (OSError, ValueError):
            continue
    return out


def save_kit(name: str, kit: list[Instrument]) -> Path:
    path = _file_for(name)
    d = {"format": "beatpad-kit-1", "name": name,
         "sounds": [{k: v for k, v in asdict(i).items() if k in _KIT_FIELDS} for i in kit]}
    path.write_text(json.dumps(d, indent=1), encoding="utf-8")
    return path


def load_kit_file(path: str | Path) -> tuple[str, list[Instrument]]:
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    kit = default_kit()
    for i, s in enumerate(d.get("sounds", [])[:N_INST]):
        kit[i] = Instrument(**{**asdict(kit[i]), **{k: v for k, v in s.items() if k in _KIT_FIELDS}})
    return d.get("name") or Path(path).stem, kit


def load_kit(name: str) -> list[Instrument]:
    """A built-in kit by name, or one you saved."""
    if name in BUILTIN_KITS:
        return builtin_kit(name)
    for f in kits_dir().glob("*.json"):
        try:
            n, kit = load_kit_file(f)
        except (OSError, ValueError, TypeError):
            continue
        if n == name:
            return kit
    raise KeyError(name)


def delete_kit(name: str) -> bool:
    for f in kits_dir().glob("*.json"):
        try:
            if (json.loads(f.read_text(encoding="utf-8")).get("name") or f.stem) == name:
                f.unlink()
                return True
        except (OSError, ValueError):
            continue
    return False
