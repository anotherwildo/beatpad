"""SR-16 features (A/B variations, dynamic articulation, intro/outro, count-in)
and MPC features (note repeat, 16 Levels), plus Perform mode."""
import numpy as np

from beatpad import engine as eng
from beatpad.controller import Controller
from beatpad.engine import Engine, artic_layer, soften
from beatpad.model import Project, starter_project

SR = eng.SR
STEP = int(SR * 60 / 120 / 4)   # samples per 16th at 120 BPM


def run_steps(e, steps, block=480):
    """Render `steps` 16ths at 120 BPM, collecting MIDI out per step."""
    out = []
    total = steps * STEP
    done = 0
    while done < total:
        e.render(block)
        while not e.midi_out.empty():
            out.append((done // STEP, e.midi_out.get_nowait()))
        done += block
    return out


def project():
    p = starter_project()
    p.bpm = 120
    return p


def test_variation_switch_plays_fill_then_b():
    p = project()
    b = p.make_variation(0)
    assert b >= 2 and p.patterns[b].pair == 0 and p.patterns[0].pair == b
    assert (p.patterns[b].steps == p.patterns[0].steps).all()
    p.patterns[b].steps[12, :] = 0
    p.patterns[b].steps[12, 3] = 90       # B gets a clave on step 4
    e = Engine(p)
    e.play()
    assert e.variation() == "A"
    run_steps(e, 4)
    assert e.switch_variation()
    run_steps(e, 13)                      # into bar 2: the fill
    assert e.in_fill and p.current == 1
    run_steps(e, 16)                      # bar 3: B
    assert not e.in_fill and p.current == b and e.variation() == "B"
    assert e.switch_variation()           # back to A through B's fill (A2)
    run_steps(e, 32)
    assert p.current == 0


def test_variation_without_fill_switches_at_bar_end():
    p = project()
    p.patterns[0].fill = -1
    b = p.make_variation(0)
    e = Engine(p)
    e.play()
    run_steps(e, 2)
    e.switch_variation()
    assert p.current == 0
    run_steps(e, 15)
    assert p.current == b


def test_switch_when_stopped_is_immediate():
    p = project()
    b = p.make_variation(0)
    e = Engine(p)
    assert e.switch_variation() and p.current == b
    p.patterns[b].pair = -1
    p.patterns[0].pair = -1
    assert not e.switch_variation()


def test_intro_then_beat_then_outro_then_stop():
    p = project()
    p.intro, p.outro = 10, 11
    p.patterns[10].steps[9, 0] = 120      # crash on the intro
    p.patterns[11].steps[9, 0] = 127      # and on the outro
    e = Engine(p)
    e.play()
    assert e.in_intro and p.current == 10
    hits = run_steps(e, 17)
    assert p.current == 0 and not e.in_intro
    assert any(st == 0 and i == 9 for st, (i, v) in hits)
    assert e.request_stop()               # outro requested, still playing
    run_steps(e, 16)
    assert e.in_outro and p.current == 11
    run_steps(e, 17)
    assert not e.playing and p.current == 0   # back to the main pattern


def test_second_stop_press_stops_now():
    p = project()
    p.outro = 11
    e = Engine(p)
    e.play()
    run_steps(e, 2)
    assert e.request_stop()
    assert not e.request_stop() and not e.playing


def test_count_in_clicks_then_records():
    p = project()
    p.patterns[0].steps[:] = 0
    e = Engine(p)
    e.recording = True
    e.play(count_in=True)
    assert e.counting == 16
    out = np.concatenate([e.render(STEP) for _ in range(16)])
    assert e.counting == 0
    clicks = [v for v in e.voices if v.inst == eng.CLICK]
    assert np.abs(out[:STEP // 2]).max() > 0.01          # the first click is heard
    e.hit(0, 100)
    e.render(64)
    assert p.patterns[0].steps[0, 0] == 100              # recorded at step 1, not in the count-in
    assert clicks is not None


def test_dynamic_articulation_darkens_soft_hits():
    assert [artic_layer(v) for v in (127, 112, 100, 60, 20)] == [0, 0, 1, 2, 3]
    x = np.random.default_rng(1).uniform(-1, 1, 4000).astype(np.float32)
    y = soften(x, 6)
    assert len(y) == len(x) and np.isclose(y[10], x[5:11].mean(), atol=1e-6)
    p = project()
    p.kit[4].dynamic = True
    e = Engine(p)
    soft = e.buf_for(4, None, artic_layer(40))
    hard = e.buf_for(4, None, artic_layer(127))
    assert hard is e.bufs[4]
    hf = lambda b: np.abs(np.diff(b)).mean()
    assert hf(soft) < 0.5 * hf(hard)


def test_note_repeat_follows_the_rate():
    p = project()
    p.patterns[0].steps[:] = 0
    e = Engine(p)
    e.repeat_on = True
    e.play()
    e.hit(3, 100, key=3)
    run = run_steps(e, 4)                 # one beat
    assert len([1 for _, (i, _) in run if i == 3]) == 4      # 1 + 3 repeats at 1/16
    e.release(3)
    run = run_steps(e, 4)
    assert not run
    p.repeat_rate = "1/32"
    e.hit(3, 100, key=3)
    run = run_steps(e, 4)
    assert len(run) == 8


def test_note_repeat_records():
    p = project()
    p.patterns[0].steps[:] = 0
    e = Engine(p)
    e.repeat_on = True
    e.recording = True
    e.play()
    e.hit(1, 90, key=1)
    run_steps(e, 8)
    e.release(1)
    assert (p.patterns[0].steps[1, :8] == 90).all()


def test_sixteen_levels_velocity_and_tune():
    p = project()
    e = Engine(p)
    c = Controller(e)
    c.selected = 4
    p.levels = "velocity"
    c.pad(0, 127)
    c.pad(15, 10)
    e.render(64)
    got = [e.midi_out.get_nowait() for _ in range(2)]
    assert got == [(4, 7), (4, 127)]
    assert c.selected == 4
    p.levels = "tune"
    e.recording = True
    e.play()
    c.pad(2, 100)                          # tune -6
    e.render(64)
    assert p.patterns[0].lock(4, 0)["tune"] == -6.0


def test_perform_mode_pads_pick_patterns():
    p = project()
    e = Engine(p)
    c = Controller(e)
    p.mode = "perform"
    c.bank = 1
    c.pad(2, 100)
    assert p.current == 18                 # B3, straight away while stopped
    e.play()
    c.pad(0, 100)
    assert e.queued_pattern == 16


def test_shift_combos():
    p = project()
    p.make_variation(0)
    e = Engine(p)
    c = Controller(e)
    c.bank_c(15)                          # hold shift
    c.bank_c(13)
    assert e.repeat_on
    c.bank_c(14)
    assert p.levels == "velocity"
    c.bank_c(12)
    assert p.current != 0                  # switched to B while stopped


def test_new_settings_survive_saving():
    p = Project()
    p.mode, p.count_in, p.click, p.intro, p.outro = "perform", False, False, 3, 4
    p.levels, p.repeat_rate = "tune", "1/8T"
    p.kit[2].dynamic = True
    b = p.make_variation(5)
    q = Project.from_json(p.to_json())
    assert (q.mode, q.count_in, q.click, q.intro, q.outro, q.levels, q.repeat_rate) == \
        ("perform", False, False, 3, 4, "tune", "1/8T")
    assert q.kit[2].dynamic and q.patterns[5].pair == b and q.patterns[b].pair == 5


def _loop():
    """A one-bar 'break' at 120 BPM: hits on eighths with silence between."""
    from beatpad import analog
    x = np.zeros(SR * 2, np.float32)
    hits = [0, 12000, 24000, 36000, 48000, 60000, 72000, 84000]
    for k, h in enumerate(hits):
        v = analog.VOICES["sr16/kick" if k % 2 == 0 else "sr16/snare"][1]()[:9000]
        x[h:h + len(v)] += v * 0.8
    return x, hits


def test_chop_finds_the_hits(tmp_path):
    from beatpad import chop
    x, hits = _loop()
    starts = chop.transient_starts(x, 16)
    assert len(starts) == len(hits)
    for s, h in zip(starts, hits):
        assert abs(s - h) < 600
    sl = chop.chop(x, 4, "transient")
    assert len(sl) == 4


def test_chop_equal_and_files(tmp_path):
    from beatpad import chop
    from beatpad.sounds import load_wav
    x, _ = _loop()
    paths = chop.chop_to_files(x, "my loop!.wav", tmp_path, 8, "equal")
    assert len(paths) == 8 and paths[0].name == "my loop 01.wav"
    lens = [len(load_wav(p)) for p in paths]
    assert abs(sum(lens) - len(x)) < 2 and max(lens) - min(lens) < 2 * chop.SNAP + 2
    p = project()
    assert chop.assign(p.kit, paths, first=10) == [10, 11, 12, 13, 14, 15]
    assert p.kit[10].sample == str(paths[0]) and p.kit[10].name == "my loop 01"
    e = Engine(p)
    assert len(e.raw[10]) == lens[0]


def test_sr16_kit_is_dynamic(tmp_path, monkeypatch):
    from beatpad import kits
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    kit = kits.builtin_kit("SR-16 style")
    assert all(k.dynamic for k in kit) and kit[2].voice == "sr16/ambient_snare"
    kits.save_kit("mine", kit)
    assert all(k.dynamic for k in kits.load_kit("mine"))
    p = project()
    p.kit = kit
    e = Engine(p)
    assert len(e.raw[2]) > len(e.raw[1])          # the gated room is longer
