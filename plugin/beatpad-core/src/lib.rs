//! BeatPad's drum engine, model and sounds, with no plugin or UI code, so the
//! BeatPad plugin, Ouroboros's rhythm guide and Ouroboros Studio's drum room
//! all play the same engine. Projects use the same `beatpad-2` JSON as the app.
pub mod engine;
pub mod model;
pub mod sounds;
