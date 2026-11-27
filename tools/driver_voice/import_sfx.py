"""Import the ElevenLabs sound effects (the player's folders) as numbered action cues in companion/assets/needs.

    python tools/driver_voice/import_sfx.py "<folder with drinking_water/, eat/ ...>"

Each clip: mono 48 kHz 16-bit, silence trimmed, at most MAX_S seconds (faded out), peak-normalized. The fridge door and
the microwave end are joined into one act_microwave cue (before a meal). Cartoon (TOON*) takes are left out.
"""
from __future__ import annotations

import sys
import wave
from pathlib import Path

import numpy as np

RATE = 48000
MAX_S = 6.0
OUT = Path(__file__).resolve().parents[2] / "companion" / "assets" / "needs"
# folder -> (cue, peak dBFS); the order of the cue's variants follows the file names
MAP = {"drinking_water": ("act_water", -3), "after_drinking": ("act_after_drink", -6), "soda_can_open": ("act_soda", -3),
       "open_snack": ("act_snack", -3), "zipper_bag": ("act_bag", -4), "eat": ("act_meal", -3),
       "stomac_hungry": ("act_stomach", -6)}


def load(p: Path) -> np.ndarray:
    with wave.open(str(p)) as w:
        a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
        a = a.reshape(-1, w.getnchannels()).mean(axis=1)
        if w.getframerate() != RATE:
            n = int(len(a) * RATE / w.getframerate())
            a = np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype(np.float32)
    return a


def trim(a: np.ndarray, max_s: float = MAX_S) -> np.ndarray:
    loud = np.abs(a) > max(np.abs(a).max() * 0.02, 1e-4)
    if loud.any():
        i, j = int(np.argmax(loud)), len(a) - int(np.argmax(loud[::-1]))
        a = a[max(0, i - int(0.03 * RATE)):min(len(a), j + int(0.1 * RATE))]
    if len(a) > max_s * RATE:
        a = a[:int(max_s * RATE)].copy()
        f = int(0.4 * RATE)
        a[-f:] *= np.linspace(1, 0, f)
    f = int(0.01 * RATE)
    a[:f] *= np.linspace(0, 1, f)
    a[-f:] *= np.linspace(1, 0, f)
    return a


def save(a: np.ndarray, name: str, peak_db: float) -> None:
    a = a / max(np.abs(a).max(), 1e-6) * 10 ** (peak_db / 20)
    with wave.open(str(OUT / f"{name}.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((a * 32767).astype(np.int16).tobytes())
    print(f"{name}.wav  {len(a) / RATE:.1f}s")


def main(src: Path) -> None:
    hungry = []                      # the "sound of hungry" take in eat/ is a stomach, not eating
    for folder, (cue, peak) in MAP.items():
        files = sorted(p for p in (src / folder).glob("*.wav") if not p.name.startswith("TOON"))
        if folder == "eat":
            hungry = [p for p in files if "hungry" in p.name.lower()]
            files = [p for p in files if p not in hungry]
        if folder == "stomac_hungry":
            files += hungry
        for n, p in enumerate(files, 1):
            a = trim(load(p))
            save(a, f"{cue}_{n}", peak)
            if cue == "act_meal":
                save(a, f"act_food_{n}", peak)       # the food bought at a stop sounds the same
    fridge = trim(load(next((src / "fridge").glob("*.wav"))), 4.0)
    micro = trim(load(next((src / "microwave").glob("*.wav"))), 5.0)
    save(np.concatenate([fridge, np.zeros(int(0.3 * RATE), np.float32), micro]), "act_microwave_1", -3)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
