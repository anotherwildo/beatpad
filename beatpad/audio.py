"""Audio output through PortAudio (PipeWire/PulseAudio/JACK on Fedora)."""
from __future__ import annotations

from .sounds import SR


class Audio:
    def __init__(self, engine, blocksize: int = 256):
        self.engine = engine
        self.stream = None
        self.error = ""
        try:
            import sounddevice as sd
            self.stream = sd.OutputStream(samplerate=SR, channels=2, dtype="float32",
                                          blocksize=blocksize, latency="low",
                                          callback=self._cb)
            self.stream.start()
        except Exception as e:  # noqa: BLE001
            self.error = str(e)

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
