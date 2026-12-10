"""Render BeatPad's built-in sounds to one file the plugin embeds."""
import struct, sys
sys.path.insert(0, sys.argv[1])
import numpy as np
from beatpad import sounds, analog
out = []
for i, (name, _, _) in enumerate(sounds.BUILTIN):
    out.append((f"beatpad/{i}", sounds.builtin(i)))
for k in analog.VOICES:
    out.append((k, analog.VOICES[k][1]().astype(np.float32)))
    x = out[-1][1].copy()
    f = min(len(x)//4, int(sounds.SR*0.03)); x[-f:] *= np.linspace(1,0,f,dtype=np.float32)**2
    out[-1] = (k, x)
b = bytearray(b"BPV1" + struct.pack("<I", len(out)))
for name, x in out:
    nb = name.encode(); v = np.clip(np.round(np.asarray(x)*32767), -32768, 32767).astype("<i2")
    b += struct.pack("<H", len(nb)) + nb + struct.pack("<I", len(v)) + v.tobytes()
open(sys.argv[2], "wb").write(b)
print(len(out), "voices", len(b)//1024, "KB")
