# BeatPad

A 16-step drum machine for the **Akai MPD218** on Linux. It's built with Qt
for Fedora with KDE Plasma and works on any Linux desktop.

![BeatPad](docs/screenshot.png)

## What it does

- **16 built-in sounds:** kick, snare, clap, rim, hats, toms, crash, ride,
  cowbell, clave, shaker and congas. They're made by the app itself, so
  nothing extra needs downloading.
- **Your own samples:** load a WAV onto any pad.
- **Shape each sound:** level, tune (±12 semitones), decay and pan for every
  sound. The closed hat cuts off the open hat, and you can set your own
  choke groups.
- **Patterns:** 16 patterns of 16, 32, 48 or 64 steps. Each step can be
  soft, normal or accented.
- **Swing and tempo:** swing from straight up to a heavy shuffle, with tap
  tempo.
- **Pattern switching:** a new pattern takes over at the end of the bar,
  like on a hardware drum machine.
- **Song mode:** chain patterns, for example `1 1 2 3`.
- **Live recording:** play the pads while it runs, and the hits snap to the
  nearest step.
- **WAV export** of a pattern or a whole song.
- **MIDI out:** sends every hit as a General MIDI drum note, so BeatPad can
  also play other drum machines or a DAW. Connect it with MIDI Bridge.
- **Autosave:** your work is saved every 30 seconds and when you quit.
- Dark, light or follow-system theme.

## The MPD218

Switch banks with the MPD218's **Pad Bank** button. This works with the
factory preset 1.

| Bank | Pads |
|---|---|
| **A: play** | Each pad plays its sound (pad 1 is bottom-left). The last pad you hit is the selected sound. |
| **B: step edit** | Pads 1–16 are steps 1–16 for the selected sound. Hit one to add or remove that step. |
| **C: patterns** | Pads 1–12 pick a pattern. 13 play/stop · 14 record · 15 clear the selected sound · 16 tap tempo. |

The knobs control the selected sound and the overall settings:

- K1 tempo
- K2 swing
- K3 level of the selected sound
- K4 tune of the selected sound
- K5 decay of the selected sound
- K6 master volume

If you've changed the MPD218's presets with Akai Configurator, set the notes
and CCs in **Settings → MPD218 & MIDI**.

## On screen

- Click a step to add or remove it.
- **Shift-click** a step for an accent.
- **Right-click** a step to cycle soft, normal and accent.
- Click a sound's name to select it and hear it.
- **M** mutes a sound and **S** solos it.
- **Space** plays and stops, **R** records and **T** taps the tempo.

## Install (Fedora)

```bash
./install.sh
```

The script installs PySide6, numpy and PortAudio with `dnf` and adds
**BeatPad** to your applications menu. To remove it, run `./uninstall.sh`.

To run it from the source folder without installing:

```bash
sudo dnf install python3-pyside6 python3-numpy portaudio
pip install --user alsa-midi sounddevice
python3 -m beatpad
```

Sound goes through PipeWire, with about 5–10 ms of latency.

## Development

```bash
pip install pytest && python3 -m pytest
```

- `beatpad/engine.py`: the sequencer and mixer, timed to the sample in the
  audio callback
- `beatpad/sounds.py`: the built-in sounds and WAV loading
- `beatpad/controller.py`: what the MPD218's pads and knobs do
- `beatpad/gui.py`: the interface

## License

MIT
