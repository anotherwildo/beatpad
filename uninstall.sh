#!/usr/bin/env bash
set -euo pipefail
PREFIX="$HOME/.local"
rm -rf "$PREFIX/share/beatpad"
rm -f "$PREFIX/bin/beatpad" \
      "$PREFIX/share/applications/beatpad.desktop" \
      "$PREFIX/share/icons/hicolor/scalable/apps/beatpad.svg" \
      "$HOME/.config/autostart/beatpad.desktop"
echo "BeatPad removed. Your autosaved project is kept in ~/.local/share/beatpad."
