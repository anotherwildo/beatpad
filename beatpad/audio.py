"""Audio output through PortAudio (PipeWire, PulseAudio or JACK on Linux,
CoreAudio on macOS, WASAPI on Windows).

On Windows it can be an audio interface's own ASIO driver instead, which has the
least delay. sounddevice comes with a second PortAudio for that. It loads every ASIO
driver on the computer, so it's only used once you've chosen one."""
from __future__ import annotations

import importlib
import json
import os
import sys

from .paths import config_base
from .sounds import SR

BLOCKS = (0, 32, 64, 128, 256, 512, 1024)     # 0: the driver's own setting


def asio_drivers() -> list[str]:
    """The installed ASIO drivers' names, without loading any."""
    if sys.platform != "win32":
        return []
    import winreg
    names = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\ASIO") as root:
            for i in range(winreg.QueryInfoKey(root)[0]):
                key = winreg.EnumKey(root, i)
                with winreg.OpenKey(root, key) as k:
                    try:
                        winreg.QueryValueEx(k, "CLSID")
                    except OSError:
                        continue
                    try:
                        name = winreg.QueryValueEx(k, "Description")[0].strip()
                    except OSError:
                        name = ""
                    names.append(name or key)
    except OSError:
        pass
    return sorted(names, key=str.lower)


_libs: dict[bool, object] = {}


def _sounddevice(asio: bool = False):
    """sounddevice with the usual PortAudio, or a second copy of it with the ASIO one."""
    if asio not in _libs:
        kept = sys.modules.pop("sounddevice", None)
        try:
            if asio:
                os.environ["SD_ENABLE_ASIO"] = "1"
            _libs[asio] = importlib.import_module("sounddevice")
        finally:
            os.environ.pop("SD_ENABLE_ASIO", None)
            if kept is not None:
                sys.modules["sounddevice"] = kept
    return _libs[asio]


def _prefs_path():
    return config_base() / "beatpad" / "audio.json"


def load_prefs() -> dict:
    """asio: the driver's name ("" for Windows audio); block; output: the first of two, from 0."""
    prefs = {"asio": "", "block": 0, "output": 0}
    try:
        d = json.loads(_prefs_path().read_text(encoding="utf-8"))
        prefs["asio"] = str(d.get("asio", ""))
        prefs["block"] = d["block"] if d.get("block") in BLOCKS else 0
        prefs["output"] = max(0, min(254, int(d.get("output", 0))))
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return prefs


def save_prefs(prefs: dict) -> None:
    try:
        p = _prefs_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(prefs), encoding="utf-8")
    except OSError:
        pass


class Audio:
    def __init__(self, engine, blocksize: int = 256, prefs: dict | None = None):
        self.engine = engine
        self.blocksize = blocksize
        self.prefs = prefs if prefs is not None else load_prefs()
        self.stream = None
        self.error = ""
        self.problem = ""       # why the ASIO driver isn't in use, if one was chosen
        self.asio = ""          # the one that is
        self.outputs = 0        # how many it has
        self.open()

    def open(self) -> None:
        """Open the chosen output, or the usual one if that doesn't work."""
        self.close()
        self.error = self.problem = self.asio = ""
        self.outputs = 0
        name = self.prefs["asio"] if sys.platform == "win32" else ""
        if name:
            try:
                self.stream = self._open_asio(name)
                self.stream.start()
                self.asio = name
                return
            except Exception as e:  # noqa: BLE001
                self.close()
                self.problem = f"Couldn't use {name}: {e}"
        try:
            sd = _sounddevice()
            args = dict(samplerate=SR, channels=2, dtype="float32", latency="low",
                        callback=self._cb)
            if sys.platform == "win32":
                self.stream = self._open_wasapi(sd, args)
            if not self.stream:
                self.stream = sd.OutputStream(blocksize=self.blocksize, **args)
            self.stream.start()
        except Exception as e:  # noqa: BLE001
            self.stream = None
            self.error = str(e)

    def choose(self, **prefs) -> None:
        """Change the driver, block size or outputs, now and for next time."""
        if prefs.get("asio", self.prefs["asio"]) != self.prefs["asio"]:
            prefs = {"block": 0, "output": 0, **prefs}
        self.prefs.update(prefs)
        save_prefs(self.prefs)
        self.open()

    def _open_asio(self, name: str):
        sd = _sounddevice(asio=True)
        # it lists the devices once, when it starts: look again for one plugged in since
        if not self._asio_device(sd, name):
            sd._terminate()
            sd._initialize()
        found = self._asio_device(sd, name)
        if not found:
            raise RuntimeError("the interface isn't connected, or another program has it")
        index, info = found
        self.outputs = info["max_output_channels"]
        first = self.prefs["output"] if self.prefs["output"] + 2 <= self.outputs else 0
        channels = min(2, self.outputs)
        return sd.OutputStream(device=index, samplerate=SR, channels=channels, dtype="float32",
                               latency="low", blocksize=self.prefs["block"], callback=self._cb,
                               extra_settings=sd.AsioSettings(list(range(first, first + channels))))

    @staticmethod
    def _asio_device(sd, name):
        apis = [i for i, a in enumerate(sd.query_hostapis()) if a["name"] == "ASIO"]
        return next(((i, d) for i, d in enumerate(sd.query_devices())
                     if d["hostapi"] in apis and d["name"] == name and d["max_output_channels"]), None)

    @staticmethod
    def _open_wasapi(sd, args):
        """Windows' low-latency output; PortAudio's default there is about 0.1 s late.
        None if there isn't one that works, so the default is used instead."""
        try:
            api = next(a for a in sd.query_hostapis() if "WASAPI" in a["name"])
            return sd.OutputStream(device=api["default_output_device"], blocksize=0,
                                   extra_settings=sd.WasapiSettings(auto_convert=True), **args)
        except Exception:  # noqa: BLE001
            return None

    def _cb(self, outdata, frames, _time, _status):
        try:
            out = self.engine.render(frames)
            outdata[:] = out if outdata.shape[1] == 2 else out.mean(axis=1, keepdims=True)
        except Exception:  # noqa: BLE001 – never let the audio thread die
            outdata.fill(0)

    @property
    def latency_ms(self) -> float:
        return self.stream.latency * 1000 if self.stream else 0.0

    def close(self):
        stream, self.stream = self.stream, None
        if stream:
            try:
                stream.stop()
            finally:
                stream.close()
