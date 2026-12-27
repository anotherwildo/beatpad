//! BeatPad as a CLAP / VST3 instrument plugin.

mod gui;
pub use beatpad_core::{engine, model, sounds};

use engine::{compute_sounds, Engine, Midi};
use model::{starter_project, Project, N_PATTERNS};
use nih_plug::params::persist::PersistentField;
use nih_plug::prelude::*;
use nih_plug_egui::EguiState;
use parking_lot::Mutex;
use std::sync::atomic::{AtomicI32, Ordering};
use std::sync::Arc;

pub type Shared = Arc<Mutex<Engine>>;

/// The Pattern parameter's latest value, and the one the engine has taken.
/// A host can change the parameter without running the audio (a CLAP
/// "flush"), so the change is also taken when the project is saved, and the
/// saved project is the same either way.
#[derive(Default)]
pub struct PatternLink {
    pub now: AtomicI32,
    pub seen: AtomicI32,
}

impl PatternLink {
    /// Hand a changed Pattern parameter to the engine (it switches at the end of the bar while playing).
    pub fn apply(&self, e: &mut Engine) {
        let now = self.now.load(Ordering::Relaxed);
        if self.seen.swap(now, Ordering::Relaxed) != now {
            e.queue_pattern((now - 1).max(0) as usize);
        }
    }
}

/// Saves the whole BeatPad project (the same JSON as the app's project
/// files) inside the host's session.
pub struct ProjectState(pub Shared, pub Arc<PatternLink>);

impl<'a> PersistentField<'a, String> for ProjectState {
    fn set(&self, text: String) {
        if let Ok(p) = Project::from_json(&text) {
            let sounds = compute_sounds(&p.kit);
            self.0.lock().set_project(p, sounds);
        }
        // the parameters were restored first: the saved project already has their pattern
        self.1.seen.store(self.1.now.load(Ordering::Relaxed), Ordering::Relaxed);
    }

    fn map<F, R>(&self, f: F) -> R
    where
        F: Fn(&String) -> R,
    {
        let mut e = self.0.lock();
        self.1.apply(&mut e);
        let text = e.p.to_json();
        drop(e);
        f(&text)
    }
}

#[derive(Params)]
pub struct BeatPadParams {
    #[persist = "editor-state"]
    editor_state: Arc<EguiState>,

    #[persist = "project"]
    project: ProjectState,

    #[id = "master"]
    pub master: FloatParam,

    /// Automate this in Bitwig to switch patterns (at the end of the bar).
    #[id = "pattern"]
    pub pattern: IntParam,
}

pub struct BeatPad {
    params: Arc<BeatPadParams>,
    engine: Shared,
    link: Arc<PatternLink>,
}

impl Default for BeatPad {
    fn default() -> Self {
        let engine: Shared = Arc::new(Mutex::new(Engine::new(starter_project())));
        let link = Arc::new(PatternLink { now: AtomicI32::new(1), seen: AtomicI32::new(1) });
        let l2 = link.clone();
        let params = Arc::new(BeatPadParams {
            editor_state: EguiState::from_size(gui::WIDTH, gui::HEIGHT),
            project: ProjectState(engine.clone(), link.clone()),
            master: FloatParam::new("Master", 0.8, FloatRange::Linear { min: 0.0, max: 1.0 })
                .with_smoother(SmoothingStyle::Linear(20.0))
                .with_unit(" %")
                .with_value_to_string(formatters::v2s_f32_percentage(0))
                .with_string_to_value(formatters::s2v_f32_percentage()),
            pattern: IntParam::new("Pattern", 1, IntRange::Linear { min: 1, max: N_PATTERNS as i32 })
                .with_value_to_string(Arc::new(|v| model::pattern_label((v - 1).max(0) as usize)))
                .with_string_to_value(Arc::new(|s| model::parse_pattern(s).map(|n| n as i32 + 1)))
                .with_callback(Arc::new(move |v| l2.now.store(v, Ordering::Relaxed))),
        });
        Self { params, engine, link }
    }
}

impl Plugin for BeatPad {
    const NAME: &'static str = "Ouroboros BeatPad";
    const VENDOR: &'static str = "William Maitland";
    const URL: &'static str = "https://github.com/anotherwildo/beatpad";
    const EMAIL: &'static str = "";
    const VERSION: &'static str = env!("CARGO_PKG_VERSION");

    const AUDIO_IO_LAYOUTS: &'static [AudioIOLayout] = &[AudioIOLayout {
        main_input_channels: None,
        main_output_channels: NonZeroU32::new(2),
        ..AudioIOLayout::const_default()
    }];

    const MIDI_INPUT: MidiConfig = MidiConfig::MidiCCs;
    const MIDI_OUTPUT: MidiConfig = MidiConfig::Basic;
    const SAMPLE_ACCURATE_AUTOMATION: bool = false;

    type SysExMessage = ();
    type BackgroundTask = ();

    fn params(&self) -> Arc<dyn Params> {
        self.params.clone()
    }

    fn editor(&mut self, _executor: AsyncExecutor<Self>) -> Option<Box<dyn Editor>> {
        gui::create(self.params.clone(), self.engine.clone(), self.params.editor_state.clone())
    }

    fn initialize(&mut self, _layout: &AudioIOLayout, cfg: &BufferConfig, _ctx: &mut impl InitContext<Self>) -> bool {
        self.engine.lock().set_sample_rate(cfg.sample_rate as f64);
        let v = self.params.pattern.value();
        self.link.now.store(v, Ordering::Relaxed);
        self.link.seen.store(v, Ordering::Relaxed);
        true
    }

    fn reset(&mut self) {
        self.engine.lock().reset();
    }

    fn process(&mut self, buffer: &mut Buffer, _aux: &mut AuxiliaryBuffers, ctx: &mut impl ProcessContext<Self>) -> ProcessStatus {
        let n = buffer.samples();
        let t = ctx.transport();
        let sr = t.sample_rate as f64;
        let tempo = t.tempo.unwrap_or(120.0);
        let ppq = t.pos_beats();
        let playing = t.playing;
        let host = (playing, ppq, tempo);
        let bps = tempo / 60.0 / sr;
        let master = self.params.master.smoothed.next_step(n as u32);

        let mut e = self.engine.lock();
        self.link.now.store(self.params.pattern.value(), Ordering::Relaxed);
        self.link.apply(&mut e);
        while let Some(ev) = ctx.next_event() {
            let at = |timing: u32| if playing { ppq.map(|p| p + timing as f64 * bps) } else { None };
            match ev {
                NoteEvent::NoteOn { timing, note, velocity, .. } => {
                    let v = (velocity * 127.0).round().clamp(1.0, 127.0) as u8;
                    e.note_on(note, v, timing as i64, at(timing));
                }
                NoteEvent::NoteOff { note, .. } => e.note_off(note),
                NoteEvent::MidiCC { cc, value, .. } => e.cc(cc, (value * 127.0).round() as u8),
                _ => {}
            }
        }
        let out = buffer.as_slice();
        let (l, rest) = out.split_at_mut(1);
        e.process(l[0], rest[0], host, master);
        let ch = e.p.midi_channel.clamp(1, 16) - 1;
        e.take_midi(n, |timing, m| match m {
            Midi::On(note, v) => ctx.send_event(NoteEvent::NoteOn {
                timing, voice_id: None, channel: ch, note, velocity: v as f32 / 127.0,
            }),
            Midi::Off(note) => ctx.send_event(NoteEvent::NoteOff {
                timing, voice_id: None, channel: ch, note, velocity: 0.0,
            }),
        });
        ProcessStatus::KeepAlive
    }
}

impl ClapPlugin for BeatPad {
    const CLAP_ID: &'static str = "net.williammaitland.beatpad";
    const CLAP_DESCRIPTION: Option<&'static str> = Some("16-step drum machine for any MIDI pad controller");
    const CLAP_MANUAL_URL: Option<&'static str> = Some(Self::URL);
    const CLAP_SUPPORT_URL: Option<&'static str> = Some(Self::URL);
    const CLAP_FEATURES: &'static [ClapFeature] = &[
        ClapFeature::Instrument,
        ClapFeature::DrumMachine,
        ClapFeature::Drum,
        ClapFeature::Stereo,
    ];
}

impl Vst3Plugin for BeatPad {
    const VST3_CLASS_ID: [u8; 16] = *b"BeatPadDrumMach1";
    const VST3_SUBCATEGORIES: &'static [Vst3SubCategory] =
        &[Vst3SubCategory::Instrument, Vst3SubCategory::Drum];
}

nih_export_clap!(BeatPad);
nih_export_vst3!(BeatPad);
