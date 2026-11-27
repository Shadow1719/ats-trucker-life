"""0.74.25.15 (the maintainer: "you can make the sounds yourself"): footsteps for the walk-around, synthesised here - our own,
no samples from anyone. Four surfaces x 6 variants, 44.1 kHz mono 16-bit WAV, into companion/assets/sounds/steps.

asphalt  a heel thump (low, muffled noise) and a sole scuff (bright noise, a little after)
gravel   the thump plus a crunch: many tiny grain clicks over ~0.2 s, thinning out
grass    a soft thump and a rustle (high noise, slow envelope)
metal    the truck's step plate: the impact plus a few ringing plate modes

Run: python tools/sfx/make_footsteps.py   (numpy only)"""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SR = 44100
OUT = Path(__file__).resolve().parents[2] / "companion" / "assets" / "sounds" / "steps"


def band(x: np.ndarray, lo: float, hi: float) -> np.ndarray:
    """Band-pass by the spectrum (soft edges)."""
    f = np.fft.rfftfreq(len(x), 1 / SR)
    s = np.fft.rfft(x)
    m = np.clip((f - lo * 0.7) / (lo * 0.3 + 1e-9), 0, 1) * np.clip((hi * 1.3 - f) / (hi * 0.3), 0, 1)
    return np.fft.irfft(s * m, len(x))


def env(n: int, attack: float, decay: float, at: float = 0.0) -> np.ndarray:
    t = np.arange(n) / SR - at
    e = np.where(t < 0, 0.0, np.where(t < attack, t / max(attack, 1e-6), np.exp(-(t - attack) / decay)))
    return e


def thump(rng, n, at=0.0, gain=1.0, lo=40, hi=420):
    return band(rng.standard_normal(n), lo, hi) * env(n, 0.004, 0.035 * rng.uniform(0.8, 1.3), at) * gain


def scuff(rng, n, at, gain, lo=1800, hi=6500, dur=0.05):
    return band(rng.standard_normal(n), lo, hi) * env(n, 0.012, dur * rng.uniform(0.7, 1.4), at) * gain


def asphalt(rng):
    n = int(SR * 0.35)
    return thump(rng, n, 0.0, 1.0) + scuff(rng, n, rng.uniform(0.015, 0.035), 0.22)


def gravel(rng):
    n = int(SR * 0.45)
    x = thump(rng, n, 0.0, 0.8)
    grains = np.zeros(n)
    count = rng.integers(70, 120)
    for _ in range(count):
        at = abs(rng.normal(0.06, 0.06))
        i = int(at * SR)
        if i >= n - 200:
            continue
        g = rng.uniform(0.2, 1.0) * np.exp(-at / 0.12)
        L = rng.integers(40, 160)
        grains[i:i + L] += g * rng.standard_normal(L) * np.exp(-np.arange(L) / (L / 4))
    return x + band(grains, 1200, 7000) * 0.55


def grass(rng):
    n = int(SR * 0.45)
    return thump(rng, n, 0.0, 0.55, 40, 260) + band(rng.standard_normal(n), 2500, 9000) * env(n, 0.04, 0.09, 0.01) * 0.18


def metal(rng):
    n = int(SR * 0.6)
    t = np.arange(n) / SR
    x = thump(rng, n, 0.0, 0.9, 60, 700)
    for f0, d, g in ((rng.uniform(380, 460), 0.18, 0.30), (rng.uniform(1050, 1200), 0.12, 0.20),
                     (rng.uniform(2300, 2600), 0.07, 0.12), (rng.uniform(3900, 4300), 0.04, 0.06)):
        x += g * np.sin(2 * np.pi * f0 * t + rng.uniform(0, 6.28)) * np.exp(-t / d) * np.clip(t / 0.002, 0, 1)
    return x + scuff(rng, n, 0.01, 0.12, 2000, 8000, 0.03)


def write(path: Path, x: np.ndarray, peak: float):
    x = x / (np.max(np.abs(x)) + 1e-9) * peak
    fade = int(0.01 * SR)
    x[-fade:] *= np.linspace(1, 0, fade)
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(20261030)
    peaks = {"asphalt": 0.55, "gravel": 0.6, "grass": 0.4, "metal": 0.6}
    for kind, fn in (("asphalt", asphalt), ("gravel", gravel), ("grass", grass), ("metal", metal)):
        for i in range(6):
            write(OUT / f"{kind}_{i}.wav", fn(rng), peaks[kind] * rng.uniform(0.85, 1.0))
    print("footsteps:", len(list(OUT.glob("*.wav"))), "files in", OUT)


if __name__ == "__main__":
    main()
