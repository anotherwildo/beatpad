"""Kits, pattern banks and tools, fills, and the per-step sequencer settings."""
import numpy as np
import pytest

from beatpad import analog, kits, sounds
from beatpad.controller import PAD_FILL, PAD_PLAY, PAD_SHIFT, Controller
from beatpad.engine import FLAM, Engine
from beatpad.model import (N_PATTERNS, Pattern, Project, format_chain, parse_chain,
                           pattern_label)

SR = sounds.SR
STEP = 6000  # samples per 16th at 120 BPM


@pytest.fixture(autouse=True)
def _data_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))


def onsets(e, frames, block=256):
    found = []
    orig = e._trigger

    def spy(i, vel, offset, buf=None, boost=1.0):
        found.append((i, pos + offset, vel, boost))
        orig(i, vel, offset, buf, boost)
    e._trigger = spy
    pos = 0
    while pos < frames:
        e.render(block)
        pos += block
    return found


# ------------------------------------------------------------------ kits
def test_every_machine_kit_loads_and_plays():
    for name in kits.BUILTIN_KITS:
        p = Project(bpm=120, kit=kits.load_kit(name))
        for i in range(16):
            p.patterns[0].steps[i, i] = 100
        e = Engine(p)
        audio = e.bounce(1, tail=0.3)
        assert np.all(np.isfinite(audio)) and 0.1 < np.max(np.abs(audio)) <= 1.0, name
        if name != "BeatPad":
            assert all(inst.voice for inst in p.kit)


def test_analog_voices_are_sane_and_cached():
    for v in analog.VOICES:
        x = analog.voice(v)
        assert x.dtype == np.float32 and np.all(np.isfinite(x)), v
        assert 0.5 < np.max(np.abs(x)) <= 0.91, v
        assert abs(x[-1]) < 1e-3, v                 # ends on silence, no click
    analog._cache.clear()
    assert np.array_equal(analog.voice("808/kick"), analog.voice("808/kick"))


def test_808_kick_and_toms_ring_at_their_pitch():
    for v, hz in (("808/kick", 49), ("808/low_tom", 85), ("808/high_conga", 250)):
        x = analog.voice(v)
        spec = np.abs(np.fft.rfft(x * np.hanning(len(x))))
        peak = np.fft.rfftfreq(len(x), 1 / SR)[np.argmax(spec)]
        assert abs(peak - hz) < hz * 0.08, (v, peak)


def test_save_load_and_delete_your_own_kit():
    kit = kits.load_kit("TR-808 style")
    kit[0].tune, kit[0].name = -3, "Boom"
    kits.save_kit("My 808", kit)
    assert "My 808" in kits.saved_kits()
    back = kits.load_kit("My 808")
    assert back[0].name == "Boom" and back[0].tune == -3 and back[0].voice == "808/kick"
    assert kits.delete_kit("My 808") and "My 808" not in kits.saved_kits()


def test_kit_survives_a_project_save():
    p = Project(kit=kits.load_kit("LinnDrum style"), kit_name="LinnDrum style")
    q = Project.from_json(p.to_json())
    assert q.kit[3].voice == "linn/sidestick" and q.kit_name == "LinnDrum style"


# --------------------------------------------------------- pattern banks
def test_banks_labels_and_chain_parsing():
    assert N_PATTERNS == 64
    assert pattern_label(0) == "A1" and pattern_label(17) == "B2" and pattern_label(63) == "D16"
    assert parse_chain("A1 a1, B2 d16 17 Z9 E1") == [0, 0, 17, 63, 16]
    assert format_chain([0, 17]) == "A1 B2"


def test_old_projects_still_open():
    old = '{"bpm": 90, "format": "beatpad-1", "chain": [0, 1], "patterns": [' \
          '{"length": 16, "steps": {"0": {"0": 100}}}]}'
    p = Project.from_json(old)
    assert len(p.patterns) == 64 and p.patterns[0].steps[0, 0] == 100 and p.chain == [0, 1]


def test_pattern_tools_copy_double_shift_clear():
    a = Pattern()
    a.steps[0, [0, 4]] = 100
    a.accent[0] = True
    a.set_lock(0, 4, ratchet=3)
    b = a.copy()
    assert (b.steps == a.steps).all() and b.locks == a.locks
    b.locks[(0, 4)]["ratchet"] = 2
    assert a.locks[(0, 4)]["ratchet"] == 3            # a real copy
    assert a.double() and a.length == 32
    assert a.steps[0, 16] == 100 and a.steps[0, 20] == 100 and a.accent[16]
    assert a.locks[(0, 20)] == {"ratchet": 3}
    a.shift(1)
    assert a.steps[0, 1] == 100 and a.steps[0, 0] == 0 and (0, 5) in a.locks and a.accent[1]
    a.shift(-2)
    assert a.steps[0, 31] == 100                     # wraps round
    a.set_step(0, 31, 0)
    a.clear()
    assert a.is_empty() and not a.locks
    assert not Pattern(64).double()


def test_project_roundtrip_keeps_everything_new():
    p = Project()
    pat = p.patterns[20]
    pat.steps[2, 3] = 90
    pat.accent[3] = True
    pat.track_len[2] = 5
    pat.set_lock(2, 3, prob=50, flam=True, tune=-2.0, decay=0.4)
    pat.fill = 21
    p.accent_amount = 0.7
    q = Project.from_json(p.to_json())
    r = q.patterns[20]
    assert r.steps[2, 3] == 90 and r.accent[3] and r.track_len[2] == 5 and r.fill == 21
    assert r.lock(2, 3) == {"prob": 50, "ratchet": 1, "flam": True, "tune": -2.0, "decay": 0.4}
    assert q.accent_amount == 0.7


# --------------------------------------------------------------- engine
def test_accent_row_boosts_every_sound_on_that_step():
    p = Project(bpm=120, accent_amount=0.5)
    p.patterns[0].steps[0, [0, 4]] = 100
    p.patterns[0].accent[4] = True
    e = Engine(p)
    e.play()
    hits = onsets(e, STEP * 5)
    assert [h[3] for h in hits] == [1.0, 1.5]


def test_ratchet_and_flam():
    p = Project(bpm=120)
    p.patterns[0].steps[1, 0] = 100
    p.patterns[0].set_lock(1, 0, ratchet=3)
    p.patterns[0].steps[2, 2] = 100
    p.patterns[0].set_lock(2, 2, flam=True)
    e = Engine(p)
    e.play()
    hits = onsets(e, STEP * 3)
    snare = [h[1] for h in hits if h[0] == 1]
    assert snare == [0, 2000, 4000]
    clap = [(h[1], h[2]) for h in hits if h[0] == 2]
    assert clap == [(2 * STEP, 55), (2 * STEP + FLAM, 100)]


def test_probability_plays_some_of_the_time():
    p = Project(bpm=120)
    p.patterns[0].steps[0, :16] = 100
    p.patterns[0].set_lock(0, 0, prob=1)   # rarely
    for s in range(1, 16):
        p.patterns[0].set_lock(0, s, prob=50)
    e = Engine(p, seed=4)
    e.play()
    hits = onsets(e, STEP * 16 * 20)       # 20 bars
    plays = len(hits)
    assert 120 < plays < 180               # about half of 15 × 20 = 300


def test_step_tune_and_decay_use_their_own_sound():
    p = Project(bpm=120)
    p.patterns[0].steps[0, 0] = 100
    p.patterns[0].set_lock(0, 0, tune=12.0, decay=0.5)
    e = Engine(p)
    b = e.buf_for(0, p.patterns[0].locks[(0, 0)])
    assert len(b) < len(e.bufs[0]) * 0.3      # an octave up and half the length
    e.prepare()
    assert (0, 12.0, 0.5, 0) in e.lock_bufs


def test_track_length_makes_a_polyrhythm():
    p = Project(bpm=120)
    pat = p.patterns[0]
    pat.steps[0, 0] = 100            # kick on 1 of a 16-step bar
    pat.steps[4, 0] = 100            # hat on step 1 of a 3-step loop
    pat.track_len[4] = 3
    e = Engine(p)
    e.play()
    hits = onsets(e, STEP * 32)
    hats = [h[1] // STEP for h in hits if h[0] == 4]
    kicks = [h[1] // STEP for h in hits if h[0] == 0]
    assert hats == list(range(0, 32, 3)) and kicks == [0, 16]
    assert e.track_step(4) == 31 % 3


def test_fill_plays_from_the_next_bar_while_held():
    p = Project(bpm=120)
    p.patterns[0].steps[0, 0] = 100
    p.patterns[1].steps[1, 0] = 100
    p.patterns[0].fill = 1
    e = Engine(p)
    e.play()
    e.fill_press()
    bar = STEP * 16
    hits = onsets(e, bar * 2 + 10)
    assert [h[0] for h in hits] == [0, 1, 1]        # still held: fill again
    e.fill_release()
    hits = onsets(e, bar)
    assert [h[0] for h in hits] == [0] and p.current == 0


def test_tapped_fill_plays_one_bar_then_returns():
    p = Project(bpm=120)
    p.patterns[0].steps[0, 0] = 100
    p.patterns[1].steps[1, 0] = 100
    p.patterns[0].fill = 1
    e = Engine(p)
    c = Controller(e)
    c.bank_c(PAD_PLAY)
    c.bank_c(PAD_FILL)
    c.note_off(p.bank_c + PAD_FILL)
    hits = onsets(e, STEP * 16 * 3 + 10)
    assert [h[0] for h in hits] == [0, 1, 0, 0]


# --------------------------------------------------------------- MPD218
def test_shift_pad_picks_banks_and_quick_tap_taps_tempo():
    p = Project()
    e = Engine(p)
    c = Controller(e)
    c.note(p.bank_c + PAD_SHIFT, 100)
    c.note(p.bank_c + 2, 100)            # shift + 3 → bank C
    c.note_off(p.bank_c + PAD_SHIFT)
    assert c.bank == 2
    c.note(p.bank_c + 4, 100)            # pad 5 → C5
    assert p.current == 2 * 16 + 4
    c.note(p.bank_c + PAD_SHIFT, 100)
    c.note(p.bank_c + 9, 100)            # shift + 10 → pattern 14 of the bank
    c.note_off(p.bank_c + PAD_SHIFT)
    assert p.current == 2 * 16 + 13
    bpm = p.bpm
    for t in (0.0, 0.5, 1.0):            # three quick taps, 0.5 s apart = 120 BPM
        c.note(p.bank_c + PAD_SHIFT, 100)
        c._shift_at = 1000 + t
        c.note_off(p.bank_c + PAD_SHIFT)
    assert p.bpm == 120 != bpm


def test_shift_copy_paste_and_double_from_the_pads():
    p = Project()
    e = Engine(p)
    c = Controller(e)
    p.patterns[0].steps[0, 0] = 100
    for pad in (4,):                      # shift + 5 = copy
        c.note(p.bank_c + PAD_SHIFT, 100)
        c.note(p.bank_c + pad, 100)
        c.note_off(p.bank_c + PAD_SHIFT)
    c.note(p.bank_c + 3, 100)            # go to A4
    c.note(p.bank_c + PAD_SHIFT, 100)
    c.note(p.bank_c + 5, 100)            # shift + 6 = paste
    c.note(p.bank_c + 7, 100)            # shift + 8 = double
    c.note_off(p.bank_c + PAD_SHIFT)
    assert p.current == 3 and p.patterns[3].steps[0, 0] == 100 and p.patterns[3].length == 32
    assert p.patterns[3].steps[0, 16] == 100


def test_bank_b_respects_track_length():
    p = Project()
    e = Engine(p)
    c = Controller(e)
    p.patterns[0].track_len[0] = 4
    c.note(p.bank_b + 5, 100)            # step 6 is past a 4-step track
    assert not p.patterns[0].steps[0].any()
    c.note(p.bank_b + 2, 100)
    assert p.patterns[0].steps[0, 2] == 100
