import numpy as np

from beatpad import sounds
from beatpad.controller import PAD_PLAY, PAD_REC, Controller
from beatpad.engine import Engine
from beatpad.model import Project

SR = sounds.SR


def onsets(e: Engine, frames: int, block: int = 256):
    """Run the engine and return the sample position of every trigger."""
    found = []
    orig = e._trigger

    def spy(i, vel, offset, *rest):
        found.append((i, pos + offset, vel))
        orig(i, vel, offset, *rest)
    e._trigger = spy
    pos = 0
    while pos < frames:
        e.render(block)
        pos += block
    return found


def test_steps_land_on_exact_samples():
    p = Project(bpm=120)
    p.patterns[0].steps[0, [0, 4, 8, 12]] = 100
    e = Engine(p)
    e.play()
    hits = onsets(e, SR * 4 + 10)  # one bar of 16ths at 120 BPM = 2 s
    step = SR * 60 / 120 / 4      # 6000 samples
    assert [h[1] for h in hits] == [int(k * 4 * step) for k in range(8)] + [SR * 4]


def test_swing_delays_offbeat_sixteenths():
    p = Project(bpm=120, swing=0.25)
    p.patterns[0].steps[1, [0, 1, 2]] = 100
    e = Engine(p)
    e.play()
    hits = onsets(e, 20000)
    assert [h[1] for h in hits][:3] == [0, 7500, 12000]


def test_pattern_switch_waits_for_bar_end_and_song_chain():
    p = Project(bpm=120)
    p.patterns[0].steps[0, 0] = 100
    p.patterns[1].steps[1, 0] = 100
    e = Engine(p)
    e.play()
    e.queue_pattern(1)
    hits = onsets(e, SR * 4 + 10)  # bar = 2 s
    assert [h[0] for h in hits] == [0, 1, 1]
    p.song_mode, p.chain = True, [0, 0, 1]
    e.play()
    hits = onsets(e, SR * 6 + 10)
    assert [h[0] for h in hits] == [0, 0, 1, 0]


def test_mute_solo_and_choke():
    p = Project(bpm=120)
    p.patterns[0].steps[5, 0] = 100   # open hat
    p.patterns[0].steps[4, 2] = 100   # closed hat chokes it
    p.patterns[0].steps[0, 0] = 100
    p.kit[0].mute = True
    e = Engine(p)
    e.play()
    hits = onsets(e, 14000)
    assert [h[0] for h in hits] == [5, 4]
    # by now the open hat must have been cut off
    assert all(v.inst != 5 for v in e.voices)
    p.kit[4].solo = True
    e.play()
    assert [h[0] for h in onsets(e, 14000)] == [4]


def test_live_record_quantises_to_nearest_step():
    p = Project(bpm=120)
    p.count_in = False
    e = Engine(p)
    c = Controller(e)
    c.bank_c(PAD_REC)                 # starts playing + recording
    assert e.playing and e.recording
    e.render(256)                     # step 0 fired; 5744 samples to step 1
    for _ in range(19):
        e.render(256)                 # now 5120 in: closer to step 1
    c.note(p.bank_a + 2, 90)          # clap
    e.render(256)
    assert p.patterns[0].steps[2, 1] == 90
    c.bank_c(PAD_PLAY)
    assert not e.playing


def test_bank_b_edits_steps_and_knobs():
    p = Project()
    e = Engine(p)
    c = Controller(e)
    c.note(p.bank_a + 3, 100)         # select rim
    c.note(p.bank_b + 5, 100)         # step 6 on
    assert p.patterns[0].steps[3, 5] == 100
    c.note(p.bank_b + 5, 100)
    assert p.patterns[0].steps[3, 5] == 0
    c.cc(p.knob_ccs[0], 127)
    assert p.bpm == 200
    c.cc(p.knob_ccs[3], 0)
    assert p.kit[3].tune == -12 and len(e.bufs[3]) > len(e.raw[3])
    c.note(p.bank_c + 4, 100)
    assert p.current == 4


def test_bounce_and_wav_roundtrip(tmp_path):
    p = Project(bpm=120)
    p.patterns[0].steps[0, 0] = 127
    e = Engine(p)
    audio = e.bounce(2, tail=0.5)
    assert audio.shape == (int(SR * 4.5), 2)
    assert np.max(np.abs(audio)) > 0.3 and np.max(np.abs(audio)) <= 1.0
    f = tmp_path / "b.wav"
    sounds.write_wav(f, audio)
    back = sounds.load_wav(f)
    assert len(back) == len(audio)
    assert np.allclose(back, audio.mean(axis=1), atol=1e-5)


def test_project_roundtrip():
    from beatpad.model import starter_project
    p = starter_project()
    p.kit[3].tune = 5
    p.chain = [0, 1]
    q = Project.from_json(p.to_json())
    assert (q.patterns[0].steps == p.patterns[0].steps).all()
    assert q.kit[3].tune == 5 and q.chain == [0, 1] and q.kit[4].choke == 1


def test_all_builtin_sounds_are_sane():
    for i in range(16):
        x = sounds.builtin(i)
        assert 0.05 * SR / 10 < len(x) < 3 * SR
        assert 0.5 < np.max(np.abs(x)) <= 0.91
        assert np.all(np.isfinite(x))


def test_follows_midi_clock():
    """Following a MIDI clock: starts on Start, one 16th step per 6 ticks,
    stops on Stop, and picks up the clock's tempo."""
    p = Project(bpm=90)
    p.patterns[0].steps[0, :16] = 100
    e = Engine(p)
    e.follow = True
    fired = []
    orig = e._trigger
    e._trigger = lambda i, vel, off, *r: (fired.append(i), orig(i, vel, off, *r))
    e.clock("start")
    t = 0.0
    per_tick = 60.0 / 120 / 24           # 120 BPM
    for _ in range(96):                   # one bar of ticks, rendered as we go
        e.clock("tick", now=t)
        t += per_tick
        e.render(int(SR * per_tick))
    assert e.ext_bpm == 120.0
    assert 15 <= len(fired) <= 17
    e.clock("stop")
    assert not e.playing
    e.follow = False
    e.clock("start")                      # ignored when not following
    assert not e.playing
