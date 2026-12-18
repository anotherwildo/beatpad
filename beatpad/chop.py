"""Sample chopping, MPC style: cut a loop or a recording into slices and put
one slice on each pad.

Slices are found at transients (where the level jumps) or cut into equal
lengths. Each cut is moved to the nearest zero crossing so it doesn't click,
and each slice gets a short fade at the end. The slices are written as 16-bit
WAVs to <data dir>/chops/<name>/ so the project (and the BeatPad plugin, which
uses the same folder and the same method) can find them again.

The method, kept simple so the Rust plugin gives the same cuts:
  frames of WIN samples every HOP samples; energy per frame; log energy;
  onset strength = rise in log energy from the previous frame (never < 0);
  a frame is a candidate if it is a local peak of onset strength, above
  THRESH, and loud enough (within FLOOR_DB of the loudest frame);
  the strongest candidates are taken first, skipping any closer than
  MIN_GAP to one already taken, until there are `slices` starts (the first
  slice always starts at 0).
"""
from __future__ import annotations

import re
import struct
from pathlib import Path

import numpy as np

from .sounds import SR

HOP = 256
WIN = 512
THRESH = 0.15          # log10 energy rise (about 1.5 dB)
FLOOR_DB = 50.0
MIN_GAP = int(SR * 0.05)
SNAP = 256             # look this far either side for a zero crossing
FADE_OUT = int(SR * 0.005)
FADE_IN = int(SR * 0.0005)
MAX_SLICES = 16


def onset_strength(x: np.ndarray) -> np.ndarray:
    n = max(1, (len(x) - WIN) // HOP + 1)
    pad = np.zeros(max(len(x), (n - 1) * HOP + WIN), np.float64)
    pad[:len(x)] = x
    c = np.concatenate([[0.0], np.cumsum(pad * pad)])
    starts = np.arange(n) * HOP
    e = c[starts + WIN] - c[starts]
    log_e = np.log10(e + 1e-10)
    d = np.zeros(n)
    d[1:] = np.maximum(0.0, log_e[1:] - log_e[:-1])
    return d, e


def snap(x: np.ndarray, pos: int) -> int:
    """The zero crossing nearest pos (pos itself if none is close)."""
    if pos <= 0:
        return 0
    lo, hi = max(1, pos - SNAP), min(len(x) - 1, pos + SNAP)
    best, dist = pos, SNAP + 1
    for i in range(lo, hi + 1):
        if (x[i - 1] <= 0 < x[i]) or (x[i - 1] >= 0 > x[i]) or x[i] == 0:
            if abs(i - pos) < dist:
                best, dist = i, abs(i - pos)
    return best


def transient_starts(x: np.ndarray, slices: int) -> list[int]:
    d, e = onset_strength(x)
    loud = e.max() if len(e) else 0.0
    floor = loud * 10 ** (-FLOOR_DB / 10)
    cands = []
    for k in range(1, len(d)):
        nxt = d[k + 1] if k + 1 < len(d) else -1.0
        if d[k] > THRESH and d[k] >= d[k - 1] and d[k] > nxt and e[k] >= floor:
            cands.append((d[k], k))
    cands.sort(key=lambda c: (-c[0], c[1]))
    starts = [0]
    for _, k in cands:
        if len(starts) >= slices:
            break
        # the frame's energy rose over its window; the hit is near its middle
        pos = k * HOP + WIN // 2
        if pos < len(x) and all(abs(pos - s) >= MIN_GAP for s in starts):
            starts.append(pos)
    return sorted(snap(x, s) for s in starts)


def equal_starts(x: np.ndarray, slices: int) -> list[int]:
    return sorted({snap(x, len(x) * k // slices) for k in range(slices)})


def chop(x: np.ndarray, slices: int = 16, mode: str = "transient") -> list[np.ndarray]:
    """Cut x into up to `slices` pieces."""
    slices = max(1, min(MAX_SLICES, slices))
    starts = transient_starts(x, slices) if mode == "transient" else equal_starts(x, slices)
    ends = starts[1:] + [len(x)]
    out = []
    for a, b in zip(starts, ends):
        s = np.array(x[a:b], np.float32)
        if len(s) < 2:
            continue
        f = min(FADE_OUT, len(s) // 2)
        s[len(s) - f:] *= np.linspace(1.0, 0.0, f, dtype=np.float32)
        if a > 0:
            g = min(FADE_IN, len(s) // 2)
            s[:g] *= np.linspace(0.0, 1.0, g, dtype=np.float32)
        out.append(s)
    return out


def write_wav16(path: Path, x: np.ndarray) -> None:
    v = np.clip(np.round(x * 32767.0), -32768, 32767).astype("<i2").tobytes()
    fmt = struct.pack("<HHIIHH", 1, 1, SR, SR * 2, 2, 16)
    body = b"WAVEfmt " + struct.pack("<I", 16) + fmt + b"data" + struct.pack("<I", len(v)) + v
    path.write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)


def safe_stem(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9 _.-]+", "", Path(name).stem).strip(" .") or "chop"
    return s[:60]


def chop_to_files(x: np.ndarray, name: str, folder: Path, slices: int = 16,
                  mode: str = "transient") -> list[Path]:
    """Chop and write the slices as <folder>/<stem>/<stem> NN.wav."""
    stem = safe_stem(name)
    d = folder / stem
    d.mkdir(parents=True, exist_ok=True)
    for old in d.glob("*.wav"):
        old.unlink()
    paths = []
    for k, s in enumerate(chop(x, slices, mode)):
        p = d / f"{stem} {k + 1:02d}.wav"
        write_wav16(p, s)
        paths.append(p)
    return paths


def assign(kit, paths: list[Path], first: int = 0) -> list[int]:
    """Put the slices on pads first, first+1, … (as many as fit). Returns the
    pads changed."""
    changed = []
    for k, p in enumerate(paths):
        i = first + k
        if i >= len(kit):
            break
        inst = kit[i]
        inst.sample, inst.name = str(p), p.stem
        inst.tune, inst.decay, inst.choke, inst.dynamic = 0.0, 1.0, 0, False
        changed.append(i)
    return changed
