"""0.74.25.25 (the maintainer: "the fridge: the door opening when it opens, the hum while the inventory is open, the door
closing at the end"): the fridge door, synthesised here - our own, no samples from anyone. 44.1 kHz mono 16-bit WAV,
into companion/assets/sounds/cab/kitchen. (The hum and the microwave are recordings: tools/sfx/cut_clips.py.)

fridge_open.wav   the seal letting go (a soft low suck and a short gasket squeak), the bottles in the door clinking
fridge_close.wav  the door swung shut: a soft padded thump with a puff of air, the seal settling, a clink

Run: python tools/sfx/make_kitchen.py   (numpy only; the helpers are make_tyre.py's)"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_tyre import SR, band, norm, tilt, write  # noqa: E402

OUT = Path(__file__).resolve().parents[2] / "companion" / "assets" / "sounds" / "cab" / "kitchen"


def env(t, at, attack, decay):
    d = t - at
    return np.where(d < 0, 0.0, np.minimum(d / max(attack, 1e-4), 1.0) * np.exp(-np.maximum(d, 0) / decay))


def clink(rng, t, at, gain):
    """A bottle touching another: a few glassy partials, very short."""
    out = np.zeros_like(t)
    f0 = rng.uniform(1900, 2600)
    for k, a in ((1.0, 1.0), (2.32, 0.5), (3.9, 0.3)):
        out += np.sin(2 * np.pi * f0 * k * (t - at)) * env(t, at, 0.0005, rng.uniform(0.04, 0.07) / k) * a
    return out * gain


def fridge_open(rng) -> np.ndarray:
    n = int(SR * 1.2)
    t = np.arange(n) / SR
    x = np.zeros(n)
    # the seal letting go: a soft low 'thup' (filtered noise and a falling low tone)
    suck = band(rng.standard_normal(n), 50, 260) * env(t, 0.03, 0.012, 0.06)
    tone = np.sin(2 * np.pi * (140 - 60 * np.clip((t - 0.03) / 0.1, 0, 1)) * (t - 0.03)) * env(t, 0.03, 0.006, 0.05)
    x += norm(suck, 1) * 0.55 + tone * 0.35
    # the gasket's short squeak / peel (rubber on plastic): a band of noise, gently rising
    peel = tilt(band(rng.standard_normal(n), 700, 3200), 1200, -3) * env(t, 0.05, 0.03, 0.09)
    x += norm(peel, 1) * 0.16
    # the door swinging: a little air
    x += norm(band(rng.standard_normal(n), 300, 1500), 1) * env(t, 0.12, 0.15, 0.25) * 0.05
    # the bottles in the door
    for at, g in ((0.16, 0.10), (0.21, 0.06), (0.33, 0.04)):
        x += clink(rng, t, at + rng.uniform(-0.01, 0.01), g)
    return norm(x * np.clip((1.2 - t) / 0.2, 0, 1), 0.6)


def fridge_close(rng) -> np.ndarray:
    n = int(SR * 1.0)
    t = np.arange(n) / SR
    x = np.zeros(n)
    at = 0.04
    # the padded thump: low, rounded, no ring (the magnetic seal meets the frame)
    x += norm(band(rng.standard_normal(n), 40, 220), 1) * env(t, at, 0.004, 0.05) * 0.8
    x += np.sin(2 * np.pi * 95 * (t - at)) * env(t, at, 0.003, 0.04) * 0.4
    # the puff of air pushed out of the seal
    x += norm(band(rng.standard_normal(n), 500, 4000), 1) * env(t, at + 0.004, 0.006, 0.05) * 0.10
    # the seal settling, a moment after
    x += norm(band(rng.standard_normal(n), 60, 200), 1) * env(t, at + 0.09, 0.01, 0.04) * 0.18
    # a bottle in the door
    x += clink(rng, t, at + 0.02 + rng.uniform(0, 0.02), 0.07)
    return norm(x * np.clip((1.0 - t) / 0.2, 0, 1), 0.65)


def main():
    rng = np.random.default_rng(20261031)
    write(OUT / "fridge_open.wav", fridge_open(rng))
    write(OUT / "fridge_close.wav", fridge_close(rng))
    print("written:", OUT)


if __name__ == "__main__":
    main()
