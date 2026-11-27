"""The radio's own little sounds (0.73.88, the maintainer: "a beep at max / min volume, a click when it is switched on / off").

    python tools/sounds/make_radio_sounds.py

Writes companion/assets/needs/act_radio_click.wav (a short mechanical knob click) and act_radio_beep.wav (a soft
end-of-scale beep). Synthesised, no samples; 22050 Hz mono 16-bit like the other bundled sounds.
"""
from __future__ import annotations

import math
import random
import struct
import wave
from pathlib import Path

RATE = 22050
OUT = Path(__file__).resolve().parents[2] / "companion" / "assets" / "needs"


def write(name: str, samples: list[float]) -> Path:
    path = OUT / f"{name}.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1.0, min(1.0, s)) * 32767)) for s in samples))
    return path


def click() -> list[float]:
    """A detent click: a sharp noise tick plus a short low thump, both gone within ~35 ms."""
    rng = random.Random(7)
    n = int(RATE * 0.035)
    out = []
    for i in range(n):
        t = i / RATE
        tick = rng.uniform(-1, 1) * math.exp(-t / 0.0018) * 0.55
        thump = math.sin(2 * math.pi * 160 * t) * math.exp(-t / 0.008) * 0.45
        out.append(tick + thump)
    return out


def beep() -> list[float]:
    """A soft 1.2 kHz beep, 110 ms, with 6 ms fades so it never clicks."""
    n = int(RATE * 0.110)
    fade = int(RATE * 0.006)
    out = []
    for i in range(n):
        env = min(1.0, i / fade, (n - 1 - i) / fade)
        out.append(math.sin(2 * math.pi * 1200 * i / RATE) * 0.35 * env)
    return out


if __name__ == "__main__":
    for name, s in (("act_radio_click", click()), ("act_radio_beep", beep())):
        print("written", write(name, s))
