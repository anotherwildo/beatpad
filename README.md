# Ouroboros BeatPad

A drum machine for MIDI pads such as the **Akai MPD218**, for Linux, macOS and
Windows. It's built with Qt.

![BeatPad](docs/screenshot.png)

## What it does

### Sounds

- **Six built-in kits**, picked from the **Kit** menu:
  - **BeatPad**: kick, snare, clap, rim, hats, toms, crash, ride, cowbell,
    clave, shaker and congas.
  - **TR-808 style**: booming kick, snappy snare, clap, the six-oscillator
    hats and cymbal, cowbell, clave, maracas and congas.
  - **TR-909 style**: punchy swept kick, noisy snare and clap, and gritty
    6-bit-style hats, crash and ride.
  - **CR-78 style**: soft kick and snare, guiro, bongos, metal beat,
    tambourine and the rest of the 70s preset-rhythm sound.
  - **LinnDrum style**: acoustic drums with the 8-bit, 28 kHz grain of an
    early sampling drum machine.
  - **SR-16 style**: late-80s 16-bit acoustic drums in a live room, with the
    big gated-reverb "ambient" snare, sidestick, tambourine and congas. Every
    sound has **dynamic articulation**.
- **Modeled the way the originals worked.** The machine kits aren't samples:
  each sound is built the way the original circuit made it. The 808's drums
  are resonators "pinged" by a pulse, and its hats come from six square-wave
  oscillators. The app makes them itself, so nothing needs downloading.
- **Your own kits:** set up the sounds how you like, then use
  **Kit → Save kit as…**. Saved kits keep each sound's sample, tuning, decay,
  pan, choke group and MIDI note.
- **Your own samples:** load a WAV onto any pad.
- **Shape each sound:** level, tune (±12 semitones), decay and pan for every
  sound. The closed hat cuts off the open hat, and you can set your own
  choke groups.
- **Dynamic articulation** (like the Alesis SR-16): turn it on for any sound
  and softer hits sound darker as well as quieter, like a real drum.
- **Sample chopping** (like an MPC): **Chop a sample onto pads…** cuts a loop
  into up to 16 slices, at its hits or into equal lengths, and puts one slice
  on each pad. The slices are saved in BeatPad's folder
  (`~/.local/share/beatpad/chops`), so the project keeps them.

### Patterns

- **64 patterns** in four banks, **A–D**, of 16 each. Each pattern can be
  16, 32, 48 or 64 steps, and each step can be soft, normal or accented.
- **Pattern tools:** copy, paste, clear, double the length, and move every
  step earlier or later.
- **Fills:** give any pattern a fill pattern. Hold **Fill** (or the **F**
  key, or pad 15 in Bank C) and the fill plays from the next bar until you
  let go. Tap it for a one-bar fill. **Make fill** copies the pattern into a
  free slot as a starting point.
- **Pattern switching:** a new pattern takes over at the end of the bar,
  like on a hardware drum machine.
- **Song mode:** chain patterns, for example `A1 A1 A2 B1`.
- **A and B variations** (like the SR-16): **Make B** copies a pattern into a
  free slot as its B variation. **A/B** (or **B**, or Shift + pad 13) plays
  the pattern's fill and then carries on with the other variation.
- **Intro and outro:** pick a pattern to play once when you press Play, and
  one to end on: Stop plays the outro to the end of its bar (press Stop again
  to stop at once).

### Playing live

- **Perform and Compose modes** (like the SR-16): in **Perform** mode the
  pads pick patterns 1–16 of the bank, switching at the end of the bar, so
  you can play a whole song live. **Compose** mode is the normal one, where
  the pads play sounds.
- **Note repeat** (like an MPC): hold a pad and it repeats in time, at 1/8,
  1/16 or 1/32, straight or triplet. While recording, the repeats are written
  in too.
- **16 Levels** (like an MPC): the 16 pads play the selected sound at 16
  velocities, or at 16 pitches from −8 to +7 semitones.
- **Count-in and click:** recording from stop starts with a bar of clicks,
  and a click plays while you record. Turn either off on screen.
- Click the pads on screen to play them too (hold for note repeat).

### The sequencer

- **Accent row**, like on an 808 or 909: steps marked there play louder on
  every sound. Set how much louder with the **Accent** slider.
- **Per-step settings:** Ctrl-click a step to set its
  - **chance**: how often it plays, for beats that change as they go
  - **ratchet**: 2, 3 or 4 quick hits inside the step, for rolls
  - **flam**: a soft grace hit just before, like a 909's flam
  - **tune** and **decay** for that step only

  Small marks on a step show what's set. Hover over it to see the details.
- **Track length:** each sound can loop at its own length, for example a
  3-step hat against a 16-step kick, for polyrhythms. Set it under
  **Sound → Track length**.
- **Swing and tempo:** swing from straight up to a heavy shuffle, with tap
  tempo.
- **Live recording:** play the pads while it runs, and the hits snap to the
  nearest step.
- **WAV export** of a pattern or a whole song.
- **MIDI out:** sends every hit as a General MIDI drum note, so BeatPad can
  also play other drum machines or a DAW. Connect it with MIDI Bridge.
- **Autosave:** your work is saved every 30 seconds and when you quit.
  Projects from BeatPad 0.1 open as they were, in bank A.
- Dark, light or follow-system theme.

## In Bitwig (plugin)

BeatPad is also a **CLAP and VST3 plugin**, so you can use it inside Bitwig
Studio, locked to Bitwig's tempo and transport, with the same sounds, patterns
and MPD218 layout. See [plugin/README.md](plugin/README.md).

## MIDI clock (playing with Ouroboros and other apps)

BeatPad sends MIDI clock and start/stop on its **clock out** port while it
plays, so other apps can follow its tempo. Turn this off with
**Settings → Send MIDI clock**.

To have BeatPad follow another app instead (for example the
[Ouroboros](https://github.com/anotherwildo/ouroboros) looper), turn on
**Settings → Follow MIDI clock** and connect that app's clock output to
BeatPad's **clock in** port (Ouroboros can do this for you under
*Clock & sync*). BeatPad then starts, stops and keeps tempo with it.

## The MPD218

Switch banks with the MPD218's **Pad Bank** button. This works with the
factory preset 1.

| Bank | Pads |
|---|---|
| **A: play** | Each pad plays its sound (pad 1 is bottom-left). The last pad you hit is the selected sound. With 16 Levels on, they play the selected sound at 16 velocities or pitches. In Perform mode, they pick patterns 1–16 of the bank. |
| **B: step edit** | Pads 1–16 are steps 1–16 for the selected sound. Hit one to add or remove that step. |
| **C: patterns** | Pads 1–12 pick patterns 1–12 of the current pattern bank. 13 play/stop (through the outro, if there is one) · 14 record · 15 fill (hold) · 16 tap tempo, or hold it as Shift. |

Hold pad 16 in Bank C as **Shift** and hit:

| Shift + | Does |
|---|---|
| Pads 1–4 | Pattern bank A, B, C or D |
| Pad 5 / 6 | Copy / paste the pattern |
| Pad 7 | Clear the selected sound from the pattern |
| Pad 8 | Double the pattern's length |
| Pads 9–12 | Patterns 13–16 of the bank |
| Pad 13 | Switch between the A and B variations (through the fill) |
| Pad 14 | Note repeat on / off |
| Pad 15 | 16 Levels: off → velocity → tune |

The knobs control the selected sound and the overall settings:

- K1 tempo
- K2 swing
- K3 level of the selected sound
- K4 tune of the selected sound
- K5 decay of the selected sound
- K6 master volume

If you've changed the MPD218's presets with Ouroboros Controllers, set the notes
and CCs in **Settings → Controllers & MIDI**.

### Any other controller

In **Settings → Controllers & MIDI**, tick the controller you play from, then set the notes its
pads send and its knobs' CCs, or use a map: **Find a map…** opens the
[controller map library](https://williammaitland.net/controller-maps), and **Import a map…**
loads one. **Export this map…** saves yours, to share there.

## On screen

- Click a step to add or remove it.
- **Shift-click** a step for an accent.
- **Right-click** a step to cycle soft, normal and accent.
- **Ctrl-click** (or middle-click) a step for its chance, ratchet, flam, tune
  and decay.
- Click the **Accent** row to accent a whole step.
- Click a sound's name to select it and hear it.
- **M** mutes a sound and **S** solos it.
- **Space** plays and stops, **R** records, **T** taps the tempo, **B**
  switches between the A and B variations and holding **F** plays the fill.
- The **Pattern** menu has the pattern tools with shortcuts: Ctrl+Shift+C /
  Ctrl+Shift+V copy and paste, Ctrl+D doubles, Ctrl+← / Ctrl+→ move the steps.

## Install on macOS or Windows

Download it from the [latest release](https://github.com/anotherwildo/beatpad/releases)
that has a Mac or Windows file:

- **Mac:** `Ouroboros-BeatPad-…-macOS-Apple-Silicon.dmg` (M1 or later) or
  `Ouroboros-BeatPad-…-macOS-Intel.dmg`. Open it and drag Ouroboros BeatPad to Applications. The
  **Plugins** folder has the CLAP and VST3 plugins, and `Read me.txt` says where they go.
- **Windows 10 or 11:** run `Ouroboros-BeatPad-…-Windows-Setup.exe`. It installs the app and,
  if you leave them ticked, the CLAP and VST3 plugins.

Until the downloads are signed, your system warns you the first time:

- **Mac:** open BeatPad once, then go to **System Settings > Privacy & Security** and
  click **Open Anyway**.
- **Windows:** click **More info**, then **Run anyway**.

**The least delay on Windows:** use your audio interface's own ASIO driver. Pick it in
**Settings → Audio output**, then the smallest block size that doesn't crackle. BeatPad runs at
48 kHz, so the interface changes to that. Other programs may not be able to use it meanwhile.

**MIDI clock on Windows:** Windows apps can't make their own MIDI ports. To sync BeatPad
with other apps, make ports named `BeatPad clock in`, `BeatPad clock out` or
`BeatPad drums out` in a virtual MIDI cable program such as loopMIDI, and BeatPad connects
to them by itself. Pads and controllers need none of this.

Your beats and kits are kept in `~/Library/Application Support/beatpad` on a Mac and
`%APPDATA%\beatpad` on Windows.

## Install from the download (Fedora, Debian/Ubuntu or Arch)

```bash
./install.sh
```

The script installs PySide6, numpy, SciPy and PortAudio with your package manager (dnf, apt or pacman) and adds
**BeatPad** to your applications menu. To remove it, run `./uninstall.sh`.

To run it from the source folder without installing:

```bash
sudo dnf install python3-pyside6 python3-numpy python3-scipy portaudio
pip install --user alsa-midi sounddevice
python3 -m beatpad
```

Sound goes through PipeWire, with about 5–10 ms of latency. SciPy is
optional: without it the machine kits take a second or two longer the first
time you load each one. After that, they're kept in `~/.local/share/beatpad`.

## Development

```bash
pip install pytest && python3 -m pytest
```

- `beatpad/engine.py`: the sequencer and mixer, timed to the sample in the
  audio callback
- `beatpad/sounds.py`: the BeatPad kit's sounds and WAV loading
- `beatpad/analog.py`: the analog-modeled machine sounds
- `beatpad/kits.py`: the machine kits and saving your own
- `beatpad/controller.py`: what the MPD218's pads and knobs do
- `beatpad/gui.py`: the interface

## License

MIT

## Install on Debian, Ubuntu or Arch

**Debian 13 and Ubuntu 26.04:** add the apt repository once, then install as usual. Updates come with `sudo apt upgrade`.

```bash
sudo curl -fsSLo /etc/apt/keyrings/wildo-apps.gpg https://anotherwildo.github.io/Packages/wildo-apps.gpg
sudo curl -fsSLo /etc/apt/sources.list.d/wildo-apps.sources https://anotherwildo.github.io/Packages/wildo-apps.sources
sudo apt update
sudo apt install beatpad beatpad-plugin
```

**Arch Linux:** from the AUR, for example `yay -S beatpad beatpad-plugin`.

These packages are built from this repository's release tags by
[anotherwildo/packages](https://github.com/anotherwildo/Packages).

## Install from Copr (Fedora)

```bash
sudo dnf copr enable anotherwildo/apps
sudo dnf install beatpad           # the app
sudo dnf install beatpad-plugin    # the CLAP/VST3 plugin for Bitwig
```

New versions then arrive with your normal `sudo dnf upgrade` (or in Discover). If you
installed BeatPad earlier with `install.sh`, run `./uninstall.sh` first so the old copy
doesn't shadow the packaged one.

## Publishing a release

**The plugin** is released separately: bump `version` in `plugin/Cargo.toml`, add a
`%changelog` entry in `packaging/beatpad-plugin.spec`, then
`git tag plugin-vX.Y.Z && git push origin main plugin-vX.Y.Z`.

**The app:**

1. Bump `version` in `pyproject.toml` and add an entry to `%changelog` in
   `packaging/beatpad.spec`.
2. Commit, then tag and push: `git tag vX.Y.Z && git push origin main vX.Y.Z`.

3. Publish a release for the tag on GitHub. The **macOS and Windows** workflow builds the
   Mac disk images and the Windows installer and attaches them.

The **Copr release** workflow checks the tag matches `pyproject.toml` and starts a build in
the `anotherwildo/apps` Copr project. The **RPM build** workflow test-builds and installs
the package on every push. It needs the repository secret `COPR_CONFIG` (your token from
<https://copr.fedorainfracloud.org/api/>) and the repository variable `COPR_PROJECT` set to
`anotherwildo/apps`.
