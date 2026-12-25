"""Controller maps: which notes a controller's pads send and which CCs its knobs do, as a
small file to share (the controller map library on williammaitland.net takes them)."""
from __future__ import annotations

import json
from pathlib import Path

from . import __version__
from .controller import KNOBS

FORMAT = "beatpad-pad-map"
VERSION = 1
LIBRARY = "https://williammaitland.net/controller-maps"
BANKS = ("Bank A", "Bank B", "Bank C")


def make(banks, knobs, controllers=()) -> dict:
    """banks: the first note of each; knobs: each knob's CC."""
    return {"format": FORMAT, "version": VERSION, "name": "Ouroboros BeatPad pad map",
            "made_by": f"Ouroboros BeatPad {__version__}",
            "controllers": [c for c in controllers if c],
            "bindings": [{"control": n, "note": int(v)} for n, v in zip(BANKS, banks)]
            + [{"control": n, "cc": int(v)} for n, v in zip(KNOBS, knobs)]}


def parse(text: str) -> dict:
    """{control: number}, for the controls that are in the map, and "controllers": parts
    of the names of the ones it's for. ValueError if it isn't one."""
    try:
        d = json.loads(text)
    except ValueError:
        raise ValueError("it isn't a map file") from None
    if not isinstance(d, dict) or d.get("format") != FORMAT:
        other = d.get("format") if isinstance(d, dict) else None
        raise ValueError("it's a map for another app" if other in ("ouroboros-midi-map", "ouroboros-synth-midi-map")
                         else "it isn't a BeatPad map")
    if isinstance(d.get("version"), int) and d["version"] > VERSION:
        raise ValueError("it's from a newer version of BeatPad")
    found = {}
    for b in d["bindings"] if isinstance(d.get("bindings"), list) else []:
        name = b.get("control") if isinstance(b, dict) else None
        kind = "note" if name in BANKS else "cc" if name in KNOBS else None
        v = b.get(kind) if kind else None
        if kind and type(v) is int and 0 <= v <= 127:
            found[name] = v
    if not found:
        raise ValueError("it has no controls in it")
    hints = d.get("controllers")
    found["controllers"] = [h.strip()[:60] for h in hints[:4] if isinstance(h, str) and len(h.strip()) > 2] \
        if isinstance(hints, list) else []
    return found


def load(path) -> dict:
    return parse(Path(path).read_text(encoding="utf-8"))


def save(path, d: dict) -> None:
    Path(path).write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
