//! Runs the plugin on its own (for development and screenshots):
//! cargo run --release --features standalone -- --backend dummy
use beatpad_plugin::BeatPad;
use nih_plug::prelude::*;

fn main() {
    nih_export_standalone::<BeatPad>();
}
