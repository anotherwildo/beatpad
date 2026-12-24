"""Where BeatPad keeps its files on each system (the plugin uses the same folders)."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def data_base() -> Path:
    if os.environ.get("XDG_DATA_HOME"):
        return Path(os.environ["XDG_DATA_HOME"])
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support"
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    return Path.home() / ".local" / "share"


def config_base() -> Path:
    if os.environ.get("XDG_CONFIG_HOME"):
        return Path(os.environ["XDG_CONFIG_HOME"])
    if sys.platform in ("darwin", "win32"):
        return data_base()
    return Path.home() / ".config"
