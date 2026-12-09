#!/usr/bin/env bash
# Install BeatPad for the current user on Fedora (KDE Plasma or any desktop).
set -euo pipefail
cd "$(dirname "$0")"

PREFIX="$HOME/.local"
APPDIR="$PREFIX/share/beatpad"
VENV="$APPDIR/venv"

echo "==> Installing system packages (needs sudo)…"
sudo dnf install -y python3 python3-pip python3-pyside6 python3-numpy python3-scipy portaudio alsa-lib

echo "==> Creating app environment in $VENV"
mkdir -p "$APPDIR"
python3 -m venv --system-site-packages "$VENV"
"$VENV/bin/pip" install --quiet --upgrade pip
"$VENV/bin/pip" install --quiet .

echo "==> Adding launcher, menu entry and icon"
mkdir -p "$PREFIX/bin" "$PREFIX/share/applications" "$PREFIX/share/icons/hicolor/scalable/apps"
ln -sf "$VENV/bin/beatpad" "$PREFIX/bin/beatpad"
install -m644 data/beatpad.desktop "$PREFIX/share/applications/beatpad.desktop"
sed -i "s|^Exec=beatpad|Exec=$PREFIX/bin/beatpad|" "$PREFIX/share/applications/beatpad.desktop"
install -m644 beatpad/icons/beatpad.svg "$PREFIX/share/icons/hicolor/scalable/apps/beatpad.svg"
update-desktop-database "$PREFIX/share/applications" 2>/dev/null || true
kbuildsycoca6 >/dev/null 2>&1 || true

# Make sure the ALSA sequencer is available now and after reboot.
if [ ! -e /dev/snd/seq ]; then
  echo "==> Loading snd-seq kernel module"
  sudo modprobe snd-seq || true
  echo snd-seq | sudo tee /etc/modules-load.d/snd-seq.conf >/dev/null
fi

echo
echo "Done. Launch \"BeatPad\" from the application menu, or run: beatpad"
