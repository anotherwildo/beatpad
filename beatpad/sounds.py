"""Built-in drum sounds (synthesised, so the app ships no samples) and
WAV loading for your own samples."""
from __future__ import annotations

import struct
from pathlib import Path

import numpy as np

SR = 48000
_rng = np.random.default_rng(218)


def _t(sec: float) -> np.ndarray:
    return np.arange(int(SR * sec)) / SR


def _env(t, decay):
    return np.exp(-t / decay)


def _noise(n):
    return _rng.uniform(-1, 1, n)


def _hp(x, cutoff):
    """One-pole high-pass."""
    a = SR / (SR + 2 * np.pi * cutoff)
    y = np.empty_like(x)
    prev_x = prev_y = 0.0
    for i, v in enumerate(x):
        prev_y = a * (prev_y + v - prev_x)
        prev_x = v
        y[i] = prev_y
    return y


def _bp(x, f0, q=1.0):
    """Biquad band-pass (constant skirt gain)."""
    w0 = 2 * np.pi * f0 / SR
    alpha = np.sin(w0) / (2 * q)
    b0, b2 = alpha, -alpha
    a0, a1, a2 = 1 + alpha, -2 * np.cos(w0), 1 - alpha
    y = np.zeros_like(x)
    x1 = x2 = y1 = y2 = 0.0
    for i, v in enumerate(x):
        out = (b0 * v + b2 * x2 - a1 * y1 - a2 * y2) / a0
        x2, x1 = x1, v
        y2, y1 = y1, out
        y[i] = out
    return y


def _norm(x, peak=0.9):
    m = np.max(np.abs(x))
    return (x / m * peak).astype(np.float32) if m else x.astype(np.float32)


def _fade_in(x, ms=0.5):
    n = int(SR * ms / 1000)
    x[:n] *= np.linspace(0, 1, n)
    return x


def kick():
    t = _t(0.7)
    f = 48 + 110 * np.exp(-t / 0.035)
    ph = 2 * np.pi * np.cumsum(f) / SR
    body = np.sin(ph) * _env(t, 0.32)
    click = _noise(len(t)) * _env(t, 0.002) * 0.35
    return _norm(np.tanh(1.6 * (body + click)))


def snare():
    t = _t(0.35)
    tone = (np.sin(2 * np.pi * 185 * t) + 0.6 * np.sin(2 * np.pi * 330 * t)) * _env(t, 0.06)
    nz = _hp(_noise(len(t)), 1200) * _env(t, 0.11)
    return _norm(_fade_in(0.55 * tone + nz))


def clap():
    t = _t(0.4)
    nz = _bp(_noise(len(t)), 1100, 1.4)
    env = _env(t, 0.13)
    for d in (0.0, 0.011, 0.022):
        i = int(d * SR)
        env[i:i + int(0.006 * SR)] += np.linspace(1.2, 0, int(0.006 * SR))
    return _norm(nz * env)


def rim():
    t = _t(0.08)
    x = np.sin(2 * np.pi * 1700 * t) * _env(t, 0.008) + \
        _bp(_noise(len(t)), 3500, 3) * _env(t, 0.005)
    return _norm(x)


def _metal(sec, decay, cut):
    t = _t(sec)
    ratios = (2, 3, 4.16, 5.43, 6.79, 8.21)
    sq = sum(np.sign(np.sin(2 * np.pi * 40 * r * 7.3 * t)) for r in ratios)
    x = _hp(_bp(sq + 0.4 * _noise(len(t)), 10000, 0.7), cut)
    return x * _env(t, decay)


def closed_hat():
    return _norm(_fade_in(_metal(0.12, 0.025, 7000)), 0.7)


def open_hat():
    return _norm(_fade_in(_metal(0.8, 0.25, 6500)), 0.7)


def _tom(freq):
    t = _t(0.6)
    f = freq * (1 + 0.6 * np.exp(-t / 0.04))
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(t, 0.22)
    x += 0.05 * _noise(len(t)) * _env(t, 0.01)
    return _norm(x)


def low_tom():
    return _tom(90)


def mid_tom():
    return _tom(135)


def high_tom():
    return _tom(190)


def crash():
    t = _t(2.0)
    x = _hp(_noise(len(t)) + 0.3 * _metal(2.0, 10, 3000), 4000) * _env(t, 0.6)
    return _norm(_fade_in(x), 0.6)


def ride():
    t = _t(1.6)
    bell = sum(np.sin(2 * np.pi * f * t) for f in (520, 790, 1170)) * _env(t, 0.5) * 0.15
    x = _metal(1.6, 0.7, 5000) + bell
    return _norm(_fade_in(x), 0.6)


def cowbell():
    t = _t(0.35)
    x = (np.sign(np.sin(2 * np.pi * 540 * t)) + np.sign(np.sin(2 * np.pi * 800 * t)))
    x = _bp(x, 800, 2.5) * (0.6 * _env(t, 0.02) + 0.4 * _env(t, 0.12))
    return _norm(x)


def clave():
    t = _t(0.08)
    return _norm(np.sin(2 * np.pi * 2500 * t) * _env(t, 0.012))


def shaker():
    t = _t(0.18)
    env = np.minimum(t / 0.02, 1) * _env(t, 0.045)
    return _norm(_hp(_noise(len(t)), 5000) * env, 0.6)


def _conga(freq):
    t = _t(0.4)
    f = freq * (1 + 0.15 * np.exp(-t / 0.01))
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(t, 0.13)
    return _norm(x + 0.08 * _bp(_noise(len(t)), 2000, 2) * _env(t, 0.004))


def low_conga():
    return _conga(190)


def high_conga():
    return _conga(300)


# Pad 1 (bottom-left on the MPD218) to pad 16 (top-right).
BUILTIN = [
    ("Kick", kick, 36), ("Snare", snare, 38), ("Clap", clap, 39), ("Rim", rim, 37),
    ("Closed Hat", closed_hat, 42), ("Open Hat", open_hat, 46), ("Low Tom", low_tom, 41),
    ("Mid Tom", mid_tom, 45), ("High Tom", high_tom, 48), ("Crash", crash, 49),
    ("Ride", ride, 51), ("Cowbell", cowbell, 56), ("Clave", clave, 75),
    ("Shaker", shaker, 70), ("Low Conga", low_conga, 64), ("High Conga", high_conga, 63),
]

_cache: dict[int, np.ndarray] = {}


def builtin(i: int) -> np.ndarray:
    if i not in _cache:
        _cache[i] = BUILTIN[i][1]()
    return _cache[i]


# ------------------------------------------------------------ WAV files
def load_wav(path: str | Path) -> np.ndarray:
    """Load a WAV (PCM 8/16/24/32 or float) as mono float32 at SR."""
    data = Path(path).read_bytes()
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError("not a WAV file")
    pos, fmt, raw = 12, None, None
    while pos + 8 <= len(data):
        cid, size = data[pos:pos + 4], struct.unpack_from("<I", data, pos + 4)[0]
        if cid == b"fmt ":
            fmt = data[pos + 8:pos + 8 + size]
        elif cid == b"data":
            raw = data[pos + 8:pos + 8 + size]
        pos += 8 + size + (size & 1)
    if not fmt or raw is None:
        raise ValueError("missing fmt or data chunk")
    tag, ch, rate, _, _, bits = struct.unpack_from("<HHIIHH", fmt)
    if tag == 0xFFFE:
        tag = struct.unpack_from("<H", fmt, 24)[0]
    w = bits // 8
    raw = raw[:len(raw) // (w * ch) * w * ch]
    if tag == 1 and bits == 16:
        x = np.frombuffer(raw, "<i2") / 32768.0
    elif tag == 1 and bits == 24:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        x = np.where(v & 0x800000, v - 0x1000000, v) / 8388608.0
    elif tag == 1 and bits == 32:
        x = np.frombuffer(raw, "<i4") / 2147483648.0
    elif tag == 1 and bits == 8:
        x = (np.frombuffer(raw, np.uint8) - 128.0) / 128.0
    elif tag == 3 and bits in (32, 64):
        x = np.frombuffer(raw, "<f4" if bits == 32 else "<f8").astype(np.float64)
    else:
        raise ValueError(f"unsupported WAV encoding ({tag}, {bits}-bit)")
    x = x.reshape(-1, ch).mean(axis=1)
    if rate != SR and len(x) > 1:
        n = int(len(x) * SR / rate)
        x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x)
    return x.astype(np.float32)


def write_wav(path: str | Path, stereo: np.ndarray) -> None:
    """Write float stereo (n, 2) as 24-bit PCM at SR."""
    v = np.clip(np.round(stereo * 8388607.0), -8388608, 8388607).astype(np.int32).reshape(-1)
    b = np.empty((v.size, 3), np.uint8)
    b[:, 0], b[:, 1], b[:, 2] = v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF
    raw = b.tobytes()
    fmt = struct.pack("<HHIIHH", 1, 2, SR, SR * 6, 6, 24)
    body = b"WAVEfmt " + struct.pack("<I", 16) + fmt + b"data" + struct.pack("<I", len(raw)) + raw
    Path(path).write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)
