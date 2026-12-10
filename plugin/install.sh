#!/bin/sh
# Install the BeatPad plugin for your user, where Bitwig looks for plugins:
#   ~/.clap/BeatPad.clap  and  ~/.vst3/BeatPad.vst3
# Run it from the unzipped release, or from plugin/ in the source (it builds first).
set -e
cd "$(dirname "$0")"
if [ -e BeatPad.clap ]; then
    src=.
else
    command -v cargo >/dev/null || { echo "Rust isn't installed: sudo dnf install cargo"; exit 1; }
    cargo xtask bundle beatpad_plugin --release
    src=target/bundled
fi
mkdir -p "$HOME/.clap" "$HOME/.vst3"
cp -f "$src/BeatPad.clap" "$HOME/.clap/"
rm -rf "$HOME/.vst3/BeatPad.vst3"
cp -r "$src/BeatPad.vst3" "$HOME/.vst3/"
echo "Installed. Restart Bitwig (or rescan plug-ins) and add BeatPad to an instrument track."
