"""Audio output through PortAudio (PipeWire, PulseAudio or JACK on Linux,
CoreAudio on macOS, WASAPI on Windows)."""
from __future__ import annotations

import sys

from .sounds import SR


class Audio:
    def __init__(self, engine, blocksize: int = 256):
        self.engine = engine
        self.stream = None
        self.error = ""
        try:
            import sounddevice as sd
            args = dict(samplerate=SR, channels=2, dtype="float32", latency="low",
                        callback=self._cb)
            if sys.platform == "win32":
                self.stream = self._open_wasapi(sd, args)
            if not self.stream:
                self.stream = sd.OutputStream(blocksize=blocksize, **args)
            self.stream.start()
        except Exception as e:  # noqa: BLE001
            self.stream = None
            self.error = str(e)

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
            outdata[:] = self.engine.render(frames)
        except Exception:  # noqa: BLE001 – never let the audio thread die
            outdata.fill(0)

    @property
    def latency_ms(self) -> float:
        return self.stream.latency * 1000 if self.stream else 0.0

    def close(self):
        if self.stream:
            self.stream.stop()
            self.stream.close()
