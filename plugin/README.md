# BeatPad plugin (CLAP and VST3)

BeatPad as an instrument plugin for **Bitwig Studio** and other Linux DAWs. It's
the same drum machine as the app: the same sounds and kits, 64 patterns with
fills, step settings and per-sound lengths, and the same MPD218 pad layout. It
also opens and saves the app's project files, and the two share saved kits.

![BeatPad plugin](../docs/plugin-screenshot.png)

## Install

On Fedora, from the same Copr as the app (updates come with `dnf upgrade`):

```
sudo dnf copr enable anotherwildo/apps
sudo dnf install beatpad-plugin
```

That installs `/usr/lib/clap/BeatPad.clap` and `/usr/lib/vst3/BeatPad.vst3`.
If you installed it with `install.sh` before, run `./uninstall.sh` so Bitwig
doesn't list it twice.

From a release zip, unzip it and run `./install.sh`. From the source, run
`plugin/install.sh`, which builds it first (needs Rust: `sudo dnf install cargo`).

This puts `BeatPad.clap` in `~/.clap` and `BeatPad.vst3` in `~/.vst3`.
Bitwig looks in both, so restart Bitwig (or rescan plug-ins) and BeatPad
shows up with the other instruments. Use the CLAP version in Bitwig, and the VST3
in DAWs that don't support CLAP.

## In Bitwig

1. Add **BeatPad** to an instrument track.
2. Point the track's input at your MPD218 (or *All ins*) and arm or select it.
3. Press play in Bitwig. BeatPad follows Bitwig's tempo and position, so step 1
   is always on the bar line, and loops and jumps land in the right place.

Things that work differently from the app:

- **Tempo** comes from Bitwig, so the MPD218's tempo knob does nothing here,
  and there's no tap tempo.
- **Volume** is the plugin's **Master** parameter.
- **Switching patterns from the arrangement:** automate the **Pattern**
  parameter (A1–D16). It changes at the end of the bar, like the pads do.
  Song mode and the chain still work, counted from the start of the song.
- **Play / Stop** (bank C pad 13, or the button) runs BeatPad on its own
  while Bitwig is stopped. When Bitwig plays, it follows Bitwig.
- **Notes from Bitwig clips** play the sounds too: notes 36–51 are pads 1–16,
  so you can also program beats in Bitwig's piano roll.
- **MIDI out:** every hit is also sent as a MIDI note (each sound's *MIDI out
  note*, on the project's MIDI channel, 10 by default), so you can record or
  re-route it with a Note Receiver.
- **Your project is saved in the Bitwig project.** Use *Open project…* and
  *Save project…* to move beats between the plugin and the app.
- Steps with step settings (probability, ratchets, flams, tuning, decay) play
  as set; edit those settings in the app for now. A dot marks them.
- **A/B variations, Perform mode, note repeat, 16 Levels, dynamic
  articulation, the SR-16 style kit and sample chopping** all work as in the
  app. Note repeat stays in time with Bitwig.
- **Intro, outro and count-in** apply when BeatPad plays on its own (Bitwig
  stopped). When Bitwig plays, Bitwig decides where the song starts and ends;
  put the intro and outro patterns in the arrangement with the Pattern
  parameter instead.

## The MPD218

The same as the app (factory preset 1): bank A plays the pads, bank B edits
steps of the selected sound, bank C picks patterns (12 per bank), with 13
play/stop, 14 record, 15 fill and 16 shift (Shift + 13 A/B, 14 note repeat,
15 16 Levels). Knobs 2–5 set swing and the selected sound's level, tune and
decay.

## Building

```
cd plugin
cargo test --lib                              # engine tests
cargo xtask bundle beatpad_plugin --release   # → target/bundled/
```

The built-in sounds are rendered from the app's own synthesis code into
`beatpad-core/assets/voices.bin.gz` (`python3 assets/dump_voices.py .. beatpad-core/assets/voices.bin`,
then gzip it), so the plugin plays exactly the same sounds.

It's written in Rust with [nih-plug](https://github.com/robbert-vdh/nih-plug)
and egui.
