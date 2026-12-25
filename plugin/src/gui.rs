//! The plugin window: pattern grid, pads, kit and sound settings.

use crate::engine::{compute_sounds, Engine};
use crate::model::*;
use crate::sounds;
use crate::{BeatPadParams, Shared};
use nih_plug::prelude::*;
use nih_plug_egui::egui::{self, Color32, CornerRadius, RichText, Sense, Stroke, Vec2};
use nih_plug_egui::{create_egui_editor, widgets, EguiState};
use std::path::PathBuf;
use std::sync::Arc;

pub const WIDTH: u32 = 1180;
pub const HEIGHT: u32 = 720;

const BG: Color32 = Color32::from_rgb(0x1b, 0x1d, 0x22);
const PANEL: Color32 = Color32::from_rgb(0x25, 0x28, 0x2f);
const CELL: Color32 = Color32::from_rgb(0x33, 0x37, 0x40);
const CELL_BEAT: Color32 = Color32::from_rgb(0x3d, 0x42, 0x4d);
const OFF_TRACK: Color32 = Color32::from_rgb(0x22, 0x24, 0x29);
const ACCENT: Color32 = Color32::from_rgb(0xf0, 0x93, 0x2b);
const ON: Color32 = Color32::from_rgb(0x2e, 0xa0, 0xd8);
const PLAYHEAD: Color32 = Color32::from_rgb(0xf5, 0xf5, 0xf5);
const MUTE: Color32 = Color32::from_rgb(0xc0, 0x39, 0x2b);
const SOLO: Color32 = Color32::from_rgb(0xe5, 0xc0, 0x3a);
const GREEN: Color32 = Color32::from_rgb(0x27, 0xae, 0x60);

#[derive(Default)]
struct UiState {
    chain_text: String,
    chain_focus: bool,
    kit_name: String,
    last_hits: [u32; N_INST],
    flash: [u8; N_INST],
    pad_down: Option<usize>,
    saved_kits: Vec<(String, PathBuf)>,
    kits_scanned: bool,
}

/// What the screen shows, copied out of the engine each frame.
struct View {
    p: Project,
    selected: usize,
    page: usize,
    bank: usize,
    playing: bool,
    host_playing: bool,
    internal_play: bool,
    recording: bool,
    tempo: f64,
    queued: Option<usize>,
    in_fill: bool,
    after_fill: Option<usize>,
    in_intro: bool,
    in_outro: bool,
    outro_req: bool,
    counting_in: bool,
    repeat_on: bool,
    variation: &'static str,
    last_tick: usize,
    hits: [u32; N_INST],
    status: Option<String>,
    sample_ok: Vec<bool>,
}

fn view(e: &mut Engine) -> View {
    View {
        p: e.p.clone(),
        selected: e.selected,
        page: e.page,
        bank: e.bank,
        playing: e.running,
        host_playing: e.host_playing,
        internal_play: e.internal_play,
        recording: e.recording,
        tempo: e.tempo,
        queued: e.queued_pattern,
        in_fill: e.in_fill,
        after_fill: e.after_fill,
        in_intro: e.in_intro,
        in_outro: e.in_outro,
        outro_req: e.outro_req,
        counting_in: e.counting_in,
        repeat_on: e.repeat_on,
        variation: e.variation(),
        last_tick: e.last_tick,
        hits: e.hits,
        status: e.status.take(),
        sample_ok: vec![],
    }
}

pub fn create(params: Arc<BeatPadParams>, engine: Shared, state: Arc<EguiState>) -> Option<Box<dyn Editor>> {
    create_egui_editor(
        state,
        UiState::default(),
        |ctx, _| style(ctx),
        move |ctx, setter, ui_state| {
            ctx.request_repaint();
            let mut v = view(&mut engine.lock());
            v.sample_ok = v.p.kit.iter().map(|i| i.sample.is_empty() || std::path::Path::new(&i.sample).exists()).collect();
            if !ui_state.kits_scanned {
                ui_state.saved_kits = sounds::saved_kits();
                ui_state.kits_scanned = true;
            }
            for i in 0..N_INST {
                if v.hits[i] != ui_state.last_hits[i] {
                    ui_state.last_hits[i] = v.hits[i];
                    ui_state.flash[i] = 8;
                } else {
                    ui_state.flash[i] = ui_state.flash[i].saturating_sub(1);
                }
            }
            if !ui_state.chain_focus {
                ui_state.chain_text = format_chain(&v.p.chain);
            }
            ui_state.kit_name = v.p.kit_name.clone();

            egui::TopBottomPanel::top("top").frame(frame(PANEL)).show(ctx, |ui| {
                top_bar(ui, &v, &engine, ui_state);
                ui.add_space(4.0);
                pattern_bar(ui, &v, &engine, &params, setter, ui_state);
                ui.add_space(4.0);
                perform_bar(ui, &v, &engine);
            });
            egui::SidePanel::right("sound").exact_width(300.0).frame(frame(PANEL)).show(ctx, |ui| {
                sound_panel(ui, &v, &engine);
                ui.add_space(10.0);
                pads(ui, &v, &engine, ui_state);
            });
            egui::TopBottomPanel::bottom("status").frame(frame(PANEL)).show(ctx, |ui| {
                let msg = v.status.clone().unwrap_or_else(|| {
                    "Left-click a step to add or remove it · right-click: soft / normal / accent · \
                     MPD218: bank A plays, B edits steps, C picks patterns"
                        .into()
                });
                ui.label(RichText::new(msg).small().weak());
            });
            egui::CentralPanel::default().frame(frame(BG)).show(ctx, |ui| grid(ui, &v, &engine));
        },
    )
}

fn style(ctx: &egui::Context) {
    let mut s = (*ctx.style()).clone();
    s.visuals = egui::Visuals::dark();
    s.visuals.panel_fill = PANEL;
    s.visuals.selection.bg_fill = ON;
    s.spacing.item_spacing = Vec2::new(6.0, 5.0);
    s.spacing.slider_width = 90.0;
    ctx.set_style(s);
}

fn frame(fill: Color32) -> egui::Frame {
    egui::Frame::new().fill(fill).inner_margin(egui::Margin::same(8))
}

fn toggle(ui: &mut egui::Ui, on: bool, text: &str, color: Color32) -> egui::Response {
    let b = egui::Button::new(RichText::new(text).color(if on { Color32::BLACK } else { Color32::LIGHT_GRAY }))
        .fill(if on { color } else { CELL });
    ui.add(b)
}

// ---------------------------------------------------------------- top bar
fn top_bar(ui: &mut egui::Ui, v: &View, engine: &Shared, st: &mut UiState) {
    ui.horizontal(|ui| {
        ui.label(RichText::new("OUROBOROS BEATPAD").size(18.0).strong().color(ON));
        ui.separator();

        // transport
        if v.host_playing {
            ui.label(RichText::new(format!("▶ Following Bitwig · {:.1} BPM", v.tempo)).color(GREEN));
        } else {
            let text = if v.internal_play { "■ Stop" } else { "▶ Play" };
            if toggle(ui, v.internal_play, text, GREEN).on_hover_text("Play BeatPad on its own while Bitwig is stopped").clicked() {
                engine.lock().toggle_play();
            }
            ui.label(RichText::new(format!("{:.1} BPM", v.tempo)).weak());
        }
        if toggle(ui, v.recording, "● Rec", MUTE).on_hover_text("Pads you play are written into the pattern").clicked() {
            engine.lock().toggle_record();
        }
        ui.separator();

        // kit
        ui.label("Kit");
        let mut chosen: Option<String> = None;
        egui::ComboBox::from_id_salt("kit").selected_text(&st.kit_name).width(140.0).show_ui(ui, |ui| {
            for k in sounds::BUILTIN_KITS {
                if ui.selectable_label(st.kit_name == k, k).clicked() {
                    chosen = Some(k.into());
                }
            }
            if !st.saved_kits.is_empty() {
                ui.separator();
                for (k, _) in &st.saved_kits {
                    if ui.selectable_label(&st.kit_name == k, k).clicked() {
                        chosen = Some(k.clone());
                    }
                }
            }
        });
        if let Some(name) = chosen {
            if let Some(kit) = sounds::load_kit(&name) {
                let snd = compute_sounds(&kit);
                engine.lock().set_kit(kit, name, snd);
            }
        }
        if ui.button("Save kit").on_hover_text("Saved kits are shared with the BeatPad app").clicked() {
            let kit = v.p.kit.clone();
            let name = if sounds::BUILTIN_KITS.contains(&v.p.kit_name.as_str()) {
                format!("{} (mine)", v.p.kit_name)
            } else {
                v.p.kit_name.clone()
            };
            let msg = match sounds::save_kit(&name, &kit) {
                Ok(_) => {
                    engine.lock().p.kit_name = name.clone();
                    format!("Kit saved as “{name}”")
                }
                Err(e) => format!("Couldn't save the kit: {e}"),
            };
            engine.lock().status = Some(msg);
            st.kits_scanned = false;
        }
        ui.separator();

        ui.separator();

        if ui.button("Open project…").on_hover_text("Open a project saved by the BeatPad app").clicked() {
            let eng = engine.clone();
            std::thread::spawn(move || {
                let Some(path) = rfd::FileDialog::new().add_filter("BeatPad project", &["json", "beatpad"]).pick_file() else { return };
                let res = std::fs::read_to_string(&path).map_err(|e| e.to_string()).and_then(|t| Project::from_json(&t));
                match res {
                    Ok(p) => {
                        let snd = compute_sounds(&p.kit);
                        let mut e = eng.lock();
                        e.set_project(p, snd);
                        e.status = Some(format!("Opened {}", path.display()));
                    }
                    Err(err) => eng.lock().status = Some(format!("Couldn't open that project: {err}")),
                }
            });
        }
        if ui.button("Save project…").clicked() {
            let text = v.p.to_json();
            let eng = engine.clone();
            std::thread::spawn(move || {
                let Some(path) = rfd::FileDialog::new().add_filter("BeatPad project", &["json"]).set_file_name("beat.json").save_file() else { return };
                let msg = match std::fs::write(&path, text) {
                    Ok(_) => format!("Saved {}", path.display()),
                    Err(e) => format!("Couldn't save: {e}"),
                };
                eng.lock().status = Some(msg);
            });
        }
    });
}

// ------------------------------------------------------------ pattern bar
fn pattern_bar(ui: &mut egui::Ui, v: &View, engine: &Shared, params: &Arc<BeatPadParams>, setter: &ParamSetter, st: &mut UiState) {
    ui.horizontal(|ui| {
        for (b, name) in BANK_NAMES.iter().enumerate() {
            if toggle(ui, v.bank == b, &name.to_string(), ACCENT).on_hover_text("Pattern bank").clicked() {
                engine.lock().bank = b;
            }
        }
        ui.add_space(6.0);
        for k in 0..BANK_SIZE {
            let n = v.bank * BANK_SIZE + k;
            let cur = n == v.p.current;
            let queued = v.queued == Some(n);
            let empty = v.p.patterns[n].is_empty();
            let mut txt = RichText::new(format!("{}", k + 1)).monospace();
            txt = if cur { txt.color(Color32::BLACK) } else if empty { txt.weak() } else { txt.color(Color32::WHITE) };
            let fill = if cur { if v.in_fill { ACCENT } else { ON } } else if queued { Color32::from_rgb(0x1f, 0x5f, 0x80) } else { CELL };
            let r = ui.add(egui::Button::new(txt).fill(fill).min_size(Vec2::new(26.0, 22.0)))
                .on_hover_text(format!("{} · or automate the Pattern parameter in Bitwig", pattern_label(n)));
            if r.clicked() {
                engine.lock().queue_pattern(n);
            }
        }
        ui.separator();
        let pat = &v.p.patterns[v.p.current];
        ui.label(RichText::new(pattern_label(v.p.current)).strong());
        let mut len = pat.length;
        egui::ComboBox::from_id_salt("len").selected_text(format!("{len} steps")).width(80.0).show_ui(ui, |ui| {
            for l in [8, 12, 16, 24, 32, 48, 64] {
                ui.selectable_value(&mut len, l, format!("{l} steps"));
            }
        });
        if len != pat.length {
            let mut e = engine.lock();
            e.pattern_mut().length = len;
            e.page = e.page.min((len - 1) / 16);
        }
        let pages = pat.length.div_ceil(16);
        if pages > 1 {
            for pg in 0..pages {
                if toggle(ui, v.page == pg, &format!("{}–{}", pg * 16 + 1, pg * 16 + 16), ON).clicked() {
                    engine.lock().page = pg;
                }
            }
        }
        if ui.button("Copy").clicked() {
            engine.lock().copy();
        }
        if ui.button("Paste").clicked() {
            engine.lock().paste();
        }
        if ui.button("Double").on_hover_text("Twice as long, repeating what's there").clicked() {
            engine.lock().pattern_mut().double();
        }
        if ui.button("Clear").on_hover_text("Clear the whole pattern").clicked() {
            engine.lock().pattern_mut().clear();
        }
    });
    ui.horizontal(|ui| {
        let pat = &v.p.patterns[v.p.current];
        ui.label("Fill");
        let mut fill = pat.fill;
        let ftxt = if fill < 0 { "none".to_string() } else { pattern_label(fill as usize) };
        egui::ComboBox::from_id_salt("fill").selected_text(ftxt).width(60.0).show_ui(ui, |ui| {
            ui.selectable_value(&mut fill, -1, "none");
            for n in 0..N_PATTERNS {
                if n != v.p.current {
                    ui.selectable_value(&mut fill, n as i32, pattern_label(n));
                }
            }
        });
        if fill != pat.fill {
            engine.lock().pattern_mut().fill = fill;
        }
        if toggle(ui, false, "Fill now", ACCENT).on_hover_text("Play the fill from the next bar").clicked() {
            let mut e = engine.lock();
            e.fill_press();
            e.fill_release();
        }
        ui.separator();
        let mut song = v.p.song_mode;
        if ui.checkbox(&mut song, "Song mode").changed() {
            engine.lock().p.song_mode = song;
        }
        ui.label("Chain");
        let r = ui.add(egui::TextEdit::singleline(&mut st.chain_text).desired_width(170.0).hint_text("e.g. A1 A1 A2 B1"));
        st.chain_focus = r.has_focus();
        if r.changed() {
            engine.lock().p.chain = parse_chain(&st.chain_text);
        }
        ui.separator();
        let mut swing = v.p.swing * 200.0;
        ui.label("Swing");
        if ui.add(egui::Slider::new(&mut swing, 0.0..=100.0).show_value(true).suffix(" %").fixed_decimals(0)).changed() {
            engine.lock().p.swing = swing / 200.0;
        }
        let mut acc = v.p.accent_amount * 100.0;
        ui.label("Accent");
        if ui.add(egui::Slider::new(&mut acc, 0.0..=100.0).suffix(" %").fixed_decimals(0)).changed() {
            engine.lock().p.accent_amount = acc / 100.0;
        }
        ui.label("Master");
        ui.add(widgets::ParamSlider::for_param(&params.master, setter).with_width(100.0));
    });
}

fn pattern_combo(ui: &mut egui::Ui, id: &str, val: i32, none: &str, skip: Option<usize>) -> i32 {
    let mut x = val;
    let txt = if x < 0 { none.to_string() } else { pattern_label(x as usize) };
    egui::ComboBox::from_id_salt(id).selected_text(txt).width(60.0).show_ui(ui, |ui| {
        ui.selectable_value(&mut x, -1, none);
        for n in 0..N_PATTERNS {
            if Some(n) != skip {
                ui.selectable_value(&mut x, n as i32, pattern_label(n));
            }
        }
    });
    x
}

/// SR-16 and MPC style playing: modes, A/B, intro/outro, count-in, note
/// repeat and 16 Levels.
fn perform_bar(ui: &mut egui::Ui, v: &View, engine: &Shared) {
    ui.horizontal(|ui| {
        let perform = v.p.mode == "perform";
        if toggle(ui, perform, if perform { "Perform" } else { "Compose" }, ACCENT)
            .on_hover_text("Compose: pads play sounds. Perform: pads pick patterns 1–16 of the bank (at the bar end).")
            .clicked()
        {
            engine.lock().p.mode = if perform { "compose".into() } else { "perform".into() };
        }
        ui.separator();
        let ab = if v.variation.is_empty() { "A/B".to_string() } else { format!("A/B · {}", v.variation) };
        if ui.button(ab).on_hover_text("Switch to this pattern's other variation, through its fill").clicked() {
            engine.lock().switch_variation();
        }
        let cur = if v.in_fill { None } else { Some(v.p.current) };
        if let Some(c) = cur {
            let pair = pattern_combo(ui, "pair", v.p.patterns[c].pair, "No B", Some(c));
            if pair != v.p.patterns[c].pair {
                let mut e = engine.lock();
                let old = e.p.patterns[c].pair;
                if old >= 0 && e.p.patterns[old as usize].pair == c as i32 {
                    e.p.patterns[old as usize].pair = -1;
                }
                e.p.patterns[c].pair = pair;
                if pair >= 0 {
                    let other = e.p.patterns[pair as usize].pair;
                    if other >= 0 && other != c as i32 {
                        e.p.patterns[other as usize].pair = -1;
                    }
                    e.p.patterns[pair as usize].pair = c as i32;
                }
            }
            if ui.button("Make B").on_hover_text("Copy this pattern into the next empty slot as its B variation").clicked() {
                let mut e = engine.lock();
                e.status = Some(match e.p.make_variation(c) {
                    Some(b) => format!("{} is the B variation of {}", pattern_label(b), pattern_label(c)),
                    None => "No empty pattern slot left".into(),
                });
            }
        }
        ui.separator();
        ui.label("Intro");
        let intro = pattern_combo(ui, "intro", v.p.intro, "none", None);
        ui.label("Outro");
        let outro = pattern_combo(ui, "outro", v.p.outro, "none", None);
        if intro != v.p.intro || outro != v.p.outro {
            let mut e = engine.lock();
            e.p.intro = intro;
            e.p.outro = outro;
        }
        let (mut ci, mut cl) = (v.p.count_in, v.p.click);
        if ui.checkbox(&mut ci, "Count-in").on_hover_text("A bar of clicks before recording from stop (when Bitwig isn't playing)").changed() {
            engine.lock().p.count_in = ci;
        }
        if ui.checkbox(&mut cl, "Click").on_hover_text("A metronome while recording").changed() {
            engine.lock().p.click = cl;
        }
        ui.separator();
        if toggle(ui, v.repeat_on, "Note repeat", ACCENT).on_hover_text("Held pads repeat in time (MPC style)").clicked() {
            engine.lock().toggle_repeat();
        }
        let mut rate = v.p.repeat_rate.clone();
        egui::ComboBox::from_id_salt("rate").selected_text(&rate).width(60.0).show_ui(ui, |ui| {
            for (r, _) in REPEAT_RATES {
                ui.selectable_value(&mut rate, r.to_string(), r);
            }
        });
        if rate != v.p.repeat_rate {
            engine.lock().p.repeat_rate = rate;
        }
        ui.label("16 Levels");
        let mut lv = v.p.levels.clone();
        egui::ComboBox::from_id_salt("levels").selected_text(&lv).width(70.0).show_ui(ui, |ui| {
            for l in LEVELS {
                ui.selectable_value(&mut lv, l.to_string(), l);
            }
        });
        if lv != v.p.levels {
            engine.lock().p.levels = lv;
        }
        let state = if v.counting_in { "count-in" } else if v.in_intro { "intro" } else if v.in_outro { "outro" }
            else if v.outro_req { "outro next" } else if v.in_fill && v.after_fill.is_some() { "fill, then B/A" } else { "" };
        if !state.is_empty() {
            ui.label(RichText::new(state).color(ACCENT));
        }
    });
}

// ------------------------------------------------------------------- grid
fn grid(ui: &mut egui::Ui, v: &View, engine: &Shared) {
    let pat = &v.p.patterns[v.p.current];
    let base = v.page * 16;
    let name_w = 116.0;
    let gap = 4.0;
    ui.spacing_mut().item_spacing = Vec2::new(gap, gap);
    let ms_w = 2.0 * 20.0 + 2.0 * gap;
    let avail = ui.available_width() - name_w - ms_w - gap;
    let cell = (avail / 16.0 - gap).floor().clamp(14.0, 44.0);
    let row_h = ((ui.available_height() - 6.0) / 17.0 - gap).floor().clamp(14.0, 30.0);

    // step numbers + accent row
    ui.horizontal(|ui| {
        ui.add_sized([name_w + ms_w + gap, row_h], egui::Label::new(RichText::new("Accent").color(ACCENT)));
        for k in 0..16 {
            let s = base + k;
            let (rect, resp) = ui.allocate_exact_size(Vec2::new(cell, row_h), Sense::click());
            let on = s < MAX_STEPS && pat.accent[s];
            let fill = if s >= pat.length { OFF_TRACK } else if on { ACCENT } else { CELL };
            ui.painter().rect_filled(rect.shrink2(Vec2::new(0.0, row_h * 0.25)), CornerRadius::same(3), fill);
            ui.painter().text(rect.center_top(), egui::Align2::CENTER_TOP, format!("{}", s + 1),
                egui::FontId::monospace(9.0), Color32::GRAY);
            if resp.clicked() && s < pat.length {
                let mut e = engine.lock();
                let p = e.pattern_mut();
                p.accent[s] = !p.accent[s];
            }
        }
    });

    for i in 0..N_INST {
        let inst = &v.p.kit[i];
        let len = pat.length_of(i);
        let play_s = if v.playing { Some(v.last_tick % len) } else { None };
        ui.horizontal(|ui| {
            let sel = v.selected == i;
            let mut name = RichText::new(format!("{:>2} {}", i + 1, inst.name));
            if sel {
                name = name.color(Color32::BLACK).strong();
            }
            if !v.sample_ok.get(i).copied().unwrap_or(true) {
                name = name.italics();
            }
            if ui.add_sized([name_w, row_h], egui::Button::new(name).fill(if sel { ON } else { CELL })).clicked() {
                engine.lock().selected = i;
            }
            if ui.add_sized([20.0, row_h], egui::Button::new(RichText::new("M").color(if inst.mute { Color32::BLACK } else { Color32::LIGHT_GRAY })).fill(if inst.mute { MUTE } else { CELL })).clicked() {
                let mut e = engine.lock();
                e.p.kit[i].mute = !e.p.kit[i].mute;
            }
            if ui.add_sized([20.0, row_h], egui::Button::new(RichText::new("S").color(if inst.solo { Color32::BLACK } else { Color32::LIGHT_GRAY })).fill(if inst.solo { SOLO } else { CELL })).clicked() {
                let mut e = engine.lock();
                e.p.kit[i].solo = !e.p.kit[i].solo;
            }
            for k in 0..16 {
                let s = base + k;
                let (rect, resp) = ui.allocate_exact_size(Vec2::new(cell, row_h), Sense::click());
                let vel = if s < MAX_STEPS { pat.steps[i][s] } else { 0 };
                let inside = s < len;
                let mut fill = if !inside {
                    OFF_TRACK
                } else if vel > 0 {
                    let t = vel as f32 / 127.0;
                    let c = if vel >= ACCENT_VEL { ACCENT } else { ON };
                    Color32::from_rgb(
                        (CELL.r() as f32 + (c.r() as f32 - CELL.r() as f32) * (0.35 + 0.65 * t)) as u8,
                        (CELL.g() as f32 + (c.g() as f32 - CELL.g() as f32) * (0.35 + 0.65 * t)) as u8,
                        (CELL.b() as f32 + (c.b() as f32 - CELL.b() as f32) * (0.35 + 0.65 * t)) as u8,
                    )
                } else if s % 4 == 0 {
                    CELL_BEAT
                } else {
                    CELL
                };
                if play_s == Some(s) && inside {
                    fill = if vel > 0 { PLAYHEAD } else { Color32::from_rgb(0x5a, 0x60, 0x6e) };
                }
                ui.painter().rect_filled(rect, CornerRadius::same(3), fill);
                if pat.locks.contains_key(&(i, s)) && vel > 0 {
                    ui.painter().circle_filled(rect.right_top() + Vec2::new(-4.0, 4.0), 2.5, Color32::WHITE);
                }
                if !inside {
                    continue;
                }
                if resp.clicked() {
                    let mut e = engine.lock();
                    e.selected = i;
                    e.toggle_step(i, s, DEFAULT_VEL);
                }
                if resp.secondary_clicked() {
                    let nv = match vel {
                        0 => SOFT_VEL,
                        v if v < 90 => DEFAULT_VEL,
                        v if v < ACCENT_VEL => ACCENT_VEL,
                        _ => 0,
                    };
                    engine.lock().pattern_mut().set_step(i, s, nv);
                }
                resp.on_hover_text(format!("{} · step {}{}", inst.name, s + 1,
                    if vel > 0 { format!(" · velocity {vel}") } else { String::new() }));
            }
        });
    }
}

// ------------------------------------------------------------ sound panel
fn sound_panel(ui: &mut egui::Ui, v: &View, engine: &Shared) {
    let i = v.selected;
    let inst = v.p.kit[i].clone();
    ui.label(RichText::new(format!("Pad {} · {}", i + 1, inst.name)).size(16.0).strong());
    let mut changed = inst.clone();
    egui::Grid::new("snd").num_columns(2).spacing([8.0, 6.0]).show(ui, |ui| {
        ui.label("Name");
        ui.add(egui::TextEdit::singleline(&mut changed.name).desired_width(170.0));
        ui.end_row();
        ui.label("Level");
        ui.add(egui::Slider::new(&mut changed.level, 0.0..=1.5).fixed_decimals(2));
        ui.end_row();
        ui.label("Tune");
        ui.add(egui::Slider::new(&mut changed.tune, -12.0..=12.0).step_by(0.5).suffix(" st"));
        ui.end_row();
        ui.label("Decay");
        ui.add(egui::Slider::new(&mut changed.decay, 0.1..=1.0).fixed_decimals(2));
        ui.end_row();
        ui.label("Pan");
        ui.add(egui::Slider::new(&mut changed.pan, -1.0..=1.0).fixed_decimals(2));
        ui.end_row();
        ui.label("Choke group");
        ui.add(egui::DragValue::new(&mut changed.choke).range(0..=8))
            .on_hover_text("Sounds in the same group cut each other off (0 = none)");
        ui.end_row();
        ui.label("MIDI out note");
        ui.add(egui::DragValue::new(&mut changed.midi_note).range(0..=127));
        ui.end_row();
        let pat = &v.p.patterns[v.p.current];
        let mut tl = pat.track_len[i];
        ui.label("Track length");
        ui.add(egui::DragValue::new(&mut tl).range(0..=MAX_STEPS as u8).custom_formatter(|n, _| {
            if n == 0.0 { "pattern".into() } else { format!("{n} steps") }
        })).on_hover_text("Loop this sound at its own length (0 = same as the pattern)");
        ui.end_row();
        if tl != pat.track_len[i] {
            engine.lock().pattern_mut().track_len[i] = tl;
        }
        ui.label("");
        ui.checkbox(&mut changed.dynamic, "Dynamic articulation")
            .on_hover_text("Softer hits sound darker, like the Alesis SR-16");
        ui.end_row();
    });
    if changed != inst {
        let mut e = engine.lock();
        let k = &mut e.p.kit[i];
        k.name = changed.name;
        k.level = changed.level;
        k.tune = changed.tune;
        k.decay = changed.decay;
        k.pan = changed.pan;
        k.choke = changed.choke;
        k.midi_note = changed.midi_note;
        if k.dynamic != changed.dynamic {
            k.dynamic = changed.dynamic;
            e.refresh_layers(i);
        }
    }
    ui.add_space(4.0);
    let src = if !inst.sample.is_empty() {
        let f = std::path::Path::new(&inst.sample).file_name().map(|s| s.to_string_lossy().into_owned()).unwrap_or_default();
        if v.sample_ok[i] { format!("Sample: {f}") } else { format!("Missing sample: {f}") }
    } else {
        "Built-in sound".to_string()
    };
    ui.label(RichText::new(src).weak());
    ui.horizontal(|ui| {
        if ui.button("Load WAV…").clicked() {
            let eng = engine.clone();
            std::thread::spawn(move || {
                let Some(path) = rfd::FileDialog::new().add_filter("WAV", &["wav", "WAV"]).pick_file() else { return };
                match sounds::load_wav(&path) {
                    Ok(x) => {
                        let mut e = eng.lock();
                        e.p.kit[i].sample = path.to_string_lossy().into_owned();
                        if let Some(stem) = path.file_stem() {
                            e.p.kit[i].name = stem.to_string_lossy().chars().take(20).collect();
                        }
                        e.set_sound(i, Arc::new(x));
                    }
                    Err(err) => eng.lock().status = Some(format!("Couldn't load that WAV: {err}")),
                }
            });
        }
        if !inst.sample.is_empty() && ui.button("Use built-in").clicked() {
            let mut e = engine.lock();
            e.p.kit[i].sample.clear();
            let voice = e.p.kit[i].voice.clone();
            e.set_sound(i, sounds::builtin(i, &voice));
        }
        if ui.button("Clear row").on_hover_text("Remove this sound from the pattern").clicked() {
            engine.lock().pattern_mut().clear_track(i);
        }
    });
    ui.horizontal(|ui| {
        ui.label("Chop");
        for (label, transient, tip) in [("at hits", true, "Cut a loop into up to 16 slices at its hits, from this pad on"),
                                        ("evenly", false, "Cut a loop into 16 equal slices, from this pad on")] {
            if ui.button(label).on_hover_text(tip).clicked() {
                let eng = engine.clone();
                std::thread::spawn(move || chop_onto_pads(eng, i, transient));
            }
        }
    });
}

/// Ask for a WAV, chop it and put the slices on pads `first`, `first`+1, …
fn chop_onto_pads(engine: Shared, first: usize, transient: bool) {
    let Some(path) = rfd::FileDialog::new().add_filter("WAV", &["wav", "WAV"]).pick_file() else { return };
    let x = match sounds::load_wav(&path) {
        Ok(x) => x,
        Err(err) => {
            engine.lock().status = Some(format!("Couldn't load that WAV: {err}"));
            return;
        }
    };
    let name = path.file_name().map(|s| s.to_string_lossy().into_owned()).unwrap_or_default();
    let files = match sounds::chop::chop_to_files(&x, &name, &sounds::data_dir().join("chops"), N_INST - first, transient) {
        Ok(f) => f,
        Err(err) => {
            engine.lock().status = Some(format!("Couldn't save the slices: {err}"));
            return;
        }
    };
    let loaded: Vec<_> = files.iter().map(|f| sounds::load_wav(f).map(Arc::new)).collect();
    let mut e = engine.lock();
    let mut n = 0;
    for (k, (f, s)) in files.iter().zip(loaded).enumerate() {
        let (i, Ok(s)) = (first + k, s) else { continue };
        if i >= N_INST {
            break;
        }
        let inst = &mut e.p.kit[i];
        inst.sample = f.to_string_lossy().into_owned();
        inst.name = f.file_stem().map(|s| s.to_string_lossy().into_owned()).unwrap_or_default();
        inst.tune = 0.0;
        inst.decay = 1.0;
        inst.choke = 0;
        inst.dynamic = false;
        e.set_sound(i, s);
        n += 1;
    }
    e.status = Some(format!("{n} slices on pads {}–{}", first + 1, first + n));
}

// ------------------------------------------------------------------- pads
fn pad_label(v: &View, i: usize) -> String {
    if v.p.mode == "perform" {
        return pattern_label(v.bank * BANK_SIZE + i);
    }
    match v.p.levels.as_str() {
        "velocity" => format!("vel {}", 8 * (i + 1) - 1),
        "tune" => format!("{:+} st", i as i32 - 8),
        _ => v.p.kit[i].name.chars().take(10).collect(),
    }
}

fn pads(ui: &mut egui::Ui, v: &View, engine: &Shared, st: &mut UiState) {
    ui.label(RichText::new("Pads").strong());
    let size = ((ui.available_width() - 18.0) / 4.0).min(64.0);
    if let Some(d) = st.pad_down {
        if !ui.input(|i| i.pointer.primary_down()) {
            engine.lock().pad_off(d);
            st.pad_down = None;
        }
    }
    // MPD218 layout: pad 1 bottom-left, pad 16 top-right
    for row in (0..4).rev() {
        ui.horizontal(|ui| {
            for col in 0..4 {
                let i = row * 4 + col;
                let (rect, resp) = ui.allocate_exact_size(Vec2::splat(size), Sense::click_and_drag());
                let f = st.flash[i] as f32 / 8.0;
                let base = if v.selected == i { Color32::from_rgb(0x2a, 0x55, 0x70) } else { CELL };
                let fill = Color32::from_rgb(
                    (base.r() as f32 + (255.0 - base.r() as f32) * f * 0.7) as u8,
                    (base.g() as f32 + (200.0 - base.g() as f32) * f * 0.7) as u8,
                    (base.b() as f32 + (90.0 - base.b() as f32) * f * 0.7) as u8,
                );
                ui.painter().rect(rect, CornerRadius::same(6), fill,
                    Stroke::new(1.0_f32, if v.selected == i { ON } else { Color32::from_gray(70) }),
                    egui::StrokeKind::Inside);
                ui.painter().text(rect.left_top() + Vec2::new(5.0, 4.0), egui::Align2::LEFT_TOP,
                    format!("{}", i + 1), egui::FontId::monospace(10.0), Color32::GRAY);
                ui.painter().text(rect.center_bottom() - Vec2::new(0.0, 6.0), egui::Align2::CENTER_BOTTOM,
                    pad_label(v, i), egui::FontId::proportional(10.0), Color32::LIGHT_GRAY);
                if resp.is_pointer_button_down_on() && st.pad_down.is_none() {
                    st.pad_down = Some(i);
                    engine.lock().pad(i, 110, 0, None);
                }
            }
        });
    }
}
