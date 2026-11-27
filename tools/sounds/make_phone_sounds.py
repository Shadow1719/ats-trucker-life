"""Phone notification sounds for the in-game phone (synthesized, no samples):
phone_note.wav - a soft two-note marimba "ding"; phone_sms.wav - the classic double blip of a text message.

    python tools/sounds/make_phone_sounds.py          -> %LOCALAPPDATA%/ATSDriverExpenses/sounds
Replace them with your own phone_note.wav / phone_sms.wav (or .mp3) any time.
"""
import math
import os
import struct
import wave
from pathlib import Path

RATE = 44100
OUT = Path(os.environ.get("LOCALAPPDATA", ".")) / "ATSDriverExpenses" / "sounds"


def mallet(freq: float, start: float, length: float, gain: float, buf: list[float]) -> None:
    """A wooden mallet: fundamental + a quiet 4th harmonic, fast attack, exponential decay."""
    n0, n = int(start * RATE), int(length * RATE)
    for i in range(n):
        t = i / RATE
        env = min(1.0, t / 0.004) * math.exp(-t * 9.0)
        v = math.sin(2 * math.pi * freq * t) + 0.25 * math.sin(2 * math.pi * freq * 4.0 * t) * math.exp(-t * 30)
        if n0 + i < len(buf):
            buf[n0 + i] += gain * env * v


def write(name: str, buf: list[float]) -> None:
    peak = max(1e-9, max(abs(v) for v in buf))
    OUT.mkdir(parents=True, exist_ok=True)
    with wave.open(str(OUT / name), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes(b"".join(struct.pack("<h", int(32767 * 0.5 * v / peak)) for v in buf))
    print("wrote", OUT / name)


note = [0.0] * int(0.7 * RATE)
mallet(1318.5, 0.00, 0.6, 1.0, note)      # E6
mallet(1760.0, 0.11, 0.55, 0.9, note)     # A6
write("phone_note.wav", note)

sms = [0.0] * int(0.65 * RATE)
for k, start in enumerate((0.0, 0.16)):
    mallet(2093.0, start, 0.4, 0.9, sms)  # C7, twice
    mallet(1567.98, start + 0.05, 0.35, 0.5, sms)
write("phone_sms.wav", sms)
