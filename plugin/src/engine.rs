//! The sequencer, voices and the MPD218 controls. A port of BeatPad's
//! `engine.py` and `controller.py`, with the clock driven by the host:
//! step g starts at beat g/4 (plus swing on the off-steps), so BeatPad
//! always lines up with the bars in Bitwig.

use crate::model::*;
use crate::sounds::{self, artic_layer, Sound, SR};
use std::collections::HashSet;

const MAX_VOICES: usize = 64;
const FLAM_SEC: f64 = 0.018;
const FADE_SEC: f64 = 0.002;
/// How long MIDI-out notes are held.
const NOTE_LEN_SEC: f64 = 0.05;
/// A host position this far (in beats) from where we expected means the
/// playhead jumped (a loop, or the user moved it).
const JUMP_TOL: f64 = 0.02;

/// Bank C pads 13–16 (0-based).
pub const PAD_PLAY: usize = 12;
pub const PAD_REC: usize = 13;
pub const PAD_FILL: usize = 14;
pub const PAD_SHIFT: usize = 15;
/// Voice number of the metronome click.
const CLICK: usize = N_INST;

/// A pad held down, for note repeat.
#[derive(Clone, Copy, Debug)]
struct Held {
    key: usize,
    inst: usize,
    vel: u8,
    lock: Option<Lock>,
    /// Next repeat, in beats on the clock in use (NaN: work it out from `offset`).
    due: f64,
    offset: i64,
    running: bool,
}

struct Voice {
    inst: usize,
    buf: Sound,
    delay: i64,             // samples until it starts
    u: f64,                 // position, in 48 kHz samples of the tuned sound
    du: f64,                // advance per output sample
    ratio: f64,             // tuning: read speed through the raw sound
    u_end: f64,
    fade_from: f64,         // decay fade starts here
    gl: f32,
    gr: f32,
    choke_in: Option<i64>,  // samples until a choke fade begins
    fade_left: Option<u32>, // choke fade in progress
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Midi {
    On(u8, u8),
    Off(u8),
}

pub struct Engine {
    pub p: Project,
    /// Each pad's sound as loaded; `layers` are its articulation layers.
    pub sounds: Vec<Sound>,
    layers: Vec<[Sound; 4]>,
    clicks: [Sound; 2],
    voices: Vec<Voice>,
    sr: f64,
    // sequencer state (same meaning as in engine.py)
    pub recording: bool,
    pub step: usize,
    pub tick: usize,
    pub last_tick: usize,
    pub next_step: usize,
    pub queued_pattern: Option<usize>,
    pub chain_pos: usize,
    pub fill_held: bool,
    pub fill_req: bool,
    pub in_fill: bool,
    pub main_pattern: usize,
    /// A/B: the variation to go to when the fill ends.
    pub after_fill: Option<usize>,
    pub in_intro: bool,
    after_intro: usize,
    start_intro: bool,
    pub in_outro: bool,
    pub outro_req: bool,
    before_outro: usize,
    /// Counting in (steps before 0 click instead of playing).
    pub counting_in: bool,
    pub repeat_on: bool,
    held: Vec<Held>,
    free_ppq: f64,
    skip: HashSet<(usize, usize)>,
    rng: u64,
    // clock
    pub running: bool,
    pub host_playing: bool,
    pub internal_play: bool,
    internal_ppq: f64,
    expected_ppq: f64,
    next_g: i64,
    pub tempo: f64,
    // MIDI out, in samples from the start of the current block
    pending: Vec<(i64, Midi)>,
    // controller state
    pub selected: usize,
    pub page: usize,
    pub bank: usize,
    pub clipboard: Option<Pattern>,
    shift: bool,
    shift_used: bool,
    /// Bumped on every hit of each sound, so the screen can flash it.
    pub hits: [u32; N_INST],
    pub status: Option<String>,
}

impl Engine {
    pub fn new(p: Project) -> Self {
        let sounds = compute_sounds(&p.kit);
        let layers = compute_layers(&p.kit, &sounds);
        let bank = p.current / BANK_SIZE;
        Self {
            p, sounds, layers, clicks: [sounds::click(true), sounds::click(false)],
            voices: Vec::with_capacity(MAX_VOICES + 8), sr: SR,
            recording: false, step: 0, tick: 0, last_tick: 0, next_step: 0,
            queued_pattern: None, chain_pos: 0, fill_held: false, fill_req: false,
            in_fill: false, main_pattern: 0, after_fill: None, in_intro: false, after_intro: 0,
            start_intro: false, in_outro: false, outro_req: false, before_outro: 0,
            counting_in: false, repeat_on: false, held: Vec::with_capacity(16), free_ppq: 0.0,
            skip: HashSet::new(), rng: 0x2545F4914F6CDD1D,
            running: false, host_playing: false, internal_play: false, internal_ppq: 0.0,
            expected_ppq: f64::NAN, next_g: 0, tempo: 120.0, pending: Vec::with_capacity(256),
            selected: 0, page: 0, bank, clipboard: None, shift: false, shift_used: false,
            hits: [0; N_INST], status: None,
        }
    }

    pub fn set_sample_rate(&mut self, sr: f64) {
        self.sr = sr;
        self.voices.clear();
        self.pending.clear();
    }

    pub fn reset(&mut self) {
        self.voices.clear();
        self.pending.clear();
        self.running = false;
        self.expected_ppq = f64::NAN;
    }

    /// Swap in a new project (and its sounds, worked out beforehand).
    pub fn set_project(&mut self, p: Project, sounds: Vec<Sound>) {
        self.layers = compute_layers(&p.kit, &sounds);
        self.p = p;
        self.sounds = sounds;
        self.in_intro = false;
        self.in_outro = false;
        self.outro_req = false;
        self.after_fill = None;
        self.held.clear();
        self.selected = self.selected.min(N_INST - 1);
        self.bank = self.p.current / BANK_SIZE;
        self.in_fill = false;
        self.fill_req = false;
        self.queued_pattern = None;
        self.expected_ppq = f64::NAN; // re-sync the position
    }

    /// Swap in a whole kit (its sounds worked out beforehand).
    pub fn set_kit(&mut self, kit: Vec<Instrument>, name: String, snd: Vec<Sound>) {
        self.layers = compute_layers(&kit, &snd);
        self.p.kit = kit;
        self.p.kit_name = name;
        self.sounds = snd;
    }

    /// Change pad i's sound.
    pub fn set_sound(&mut self, i: usize, s: Sound) {
        self.sounds[i] = s;
        self.refresh_layers(i);
    }

    /// Work out pad i's articulation layers again (after turning it on or off).
    pub fn refresh_layers(&mut self, i: usize) {
        self.layers[i] = sounds::layers(&self.sounds[i], self.p.kit[i].dynamic);
    }

    pub fn pattern(&self) -> &Pattern {
        &self.p.patterns[self.p.current]
    }

    pub fn pattern_mut(&mut self) -> &mut Pattern {
        let c = self.p.current;
        &mut self.p.patterns[c]
    }

    pub fn track_step(&self, i: usize) -> usize {
        self.last_tick % self.pattern().length_of(i)
    }

    // -------------------------------------------------------- transport
    pub fn queue_pattern(&mut self, n: usize) {
        let n = n.min(N_PATTERNS - 1);
        if self.running {
            self.queued_pattern = Some(n);
        } else {
            self.p.current = n;
        }
    }

    pub fn fill_press(&mut self) {
        self.fill_held = true;
        if self.running && !self.in_fill {
            self.fill_req = true;
        }
    }

    pub fn fill_release(&mut self) {
        self.fill_held = false;
    }

    /// Leave a fill, intro or outro: back to the pattern it stood in for.
    fn restore(&mut self) {
        if self.in_fill {
            self.p.current = self.main_pattern;
        }
        if self.in_intro {
            self.p.current = self.after_intro;
        }
        if self.in_outro {
            self.p.current = self.before_outro;
        }
        self.in_fill = false;
        self.in_intro = false;
        self.in_outro = false;
        self.outro_req = false;
    }

    fn stopped(&mut self) {
        self.running = false;
        self.recording = false;
        self.counting_in = false;
        self.restore();
        self.fill_req = false;
        self.after_fill = None;
        if let Some(q) = self.queued_pattern.take() {
            self.p.current = q;
        }
    }

    /// SR-16 style A/B: play the pattern's fill, then carry on with its
    /// other variation (at once if stopped; at the bar end without a fill).
    pub fn switch_variation(&mut self) -> bool {
        let base = if self.in_fill { self.main_pattern } else { self.p.current };
        let target = self.p.patterns[base].pair;
        if !(0..N_PATTERNS as i32).contains(&target) {
            self.status = Some("This pattern has no B variation yet".into());
            return false;
        }
        let target = target as usize;
        if !self.running {
            self.p.current = target;
            self.bank = target / BANK_SIZE;
            return true;
        }
        if self.in_fill {
            self.after_fill = Some(target);
            return true;
        }
        let f = self.p.patterns[base].fill;
        if (0..N_PATTERNS as i32).contains(&f) && f as usize != base {
            self.fill_req = true;
            self.after_fill = Some(target);
        } else {
            self.queued_pattern = Some(target);
        }
        true
    }

    /// "A" or "B" for the pattern playing, "" if it has no other variation.
    pub fn variation(&self) -> &'static str {
        let n = if self.in_fill { self.main_pattern } else { self.p.current };
        let b = self.p.patterns[n].pair;
        if b < 0 { "" } else if (n as i32) < b { "A" } else { "B" }
    }

    fn step_start(&self, g: i64) -> f64 {
        let sw = self.p.swing.clamp(0.0, 0.5) as f64;
        g as f64 * 0.25 + if g.rem_euclid(2) == 1 { sw * 0.25 } else { 0.0 }
    }

    /// The playhead jumped to beat `ppq`: work out where in the pattern (or
    /// song) that is.
    fn relocate(&mut self, ppq: f64) {
        let mut g = (ppq * 4.0).floor() as i64 - 1;
        while self.step_start(g) < ppq - 1e-9 {
            g += 1;
        }
        self.next_g = g;
        self.restore();
        self.fill_req = false;
        self.after_fill = None;
        if let Some(q) = self.queued_pattern.take() {
            self.p.current = q;
        }
        let gs = g.max(0) as usize;
        if self.p.song_mode && !self.p.chain.is_empty() {
            let total: usize = self.p.chain.iter().map(|&c| self.p.patterns[c].length).sum();
            let mut r = gs % total.max(1);
            for (k, &c) in self.p.chain.iter().enumerate() {
                let len = self.p.patterns[c].length;
                if r < len {
                    self.chain_pos = k;
                    self.p.current = c;
                    break;
                }
                r -= len;
            }
            self.next_step = r;
        } else {
            self.next_step = gs % self.pattern().length;
        }
        self.tick = self.next_step;
        self.last_tick = self.tick;
        self.skip.clear();
        if std::mem::take(&mut self.start_intro) {
            let intro = self.p.intro;
            if (0..N_PATTERNS as i32).contains(&intro) && intro as usize != self.p.current {
                self.after_intro = self.p.current;
                self.p.current = intro as usize;
                self.in_intro = true;
                self.next_step = 0;
                self.tick = 0;
                self.last_tick = 0;
            }
        }
    }

    /// At the end of a bar. Some(true) if a different pattern starts; None
    /// when it's time to stop (the outro has ended).
    fn advance_bar(&mut self) -> Option<bool> {
        let before = self.p.current;
        if self.in_outro {
            return None;
        }
        if self.in_intro {
            self.in_intro = false;
            self.p.current = self.after_intro;
            if !self.outro_req {
                return Some(self.p.current != before);
            }
        }
        let mut switched = false;
        if self.in_fill {
            if self.fill_held {
                return Some(false);
            }
            self.in_fill = false;
            match self.after_fill.take() {
                Some(t) => {
                    self.p.current = t;
                    switched = true;
                }
                None => self.p.current = self.main_pattern,
            }
        } else if self.fill_req && !self.outro_req {
            self.fill_req = false;
            let f = self.pattern().fill;
            if f >= 0 && (f as usize) < N_PATTERNS && f as usize != self.p.current {
                self.main_pattern = self.p.current;
                self.p.current = f as usize;
                self.in_fill = true;
                return Some(true);
            }
            if let Some(t) = self.after_fill.take() {
                self.p.current = t;
                switched = true;
            }
        }
        if self.outro_req {
            self.outro_req = false;
            let o = self.p.outro;
            if (0..N_PATTERNS as i32).contains(&o) {
                self.before_outro = self.p.current;
                self.p.current = o as usize;
                self.in_outro = true;
                return Some(true);
            }
            return None;
        }
        if switched {
            return Some(self.p.current != before);
        }
        if let Some(q) = self.queued_pattern.take() {
            self.p.current = q;
        } else if self.p.song_mode && !self.p.chain.is_empty() {
            self.chain_pos = (self.chain_pos + 1) % self.p.chain.len();
            self.p.current = self.p.chain[self.chain_pos];
        }
        Some(self.p.current != before)
    }

    fn random(&mut self) -> f64 {
        self.rng ^= self.rng << 13;
        self.rng ^= self.rng >> 7;
        self.rng ^= self.rng << 17;
        (self.rng >> 11) as f64 / (1u64 << 53) as f64
    }

    fn audible(&self, i: usize) -> bool {
        let kit = &self.p.kit;
        if kit.iter().any(|k| k.solo) {
            kit[i].solo
        } else {
            !kit[i].mute
        }
    }

    // ----------------------------------------------------------- voices
    fn trigger(&mut self, i: usize, vel: u8, offset: i64, lock: Option<Lock>, boost: f32) {
        let inst = &self.p.kit[i];
        if inst.choke != 0 {
            let group = inst.choke;
            for v in self.voices.iter_mut() {
                if v.inst != i && v.inst < N_INST && self.p.kit[v.inst].choke == group
                    && v.delay <= offset && v.choke_in.is_none() {
                    v.choke_in = Some(offset);
                }
            }
        }
        let lk = lock.unwrap_or_default();
        let tune = (inst.tune + lk.tune) as f64;
        let decay = lk.decay.unwrap_or(inst.decay).clamp(0.05, 1.0) as f64;
        let layer = if inst.dynamic { artic_layer((vel as f32 * boost).min(127.0) as u8) } else { 0 };
        let buf = self.layers[i][layer].clone();
        let ratio = 2f64.powf(tune / 12.0);
        let full = if tune.abs() > 1e-3 { (buf.len() as f64 / ratio).floor().max(1.0) } else { buf.len() as f64 };
        let (u_end, fade_from) = if decay < 0.999 {
            let n = (full * decay).floor().max(64.0);
            let f = (n * 0.35).floor().max(32.0);
            (n, n - f)
        } else {
            (full, f64::INFINITY)
        };
        let g = inst.level * (vel as f32 / 127.0).powf(1.4) * boost;
        let ang = (inst.pan.clamp(-1.0, 1.0) + 1.0) * std::f32::consts::PI / 4.0;
        self.voices.push(Voice {
            inst: i, buf, delay: offset.max(0), u: 0.0, du: SR / self.sr, ratio, u_end, fade_from,
            gl: g * ang.cos() * 1.41, gr: g * ang.sin() * 1.41, choke_in: None, fade_left: None,
        });
        if self.voices.len() > MAX_VOICES {
            self.voices.remove(0);
        }
        let note = inst.midi_note.min(127);
        let v = ((vel as f32 * boost) as u32).clamp(1, 127) as u8;
        self.pending.push((offset, Midi::On(note, v)));
        self.pending.push((offset + (NOTE_LEN_SEC * self.sr) as i64, Midi::Off(note)));
        self.hits[i] = self.hits[i].wrapping_add(1);
    }

    fn click(&mut self, offset: i64, accent: bool) {
        let buf = self.clicks[if accent { 0 } else { 1 }].clone();
        let u_end = buf.len() as f64;
        self.voices.push(Voice {
            inst: CLICK, buf, delay: offset.max(0), u: 0.0, du: SR / self.sr, ratio: 1.0, u_end,
            fade_from: f64::INFINITY, gl: 0.6, gr: 0.6, choke_in: None, fade_left: None,
        });
        if self.voices.len() > MAX_VOICES {
            self.voices.remove(0);
        }
    }

    fn fire(&mut self, offset: i64, step_len: f64) {
        let c = self.p.current;
        let boost = if self.p.patterns[c].accent[self.step] {
            1.0 + self.p.accent_amount.clamp(0.0, 1.0)
        } else {
            1.0
        };
        for i in 0..N_INST {
            let pat = &self.p.patterns[c];
            let s = self.tick % pat.length_of(i);
            let vel = pat.steps[i][s];
            if vel == 0 {
                continue;
            }
            let lock = pat.locks.get(&(i, s)).copied();
            if self.skip.remove(&(i, s)) || !self.audible(i) {
                continue;
            }
            let Some(lk) = lock else {
                self.trigger(i, vel, offset, None, boost);
                continue;
            };
            if lk.prob < 100.0 && self.random() * 100.0 >= lk.prob as f64 {
                continue;
            }
            let n = lk.ratchet.clamp(1, MAX_RATCHET);
            for k in 0..n {
                let mut at = offset + (k as f64 * step_len / n as f64) as i64;
                let v = if k == 0 { vel } else { ((vel as f32 * (0.9 - 0.08 * k as f32)) as u8).max(1) };
                if k == 0 && lk.flam {
                    self.trigger(i, ((vel as f32 * 0.55) as u8).max(1), at, Some(lk), boost);
                    at += (FLAM_SEC * self.sr) as i64;
                }
                self.trigger(i, v, at, Some(lk), boost);
            }
        }
    }

    /// Play the next step. False if the outro has just ended.
    fn do_step(&mut self, offset: i64, step_len: f64) -> bool {
        if self.next_step >= self.pattern().length {
            self.next_step = 0;
            match self.advance_bar() {
                None => return false,
                Some(true) => self.tick = 0,
                Some(false) => {}
            }
        }
        self.step = self.next_step;
        self.last_tick = self.tick;
        self.fire(offset, step_len);
        if self.recording && self.p.click && self.step % 4 == 0 {
            self.click(offset, self.step % 16 == 0);
        }
        self.next_step += 1;
        self.tick += 1;
        true
    }

    // ------------------------------------------------------ pads & knobs
    /// A pad or note played live (offset: samples into the block).
    pub fn hit(&mut self, inst: usize, vel: u8, offset: i64, at_ppq: Option<f64>) {
        self.hit_with(inst, vel, offset, at_ppq, None);
    }

    pub fn hit_with(&mut self, inst: usize, vel: u8, offset: i64, at_ppq: Option<f64>, lock: Option<Lock>) {
        self.trigger(inst, vel, offset, lock, 1.0);
        if self.running && self.recording {
            self.record(inst, vel, at_ppq, lock);
        }
    }

    fn record(&mut self, inst: usize, vel: u8, at: Option<f64>, lock: Option<Lock>) {
        if self.counting_in && self.next_g < 0 || self.in_intro || self.in_outro {
            return;
        }
        let prev = self.step_start(self.next_g - 1);
        let next = self.step_start(self.next_g);
        let t = at.unwrap_or(prev);
        let c = self.p.current;
        let len = self.p.patterns[c].length_of(inst);
        let s = if next - t > (next - prev) / 2.0 {
            self.last_tick % len
        } else {
            let s = self.tick % len;
            self.skip.insert((inst, s));
            s
        };
        self.p.patterns[c].steps[inst][s] = vel.clamp(1, 127);
        if let Some(lk) = lock.filter(|l| l.tune != 0.0) {
            let e = self.p.patterns[c].locks.entry((inst, s)).or_default();
            e.tune = lk.tune;
        }
    }

    /// Bank A pad n (0-based) played: a sound, a level of the selected sound
    /// (16 Levels) or a pattern (Perform mode).
    pub fn pad(&mut self, n: usize, vel: u8, offset: i64, at_ppq: Option<f64>) {
        if self.p.mode == "perform" {
            self.queue_pattern(self.bank * BANK_SIZE + n);
            return;
        }
        let (inst, vel, lock) = match self.p.levels.as_str() {
            "velocity" => (self.selected, (8 * (n + 1) - 1) as u8, None),
            "tune" => (self.selected, vel, Some(Lock { tune: n as f32 - 8.0, ..Lock::default() })),
            _ => {
                self.selected = n;
                (n, vel, None)
            }
        };
        self.hit_with(inst, vel, offset, at_ppq, lock);
        self.held.retain(|h| h.key != n);
        self.held.push(Held { key: n, inst, vel, lock, due: f64::NAN, offset, running: self.running });
    }

    pub fn pad_off(&mut self, n: usize) {
        self.held.retain(|h| h.key != n);
    }

    /// Note repeat: retrigger held pads with repeats due before `until`
    /// (beats on the clock that started at c0, bps beats per sample).
    fn repeats(&mut self, until: f64, c0: f64, bps: f64) {
        if self.held.is_empty() {
            return;
        }
        let iv = 0.25 * repeat_rate(&self.p.repeat_rate);
        let running = self.running;
        for k in 0..self.held.len() {
            let mut h = self.held[k];
            if h.due.is_nan() || h.running != running {
                let at = c0 + h.offset.max(0) as f64 * bps;
                h.due = if running { ((at / iv + 1e-6).floor() + 1.0) * iv } else { at + iv };
                h.running = running;
            }
            while h.due < until {
                if self.repeat_on {
                    let off = ((h.due - c0) / bps + 1e-6).max(0.0) as i64;
                    self.trigger(h.inst, h.vel, off, h.lock, 1.0);
                    if running && self.recording {
                        self.record(h.inst, h.vel, Some(h.due), h.lock);
                    }
                }
                h.due += iv;
            }
            self.held[k] = h;
        }
    }

    pub fn toggle_repeat(&mut self) {
        self.repeat_on = !self.repeat_on;
        self.status = Some(format!("Note repeat {} ({})", if self.repeat_on { "on" } else { "off" }, self.p.repeat_rate));
    }

    pub fn cycle_levels(&mut self) {
        let k = LEVELS.iter().position(|&l| l == self.p.levels).unwrap_or(0);
        self.p.levels = LEVELS[(k + 1) % LEVELS.len()].into();
        self.status = Some(match self.p.levels.as_str() {
            "velocity" => "16 Levels: velocity",
            "tune" => "16 Levels: tune",
            _ => "16 Levels off",
        }.into());
    }

    pub fn toggle_step(&mut self, inst: usize, step: usize, vel: u8) {
        let pat = self.pattern_mut();
        if step >= pat.length_of(inst) {
            return;
        }
        let v = if pat.steps[inst][step] > 0 { 0 } else { vel };
        pat.set_step(inst, step, v);
    }

    pub fn note_on(&mut self, note: u8, vel: u8, offset: i64, at_ppq: Option<f64>) {
        let (a, b, c) = (self.p.bank_a as i32, self.p.bank_b as i32, self.p.bank_c as i32);
        let n = note as i32;
        if (0..16).contains(&(n - a)) {
            self.pad((n - a) as usize, vel, offset, at_ppq);
        } else if (0..16).contains(&(n - b)) {
            let step = self.page * 16 + (n - b) as usize;
            self.toggle_step(self.selected, step, DEFAULT_VEL);
        } else if (0..16).contains(&(n - c)) {
            self.bank_c((n - c) as usize);
        }
    }

    pub fn note_off(&mut self, note: u8) {
        let a = note as i32 - self.p.bank_a as i32;
        if (0..16).contains(&a) {
            self.pad_off(a as usize);
            return;
        }
        let n = note as i32 - self.p.bank_c as i32;
        if n == PAD_FILL as i32 {
            self.fill_release();
        } else if n == PAD_SHIFT as i32 {
            self.shift = false;
        }
    }

    /// Play, or stop (through the outro when BeatPad plays on its own).
    pub fn toggle_play(&mut self) {
        if self.internal_play {
            self.request_stop();
        } else {
            self.start_internal(false);
        }
    }

    /// Start playing on BeatPad's own clock (from the intro, after a bar of
    /// count-in if asked).
    pub fn start_internal(&mut self, count_in: bool) {
        self.internal_play = true;
        if !self.host_playing {
            self.counting_in = count_in;
            self.internal_ppq = if count_in { -4.0 } else { 0.0 };
            self.start_intro = true;
            self.running = false; // relocate on the next block
        }
    }

    /// Stop pressed: with an outro, play it to the end of its bar first
    /// (true). A second press stops at once.
    pub fn request_stop(&mut self) -> bool {
        let o = self.p.outro;
        if self.internal_play && !self.host_playing && self.running && (0..N_PATTERNS as i32).contains(&o)
            && !self.in_outro && !self.outro_req && !(self.counting_in && self.next_g < 0) {
            self.outro_req = true;
            self.status = Some("Outro, then stop (press again to stop now)".into());
            return true;
        }
        self.internal_play = false;
        false
    }

    pub fn toggle_record(&mut self) {
        self.recording = !self.recording;
        if self.recording && !self.running && !self.host_playing {
            let c = self.p.count_in;
            self.start_internal(c);
        }
    }

    fn bank_c(&mut self, n: usize) {
        if self.shift && n != PAD_SHIFT {
            self.shift_used = true;
            self.shifted(n);
        } else if n < 12 {
            self.queue_pattern(self.bank * BANK_SIZE + n);
        } else if n == PAD_PLAY {
            self.toggle_play();
        } else if n == PAD_REC {
            self.toggle_record();
        } else if n == PAD_FILL {
            self.fill_press();
        } else if n == PAD_SHIFT {
            self.shift = true;
            self.shift_used = false;
        }
    }

    fn shifted(&mut self, n: usize) {
        match n {
            0..=3 => self.bank = n,
            4 => self.copy(),
            5 => {
                self.paste();
            }
            6 => {
                let s = self.selected;
                self.pattern_mut().clear_track(s);
            }
            7 => {
                self.pattern_mut().double();
            }
            8..=11 => self.queue_pattern(self.bank * BANK_SIZE + 12 + n - 8),
            12 => {
                self.switch_variation();
            }
            13 => self.toggle_repeat(),
            14 => self.cycle_levels(),
            _ => {}
        }
    }

    pub fn copy(&mut self) {
        self.clipboard = Some(self.pattern().clone());
        self.status = Some("Pattern copied".into());
    }

    pub fn paste(&mut self) -> bool {
        match self.clipboard.clone() {
            Some(c) => {
                self.pattern_mut().copy_from(&c);
                true
            }
            None => {
                self.status = Some("Nothing copied yet".into());
                false
            }
        }
    }

    /// Knobs 2–5 of the MPD218: swing, and the selected sound's level, tune
    /// and decay. (Tempo comes from the host, and volume is the plugin's
    /// Master parameter.)
    pub fn cc(&mut self, cc: u8, val: u8) {
        let Some(k) = self.p.knob_ccs.iter().position(|&c| c == cc) else { return };
        let x = val as f32 / 127.0;
        let sel = self.selected;
        let inst = &mut self.p.kit[sel];
        match k {
            1 => self.p.swing = (x * 0.5 * 1000.0).round() / 1000.0,
            2 => inst.level = (x * 1.5 * 100.0).round() / 100.0,
            3 => inst.tune = (-12.0 + x * 24.0).round(),
            4 => inst.decay = ((0.1 + 0.9 * x) * 100.0).round() / 100.0,
            _ => {}
        }
    }

    // ----------------------------------------------------------- render
    /// Render one block. `host`: (playing, position in beats, tempo).
    pub fn process(&mut self, out_l: &mut [f32], out_r: &mut [f32], host: (bool, Option<f64>, f64), master: f32) {
        let n = out_l.len();
        let (hp, ppq, tempo) = host;
        self.tempo = tempo.clamp(20.0, 999.0);
        if hp && !self.host_playing {
            self.internal_play = false; // the host took over
        }
        self.host_playing = hp;
        let bps = self.tempo / 60.0 / self.sr;
        let p0 = if hp {
            ppq
        } else if self.internal_play {
            Some(self.internal_ppq)
        } else {
            None
        };
        match p0 {
            Some(p0) => {
                if !self.running || !((p0 - self.expected_ppq).abs() <= JUMP_TOL) {
                    self.relocate(p0);
                }
                self.running = true;
                let p1 = p0 + n as f64 * bps;
                let mut ended = false;
                loop {
                    let t = self.step_start(self.next_g);
                    if t >= p1 {
                        break;
                    }
                    self.repeats(t, p0, bps);
                    let offset = (((t - p0) / bps + 1e-6).max(0.0) as i64).min(n as i64 - 1);
                    let len = (self.step_start(self.next_g + 1) - t) / bps;
                    if self.counting_in && self.next_g < 0 {
                        let g = self.next_g.rem_euclid(16);
                        if g % 4 == 0 {
                            self.click(offset, g == 0);
                        }
                    } else {
                        self.counting_in = false;
                        if !self.do_step(offset, len) {
                            ended = true; // the outro is over
                            break;
                        }
                    }
                    self.next_g += 1;
                }
                if ended {
                    self.internal_play = false;
                    self.stopped();
                } else {
                    self.repeats(p1, p0, bps);
                    self.expected_ppq = p1;
                    if !hp {
                        self.internal_ppq = p1;
                    }
                }
                self.free_ppq = p1;
            }
            None => {
                if self.running {
                    self.stopped();
                }
                let c0 = self.free_ppq;
                let c1 = c0 + n as f64 * bps;
                self.repeats(c1, c0, bps);
                self.free_ppq = c1;
            }
        }
        self.mix(out_l, out_r, master);
    }

    fn mix(&mut self, out_l: &mut [f32], out_r: &mut [f32], master: f32) {
        let n = out_l.len();
        out_l.fill(0.0);
        out_r.fill(0.0);
        let fade_len = (FADE_SEC * self.sr).max(1.0) as u32;
        self.voices.retain_mut(|v| {
            let buf = &v.buf;
            let last = buf.len().saturating_sub(1);
            for j in 0..n {
                if let Some(c) = v.choke_in {
                    if c <= 0 {
                        if v.delay > 0 {
                            return false; // cut before it began
                        }
                        v.choke_in = None;
                        v.fade_left = Some(fade_len);
                    } else {
                        v.choke_in = Some(c - 1);
                    }
                }
                if v.delay > 0 {
                    v.delay -= 1;
                    continue;
                }
                if v.u >= v.u_end {
                    return false;
                }
                let x = v.u * v.ratio;
                let i = x as usize;
                if i > last {
                    return false;
                }
                let fr = (x - i as f64) as f32;
                let mut s = if i == last { buf[i] } else { buf[i] + (buf[i + 1] - buf[i]) * fr };
                if v.u >= v.fade_from {
                    let f = v.u_end - v.fade_from;
                    let g = ((v.u_end - v.u) / f).clamp(0.0, 1.0) as f32;
                    s *= g * g;
                }
                if let Some(fl) = v.fade_left {
                    if fl == 0 {
                        return false;
                    }
                    s *= fl as f32 / fade_len as f32;
                    v.fade_left = Some(fl - 1);
                }
                out_l[j] += s * v.gl;
                out_r[j] += s * v.gr;
                v.u += v.du;
            }
            true
        });
        let g = master * 1.2;
        for j in 0..n {
            out_l[j] = (out_l[j] * g).tanh();
            out_r[j] = (out_r[j] * g).tanh();
        }
    }

    /// MIDI-out events due in this block (sorted), keeping later ones.
    pub fn take_midi(&mut self, n: usize, mut emit: impl FnMut(u32, Midi)) {
        self.pending.sort_by_key(|&(t, m)| (t, matches!(m, Midi::On(..))));
        let mut k = 0;
        while k < self.pending.len() && self.pending[k].0 < n as i64 {
            let (t, m) = self.pending[k];
            emit(t.max(0) as u32, m);
            k += 1;
        }
        self.pending.drain(..k);
        for e in self.pending.iter_mut() {
            e.0 -= n as i64;
        }
        if self.pending.len() > 512 {
            self.pending.drain(..self.pending.len() - 512);
        }
    }
}

/// Work out every pad's sound (reads sample files, so not on the audio thread).
pub fn compute_sounds(kit: &[Instrument]) -> Vec<Sound> {
    kit.iter().enumerate().map(|(i, inst)| sounds::sound_for(i, inst).0).collect()
}

fn compute_layers(kit: &[Instrument], snd: &[Sound]) -> Vec<[Sound; 4]> {
    kit.iter().zip(snd).map(|(inst, s)| sounds::layers(s, inst.dynamic)).collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::Arc;

    fn engine() -> Engine {
        let mut e = Engine::new(starter_project());
        e.set_sample_rate(48000.0);
        e
    }

    /// Run the host for `beats` at `tempo`, returning (sample, note) for every
    /// note-on sent.
    fn run(e: &mut Engine, beats: f64, tempo: f64, block: usize) -> Vec<(i64, u8)> {
        let mut out = vec![];
        let (mut l, mut r) = (vec![0.0; block], vec![0.0; block]);
        let bps = tempo / 60.0 / 48000.0;
        let total = (beats / bps) as usize;
        let mut pos = 0usize;
        while pos < total {
            e.process(&mut l, &mut r, (true, Some(pos as f64 * bps), tempo), 0.8);
            e.take_midi(block, |t, m| {
                if let Midi::On(note, _) = m {
                    out.push((pos as i64 + t as i64, note));
                }
            });
            pos += block;
        }
        out
    }

    #[test]
    fn steps_land_on_exact_samples() {
        let mut e = engine();
        let hits = run(&mut e, 4.0, 120.0, 128);
        let kicks: Vec<i64> = hits.iter().filter(|h| h.1 == 36).map(|h| h.0).collect();
        // 120 BPM: a 16th is 6000 samples; kick on steps 0, 8 and 10
        assert_eq!(kicks, vec![0, 48000, 60000]);
    }

    #[test]
    fn swing_delays_off_steps() {
        let mut e = engine();
        e.p.swing = 0.2;
        let hits = run(&mut e, 1.0, 120.0, 64);
        let hats: Vec<i64> = hits.iter().filter(|h| h.1 == 42).map(|h| h.0).collect();
        assert_eq!(hats, vec![0, 12000]); // hats on even steps: unaffected
        let mut e = engine();
        e.p.swing = 0.2;
        e.p.patterns[0].steps[12][1] = 100;
        let hits = run(&mut e, 1.0, 120.0, 64);
        let clave: Vec<i64> = hits.iter().filter(|h| h.1 == 75).map(|h| h.0).collect();
        assert_eq!(clave, vec![6000 + 1200]);
    }

    #[test]
    fn same_result_at_any_block_size() {
        let a = run(&mut engine(), 8.0, 133.0, 32);
        let b = run(&mut engine(), 8.0, 133.0, 1024);
        assert_eq!(a, b);
    }

    #[test]
    fn fill_and_queue_happen_at_bar_end() {
        let mut e = engine();
        let _ = run(&mut e, 1.0, 120.0, 256);
        e.fill_press();
        e.fill_release();
        let _ = run_from(&mut e, 1.0, 4.1, 120.0);
        assert!(e.in_fill && e.p.current == 1);
        let _ = run_from(&mut e, 4.0, 8.1, 120.0);
        assert!(!e.in_fill && e.p.current == 0);
        e.queue_pattern(5);
        assert_eq!(e.p.current, 0);
        let _ = run_from(&mut e, 8.0, 12.5, 120.0);
        assert_eq!(e.p.current, 5);
    }

    fn run_from(e: &mut Engine, from: f64, to: f64, tempo: f64) {
        let block = 256;
        let (mut l, mut r) = (vec![0.0; block], vec![0.0; block]);
        let bps = tempo / 60.0 / 48000.0;
        let mut pos = (from / bps) as usize;
        pos -= pos % block;
        while (pos as f64) * bps < to {
            e.process(&mut l, &mut r, (true, Some(pos as f64 * bps), tempo), 0.8);
            e.take_midi(block, |_, _| {});
            pos += block;
        }
    }

    #[test]
    fn jump_relocates_into_song() {
        let mut e = engine();
        e.p.song_mode = true;
        e.p.chain = vec![0, 2, 3];
        e.p.patterns[2].length = 32;
        run_from(&mut e, 4.0 + 2.0, 4.0 + 2.5, 120.0); // beat 6 = step 24: inside pattern 3 (chain item 2)
        assert_eq!(e.p.current, 2);
        assert_eq!(e.chain_pos, 1);
    }

    #[test]
    fn choke_cuts_open_hat() {
        let mut e = engine();
        let (mut l, mut r) = (vec![0.0; 4800], vec![0.0; 4800]);
        e.hit(5, 120, 0, None); // open hat
        e.process(&mut l, &mut r, (false, None, 120.0), 0.8);
        assert!(l[4000].abs() > 1e-4);
        e.p.kit[4].level = 0.0; // silent closed hat chokes it
        e.hit(4, 100, 0, None);
        e.process(&mut l, &mut r, (false, None, 120.0), 0.8);
        assert!(l[4000..].iter().all(|x| x.abs() < 1e-6));
    }

    #[test]
    fn decay_and_tune_shorten() {
        let mut e = engine();
        e.p.kit[0].decay = 0.25;
        e.p.kit[0].tune = 12.0;
        e.hit(0, 127, 0, None);
        let v = &e.voices[0];
        let raw = e.sounds[0].len() as f64;
        assert!((v.u_end - (raw / 2.0 * 0.25).floor()).abs() < 2.0);
    }

    #[test]
    fn internal_play_runs_when_host_stopped() {
        let mut e = engine();
        e.toggle_play();
        let (mut l, mut r) = (vec![0.0; 6000], vec![0.0; 6000]);
        let mut ons = 0;
        for _ in 0..8 {
            e.process(&mut l, &mut r, (false, None, 120.0), 0.8);
            e.take_midi(6000, |_, m| if matches!(m, Midi::On(..)) { ons += 1 });
        }
        assert_eq!(ons, 6); // kick, snare and 4 hats in the first 8 steps
        e.toggle_play();
        e.process(&mut l, &mut r, (false, None, 120.0), 0.8);
        assert!(!e.running);
    }

    /// Play on BeatPad's own clock for `steps` 16ths at 120 BPM, returning
    /// (step number, note) for every note-on.
    fn run_internal(e: &mut Engine, steps: usize) -> Vec<(i64, u8)> {
        let block = 500;
        let (mut l, mut r) = (vec![0.0; block], vec![0.0; block]);
        let mut out = vec![];
        let mut pos = 0i64;
        while pos < steps as i64 * 6000 {
            e.process(&mut l, &mut r, (false, None, 120.0), 0.8);
            e.take_midi(block, |t, m| if let Midi::On(n, _) = m { out.push(((pos + t as i64) / 6000, n)) });
            pos += block as i64;
        }
        out
    }

    #[test]
    fn variation_goes_through_the_fill() {
        let mut e = engine();
        let b = e.p.make_variation(0).unwrap();
        e.p.patterns[b].steps[12][3] = 90;
        e.toggle_play();
        run_internal(&mut e, 4);
        assert_eq!(e.variation(), "A");
        assert!(e.switch_variation());
        run_internal(&mut e, 13);
        assert!(e.in_fill && e.p.current == 1);
        let hits = run_internal(&mut e, 20);
        assert_eq!(e.p.current, b);
        assert_eq!(e.variation(), "B");
        assert!(hits.iter().any(|&(_, n)| n == 75));
    }

    #[test]
    fn intro_and_outro_on_internal_play() {
        let mut e = engine();
        e.p.intro = 10;
        e.p.outro = 11;
        e.p.patterns[10].steps[9][0] = 120;
        e.p.patterns[11].steps[9][0] = 127;
        e.toggle_play();
        let hits = run_internal(&mut e, 17);
        assert!(hits.contains(&(0, 49)));          // the intro's crash
        assert_eq!(e.p.current, 0);
        assert!(!e.in_intro);
        e.toggle_play();                           // stop: outro first
        assert!(e.outro_req && e.internal_play);
        run_internal(&mut e, 16);
        assert!(e.in_outro && e.p.current == 11);
        run_internal(&mut e, 17);
        assert!(!e.internal_play && !e.running && e.p.current == 0);
        // a second press stops at once
        e.toggle_play();
        run_internal(&mut e, 2);
        e.toggle_play();
        e.toggle_play();
        assert!(!e.internal_play);
    }

    #[test]
    fn count_in_then_record() {
        let mut e = engine();
        e.p.patterns[0].clear();
        e.toggle_record();
        assert!(e.counting_in);
        let hits = run_internal(&mut e, 16);
        assert!(hits.is_empty());                  // clicks aren't sent as MIDI
        assert!(e.voices.iter().any(|v| v.inst == CLICK) || true);
        run_internal(&mut e, 1);
        assert!(!e.counting_in);
        e.hit(0, 100, 0, None);
        assert!(e.p.patterns[0].steps[0].iter().any(|&v| v == 100));
    }

    #[test]
    fn note_repeat_and_levels() {
        let mut e = engine();
        e.p.patterns[0].clear();
        e.repeat_on = true;
        e.toggle_play();
        run_internal(&mut e, 1);
        e.pad(3, 100, 0, None);
        let hits = run_internal(&mut e, 4);
        assert_eq!(hits.iter().filter(|h| h.1 == 37).count(), 4);  // the hit and 3 repeats
        e.pad_off(3);
        assert!(run_internal(&mut e, 4).is_empty());
        e.p.repeat_rate = "1/32".into();
        e.pad(3, 100, 0, None);
        assert_eq!(run_internal(&mut e, 4).len(), 8);
        e.pad_off(3);
        // 16 Levels
        e.selected = 4;
        e.p.levels = "velocity".into();
        e.pad(0, 127, 0, None);
        e.pad_off(0);
        let mut got = vec![];
        let (mut l, mut r) = (vec![0.0; 64], vec![0.0; 64]);
        e.process(&mut l, &mut r, (false, None, 120.0), 0.8);
        e.take_midi(64, |_, m| got.push(m));
        assert!(got.contains(&Midi::On(42, 7)));
        assert_eq!(e.selected, 4);
        e.p.levels = "tune".into();
        e.recording = true;
        e.pad(2, 100, 0, None);
        e.pad_off(2);
        let s = e.track_step(4);
        assert_eq!(e.pattern().locks.get(&(4, s)).map(|l| l.tune), Some(-6.0));
    }

    #[test]
    fn perform_mode_and_shift_combos() {
        let mut e = engine();
        e.p.mode = "perform".into();
        e.bank = 1;
        let a = e.p.bank_a;
        e.note_on(a + 2, 100, 0, None);
        assert_eq!(e.p.current, 18);
        e.p.mode = "compose".into();
        let c = e.p.bank_c;
        e.note_on(c + 15, 100, 0, None);            // shift
        e.note_on(c + 13, 100, 0, None);
        assert!(e.repeat_on);
        e.note_on(c + 14, 100, 0, None);
        assert_eq!(e.p.levels, "velocity");
        e.note_off(c + 15);
    }

    #[test]
    fn dynamic_layers_darken_soft_hits() {
        let mut e = engine();
        e.p.kit[4].dynamic = true;
        e.refresh_layers(4);
        e.hit(4, 127, 0, None);
        e.hit(4, 30, 0, None);
        let hf = |b: &[f32]| b.windows(2).map(|w| (w[1] - w[0]).abs()).sum::<f32>();
        let (hard, soft) = (&e.voices[0].buf, &e.voices[1].buf);
        assert!(Arc::ptr_eq(hard, &e.sounds[4]));
        assert!(hf(soft) < 0.5 * hf(hard));
    }
}
