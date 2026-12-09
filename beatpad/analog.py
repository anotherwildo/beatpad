"""Analog-modeled drum voices in the style of classic drum machines.

These aren't samples of the real machines. Each sound is built the way the
original circuit makes it: the TR-808's drums are resonators "pinged" by a
short pulse (bridged-T networks), its hats and cymbal are six square-wave
oscillators through band-pass filters, the TR-909's kick is a swept oscillator
through a waveshaper and its cymbals were 6-bit samples, the CR-78 is soft
resonators and filtered noise, and the LinnDrum is acoustic drums played back
through 8-bit companded converters at about 28 kHz.

Rendering takes a moment, so each sound is cached in memory and on disk."""
from __future__ import annotations

import numpy as np

from .sounds import SR

try:                                    # much faster filters if SciPy is there
    from scipy.signal import lfilter as _lfilter
except ImportError:                     # pragma: no cover - depends on the system
    _lfilter = None

VERSION = 1  # bump when a sound changes, so disk caches are rebuilt


# ----------------------------------------------------------- building blocks
def _t(sec):
    return np.arange(int(SR * sec)) / SR


def _env(t, decay):
    return np.exp(-t / decay)


def _rng(seed):
    return np.random.default_rng(seed)


def _noise(n, seed=1):
    return _rng(seed).uniform(-1, 1, n)


def _iir(b, a, x):
    """Filter x with a fixed biquad (b, a normalised so a[0] == 1)."""
    x = np.asarray(x, float)
    if _lfilter is not None:
        return _lfilter(b, a, x)
    y = np.empty_like(x)
    x1 = x2 = y1 = y2 = 0.0
    b0, b1, b2 = b
    _, a1, a2 = a
    for i, v in enumerate(x):
        o = b0 * v + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        x2, x1, y2, y1 = x1, v, y1, o
        y[i] = o
    return y


def _bp(x, f0, q=1.0):
    """Band-pass, 0 dB at f0."""
    w = 2 * np.pi * f0 / SR
    al = np.sin(w) / (2 * q)
    a0 = 1 + al
    return _iir((al / a0, 0.0, -al / a0), (1.0, -2 * np.cos(w) / a0, (1 - al) / a0), x)


def _hp(x, f0, q=0.707):
    w = 2 * np.pi * f0 / SR
    al, c = np.sin(w) / (2 * q), np.cos(w)
    a0 = 1 + al
    return _iir(((1 + c) / 2 / a0, -(1 + c) / a0, (1 + c) / 2 / a0),
                (1.0, -2 * c / a0, (1 - al) / a0), x)


def _lp(x, f0, q=0.707):
    w = 2 * np.pi * f0 / SR
    al, c = np.sin(w) / (2 * q), np.cos(w)
    a0 = 1 + al
    return _iir(((1 - c) / 2 / a0, (1 - c) / a0, (1 - c) / 2 / a0),
                (1.0, -2 * c / a0, (1 - al) / a0), x)


def _reso(x, f, decay):
    """Two-pole resonator, like a bridged-T drum circuit: rings at f Hz and dies
    away to 1/e in `decay` seconds. f may be an array (a pitch sweep)."""
    x = np.asarray(x, float)
    r = np.exp(-1.0 / (decay * SR))
    if np.ndim(f) == 0:
        return _iir((1.0, 0.0, 0.0), (1.0, -2 * r * np.cos(2 * np.pi * f / SR), r * r), x)
    c = 2 * r * np.cos(2 * np.pi * np.asarray(f, float)[:len(x)] / SR)
    r2 = r * r
    y = np.empty_like(x)
    y1 = y2 = 0.0
    for i in range(len(x)):
        v = x[i] + c[i] * y1 - r2 * y2
        y[i], y2, y1 = v, y1, v
    return y


def _pulse(n, ms=0.6):
    """The short trigger pulse that 'pings' a resonator."""
    x = np.zeros(n)
    k = min(n, max(3, int(SR * ms / 1000)))
    x[:k] = np.hanning(k)
    return x


def _osc(freq_hz, t):
    """Sine with a (possibly swept) frequency."""
    f = np.broadcast_to(np.asarray(freq_hz, float), t.shape)
    return np.sin(2 * np.pi * np.cumsum(f) / SR)


def _square(f, t):
    return np.sign(np.sin(2 * np.pi * f * t + 0.3))


def _metal(freqs, t):
    """A bank of square-wave oscillators, the 808/606 cymbal source."""
    return sum(_square(f, t) for f in freqs) / len(freqs)


def _sat(x, drive):
    return np.tanh(drive * x) / np.tanh(drive)


def _fade_in(x, ms=0.4):
    n = int(SR * ms / 1000)
    x[:n] *= np.linspace(0, 1, n)
    return x


def _norm(x, peak=0.9):
    x = np.nan_to_num(np.asarray(x, float))
    m = np.max(np.abs(x))
    return (x / m * peak if m else x).astype(np.float32)


def _crush(x, bits):
    """Linear quantisation, like an early sample chip."""
    x = x / (np.max(np.abs(x)) or 1)
    q = 2 ** (bits - 1) - 1
    return np.round(x * q) / q


def _linn(x, rate=28000):
    """LinnDrum-style playback: ~28 kHz sample-and-hold, 8-bit µ-law, then the
    output filter."""
    n = len(x)
    idx = (np.floor(np.arange(n) * rate / SR) * SR / rate).astype(int)
    x = x[np.minimum(idx, n - 1)]
    x = x / (np.max(np.abs(x)) or 1)
    mu = 255.0
    y = np.sign(x) * np.log1p(mu * np.abs(x)) / np.log1p(mu)
    y = np.round(y * 127) / 127
    x = np.sign(y) * ((1 + mu) ** np.abs(y) - 1) / mu
    return _lp(x, 12000)


# The 808's six cymbal/hat oscillators (Hz) and a 909-ish set.
F808 = (205.3, 304.4, 369.6, 522.7, 540.0, 800.0)
F909 = (263.0, 400.0, 421.0, 474.0, 587.0, 845.0)
FLINN = (317.0, 421.0, 489.0, 587.0, 692.0, 845.0, 1010.0, 1243.0)


# ------------------------------------------------------------------ TR-808
def k808_kick():
    t = _t(1.3)
    f = 49 * (1 + 0.22 * np.exp(-t / 0.014))
    x = _reso(_pulse(len(t), 1.0), f, 0.42)
    x += 0.02 * _lp(_noise(len(t), 1), 3000) * _env(t, 0.002)
    return _norm(_sat(x / np.max(np.abs(x)), 1.4))


def k808_snare():
    t = _t(0.4)
    p = _pulse(len(t))
    tone = _reso(p, 238, 0.045) + 0.7 * _reso(p, 476, 0.03)
    tone /= np.max(np.abs(tone))
    snappy = _hp(_noise(len(t), 2), 1800) * _env(t, 0.075)
    return _norm(_fade_in(0.6 * tone + 0.55 * snappy))


def k808_clap():
    t = _t(0.5)
    nz = _bp(_noise(len(t), 3), 1000, 1.6)
    env = np.zeros(len(t))
    for d in (0.0, 0.009, 0.018, 0.027):
        seg = t[t < 0.012]
        i = int(d * SR)
        env[i:i + len(seg)] += np.exp(-seg / 0.004)
    tail = np.where(t > 0.027, _env(np.maximum(t - 0.027, 0), 0.12), 0)
    return _norm(nz * (env + 0.9 * tail))


def k808_rim():
    t = _t(0.1)
    p = _pulse(len(t), 0.3)
    x = _reso(p, 1667, 0.007) + 0.6 * _reso(p, 500, 0.01)
    return _norm(_sat(_hp(x / np.max(np.abs(x)), 150), 2.5))


def _h808(decay, sec):
    t = _t(sec)
    src = _metal(F808, t)
    x = _hp(_bp(src, 7100, 1.2) + 0.25 * _bp(src, 3440, 1.5), 6000) * _env(t, decay)
    return _norm(_fade_in(x), 0.7)


def k808_closed_hat():
    return _h808(0.035, 0.2)


def k808_open_hat():
    return _h808(0.32, 1.2)


def _tom808(f):
    t = _t(0.8)
    x = _reso(_pulse(len(t), 0.8), f * (1 + 0.12 * np.exp(-t / 0.02)), 0.22)
    x /= np.max(np.abs(x))
    x += 0.06 * _lp(_noise(len(t), 5), 4000) * _env(t, 0.05)
    return _norm(x)


def k808_low_tom():
    return _tom808(85)


def k808_mid_tom():
    return _tom808(125)


def k808_high_tom():
    return _tom808(170)


def k808_cymbal():
    t = _t(2.2)
    src = _metal(F808, t)
    lo = _bp(src, 3440, 1.0) * _env(t, 0.9)
    hi = _bp(src, 7100, 1.0) * _env(t, 0.35)
    return _norm(_fade_in(_hp(0.6 * lo + hi, 2500)), 0.6)


def k808_cymbal_short():
    t = _t(1.0)
    src = _metal(F808, t)
    x = _hp(_bp(src, 5200, 1.2), 3000) * _env(t, 0.28)
    return _norm(_fade_in(x), 0.6)


def k808_cowbell():
    t = _t(0.45)
    x = _square(540, t) + _square(800, t)
    x = _bp(x, 900, 1.6) * (0.6 * _env(t, 0.01) + 0.4 * _env(t, 0.11))
    return _norm(_fade_in(x))


def k808_clave():
    t = _t(0.1)
    return _norm(_reso(_pulse(len(t), 0.2), 2450, 0.02))


def k808_maracas():
    t = _t(0.15)
    env = np.minimum(t / 0.003, 1) * _env(t, 0.025)
    return _norm(_hp(_noise(len(t), 7), 5000) * env, 0.6)


def _conga808(f, d):
    t = _t(0.45)
    return _norm(_reso(_pulse(len(t), 0.5), f * (1 + 0.08 * np.exp(-t / 0.006)), d))


def k808_low_conga():
    return _conga808(165, 0.12)


def k808_high_conga():
    return _conga808(250, 0.09)


# ------------------------------------------------------------------ TR-909
def k909_kick():
    t = _t(0.9)
    f = 52 + 190 * np.exp(-t / 0.016)
    x = _sat(_osc(f, t), 2.2) * (np.minimum(t / 0.0008, 1) * _env(t, 0.24))
    click = _hp(_noise(len(t), 11), 1500) * _env(t, 0.0015) * 0.5
    return _norm(_sat(x + click, 1.3))


def k909_snare():
    t = _t(0.45)
    drop = 1 + 0.3 * np.exp(-t / 0.01)
    tone = (_sat(_osc(190 * drop, t), 1.6) + 0.6 * _osc(340 * drop, t)) * _env(t, 0.07)
    snappy = _lp(_hp(_noise(len(t), 12), 1000), 9000) * _env(t, 0.15)
    return _norm(_fade_in(_sat(0.5 * tone + 0.7 * snappy, 1.5)))


def k909_clap():
    t = _t(0.5)
    nz = _bp(_noise(len(t), 13), 1200, 2.2)
    env = np.zeros(len(t))
    for d in (0.0, 0.01, 0.02):
        seg = t[t < 0.01]
        i = int(d * SR)
        env[i:i + len(seg)] += np.exp(-seg / 0.0035)
    tail = np.where(t > 0.02, _env(np.maximum(t - 0.02, 0), 0.18), 0)
    return _norm(nz * (env + 0.8 * tail))


def k909_rim():
    t = _t(0.1)
    p = _pulse(len(t), 0.3)
    x = _reso(p, 455, 0.01) + _reso(p, 1667, 0.006)
    x = x / np.max(np.abs(x)) + _hp(_noise(len(t), 14), 3000) * _env(t, 0.001)
    return _norm(_sat(x, 3))


def _cym909(sec, decay, hp, seed, bell=False):
    t = _t(sec)
    x = 0.6 * _metal(F909, t) + 0.5 * _noise(len(t), seed)
    if bell:
        x += sum(np.sin(2 * np.pi * f * t) for f in (1100, 1720, 2630)) * _env(t, decay * 0.4) * 0.4
    x = _hp(_bp(x, 9000, 0.6) + 0.3 * x, hp) * _env(t, decay)
    return _norm(_crush(_fade_in(x), 6), 0.65)   # the 909's cymbals were 6-bit samples


def k909_closed_hat():
    return _cym909(0.2, 0.04, 7000, 15)


def k909_open_hat():
    return _cym909(1.2, 0.33, 6500, 16)


def k909_crash():
    return _cym909(2.4, 0.75, 3500, 17)


def k909_ride():
    return _cym909(2.2, 0.9, 4500, 18, bell=True)


def _tom909(f):
    t = _t(0.7)
    x = _osc(f * (1 + 0.8 * np.exp(-t / 0.045)), t) * _env(t, 0.24)
    x += 0.15 * _lp(_noise(len(t), 19), 3000) * _env(t, 0.03)
    return _norm(_sat(x, 1.3))


def k909_low_tom():
    return _tom909(100)


def k909_mid_tom():
    return _tom909(145)


def k909_high_tom():
    return _tom909(200)


# ------------------------------------------------------------------ CR-78
def cr78_kick():
    t = _t(0.45)
    x = _reso(_pulse(len(t), 1.2), 62, 0.09)
    return _norm(_sat(x / np.max(np.abs(x)), 1.2))


def cr78_snare():
    t = _t(0.3)
    p = _pulse(len(t))
    tone = _reso(p, 220, 0.03) + 0.5 * _reso(p, 440, 0.02)
    tone /= np.max(np.abs(tone))
    nz = _bp(_noise(len(t), 21), 4000, 0.8) * _env(t, 0.06)
    return _norm(_fade_in(0.7 * tone + 0.6 * nz))


def cr78_rim():
    t = _t(0.08)
    p = _pulse(len(t), 0.3)
    return _norm(_reso(p, 1100, 0.008) + 0.5 * _reso(p, 420, 0.006))


def _hat78(decay, sec):
    t = _t(sec)
    x = _bp(_noise(len(t), 22), 9000, 0.9) + 0.15 * _hp(_metal(F808, t), 7000)
    return _norm(_fade_in(x * _env(t, decay)), 0.7)


def cr78_closed_hat():
    return _hat78(0.018, 0.12)


def cr78_open_hat():
    return _hat78(0.15, 0.7)


def cr78_cymbal():
    t = _t(1.8)
    x = _bp(_noise(len(t), 23), 6500, 0.7) + 0.4 * _hp(_metal(F808, t), 4000)
    return _norm(_fade_in(x * _env(t, 0.5)), 0.6)


def cr78_guiro():
    t = _t(0.22)
    env = np.zeros(len(t))
    for k in range(11):
        i = int((0.012 * k - 0.0003 * k * k) * SR)
        seg = t[t < 0.006]
        env[i:i + len(seg)] += np.exp(-seg / 0.002) * (0.5 + 0.05 * k)
    env *= _env(t, 0.12)
    return _norm(_bp(_noise(len(t), 24), 2800, 3) * env)


def cr78_tambourine():
    t = _t(0.3)
    env = np.zeros(len(t))
    for d in (0.0, 0.012, 0.025):
        i = int(d * SR)
        env[i:] += _env(t[:len(t) - i], 0.07)
    x = _hp(_noise(len(t), 25), 7000) + 0.4 * _reso(_noise(len(t), 26) * 0.05, 7200, 0.03)
    return _norm(x * env, 0.7)


def cr78_maracas():
    t = _t(0.12)
    env = np.minimum(t / 0.004, 1) * _env(t, 0.03)
    return _norm(_hp(_noise(len(t), 27), 6000) * env, 0.6)


def cr78_cowbell():
    t = _t(0.35)
    x = _bp(_square(800, t) + _square(1180, t), 1100, 1.6)
    return _norm(_fade_in(x * (0.5 * _env(t, 0.01) + 0.5 * _env(t, 0.1))))


def cr78_clave():
    t = _t(0.08)
    return _norm(_reso(_pulse(len(t), 0.2), 2600, 0.018))


def cr78_metal_beat():
    t = _t(0.3)
    x = _bp(_metal((587, 845, 1053, 1361), t), 3000, 1.5) * _env(t, 0.06)
    return _norm(_fade_in(x), 0.75)


def _drum78(f, d):
    t = _t(0.35)
    return _norm(_reso(_pulse(len(t), 0.4), f * (1 + 0.05 * np.exp(-t / 0.005)), d))


def cr78_low_bongo():
    return _drum78(290, 0.07)


def cr78_high_bongo():
    return _drum78(400, 0.06)


def cr78_low_conga():
    return _drum78(200, 0.09)


def cr78_high_conga():
    return _drum78(260, 0.08)


# --------------------------------------------------------------- LinnDrum
def linn_kick():
    t = _t(0.5)
    body = _osc(62 + 45 * np.exp(-t / 0.012), t) * _env(t, 0.16)
    beater = _lp(_noise(len(t), 31), 3500) * _env(t, 0.004) * 0.5
    return _norm(_linn(_sat(body + beater, 1.3)))


def linn_snare():
    t = _t(0.45)
    drop = 1 + 0.15 * np.exp(-t / 0.008)
    body = _osc(185 * drop, t) * _env(t, 0.05) + 0.4 * _osc(330 * drop, t) * _env(t, 0.03)
    wires = _bp(_noise(len(t), 32), 3200, 0.6) * _env(t, 0.14)
    sizzle = _hp(_noise(len(t), 33), 6000) * _env(t, 0.05) * 0.3
    return _norm(_linn(_fade_in(0.6 * body + wires + sizzle)))


def linn_clap():
    t = _t(0.55)
    nz = _bp(_noise(len(t), 34), 1400, 1.4)
    env = np.zeros(len(t))
    for d in (0.0, 0.007, 0.014, 0.021, 0.03):
        seg = t[t < 0.008]
        i = int(d * SR)
        env[i:i + len(seg)] += np.exp(-seg / 0.003)
    tail = np.where(t > 0.03, _env(np.maximum(t - 0.03, 0), 0.25), 0)
    return _norm(_linn(nz * (env + 0.7 * tail)))


def linn_sidestick():
    t = _t(0.12)
    p = _pulse(len(t), 0.3)
    x = _reso(p, 820, 0.012) + 0.7 * _reso(p, 1950, 0.007)
    x = x / np.max(np.abs(x)) + 0.3 * _hp(_noise(len(t), 35), 2000) * _env(t, 0.002)
    return _norm(_linn(x))


def _hat_linn(decay, sec, seed):
    t = _t(sec)
    x = 0.6 * _metal(FLINN, t) + _hp(_noise(len(t), seed), 7500)
    return _norm(_linn(_hp(x, 6500) * _env(t, decay)), 0.7)


def linn_closed_hat():
    return _hat_linn(0.045, 0.25, 36)


def linn_open_hat():
    return _hat_linn(0.5, 1.5, 37)


def _tom_linn(f):
    t = _t(0.9)
    sweep = f * (1 + 0.35 * np.exp(-t / 0.06))
    x = _osc(sweep, t) * _env(t, 0.3) + 0.25 * _osc(1.6 * sweep, t) * _env(t, 0.12)
    x += 0.2 * _lp(_noise(len(t), 38), 1500) * _env(t, 0.02)
    return _norm(_linn(x))


def linn_low_tom():
    return _tom_linn(98)


def linn_mid_tom():
    return _tom_linn(132)


def linn_high_tom():
    return _tom_linn(176)


def linn_crash():
    t = _t(2.4)
    x = _hp(_noise(len(t), 39) + 0.5 * _metal(FLINN, t), 3500) * _env(t, 0.9)
    return _norm(_linn(_fade_in(x)), 0.6)


def linn_ride():
    t = _t(2.2)
    bell = sum(np.sin(2 * np.pi * f * t) for f in (610, 940, 1420)) * _env(t, 0.6) * 0.3
    x = _hp(_metal(FLINN, t), 5000) * _env(t, 1.1) + bell
    return _norm(_linn(_fade_in(x)), 0.6)


def linn_cowbell():
    t = _t(0.4)
    x = _bp(_square(587, t) + _square(845, t), 900, 1.4)
    return _norm(_linn(_fade_in(x * (0.5 * _env(t, 0.03) + 0.5 * _env(t, 0.15)))))


def linn_tambourine():
    t = _t(0.4)
    env = np.zeros(len(t))
    for d in (0.0, 0.01, 0.022):
        i = int(d * SR)
        env[i:] += _env(t[:len(t) - i], 0.12)
    return _norm(_linn(_hp(_noise(len(t), 40), 6500) * env), 0.7)


def linn_cabasa():
    t = _t(0.2)
    env = np.minimum(t / 0.006, 1) * _env(t, 0.05)
    return _norm(_linn(_bp(_noise(len(t), 41), 9000, 0.8) * env), 0.6)


def _conga_linn(f, d):
    t = _t(0.5)
    x = _reso(_pulse(len(t), 0.5), f * (1 + 0.06 * np.exp(-t / 0.008)), d)
    x = x / np.max(np.abs(x)) + 0.25 * _bp(_noise(len(t), 42), 2500, 1.5) * _env(t, 0.006)
    return _norm(_linn(x))


def linn_low_conga():
    return _conga_linn(190, 0.11)


def linn_high_conga():
    return _conga_linn(280, 0.09)


# ------------------------------------------------------------------ voices
# voice id -> (display name, maker)
VOICES = {}
for _prefix, _mod in (("808", "k808_"), ("909", "k909_"), ("cr78", "cr78_"), ("linn", "linn_")):
    for _name, _fn in list(globals().items()):
        if _name.startswith(_mod) and callable(_fn):
            _key = _name[len(_mod):]
            VOICES[f"{_prefix}/{_key}"] = (_key.replace("_", " ").title(), _fn)
# The 909 had no cowbell, clave, shaker or congas: its kit borrows the 808's.
for _k in ("cowbell", "clave", "maracas", "low_conga", "high_conga"):
    VOICES[f"909/{_k}"] = VOICES[f"808/{_k}"]

_cache: dict[str, np.ndarray] = {}


def _disk_dir():
    from .model import data_dir     # late import: model imports sounds
    d = data_dir() / f"voices-v{VERSION}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def voice(name: str) -> np.ndarray:
    """The rendered sound for a voice id such as '808/kick'."""
    if name in _cache:
        return _cache[name]
    if name not in VOICES:
        raise KeyError(name)
    path = _disk_dir() / (name.replace("/", "_") + ".npy")
    x = None
    try:
        x = np.load(path)
    except (OSError, ValueError):
        pass
    if x is None or x.dtype != np.float32 or x.ndim != 1:
        x = VOICES[name][1]().copy()
        f = min(len(x) // 4, int(SR * 0.03))      # end on silence, never a click
        x[-f:] *= np.linspace(1, 0, f, dtype=np.float32) ** 2
        try:
            np.save(path, x)
        except OSError:
            pass
    _cache[name] = x
    return x


def display_name(name: str) -> str:
    return VOICES[name][0] if name in VOICES else name
