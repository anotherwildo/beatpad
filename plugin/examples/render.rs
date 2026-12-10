//! Render a BeatPad project the way a host would play it (for testing):
//! render <project.json> <bpm> <seconds> <out.f32>
use beatpad_plugin::engine::{compute_sounds, Engine};
use beatpad_plugin::model::Project;
fn main() {
    let a: Vec<String> = std::env::args().collect();
    let p = Project::from_json(&std::fs::read_to_string(&a[1]).unwrap()).unwrap();
    let bpm: f64 = a[2].parse().unwrap();
    let secs: f64 = a[3].parse().unwrap();
    let snd = compute_sounds(&p.kit);
    let mut e = Engine::new(p.clone());
    e.set_project(p, snd);
    e.set_sample_rate(48000.0);
    let block = 512;
    let (mut l, mut r) = (vec![0f32; block], vec![0f32; block]);
    let mut out = Vec::new();
    let bps = bpm / 60.0 / 48000.0;
    let total = (secs * 48000.0) as usize;
    let mut pos = 0;
    while pos < total {
        e.process(&mut l, &mut r, (true, Some(pos as f64 * bps), bpm), 0.8);
        e.take_midi(block, |_, _| {});
        for j in 0..block { out.extend_from_slice(&l[j].to_le_bytes()); out.extend_from_slice(&r[j].to_le_bytes()); }
        pos += block;
    }
    std::fs::write(&a[4], out).unwrap();
}
