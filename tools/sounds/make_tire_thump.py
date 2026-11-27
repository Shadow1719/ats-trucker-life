"""The pre-trip's tire thump (0.73.93, the maintainer: "a sound of a struck tire, generated - if it does not sound right in
the test I will look for foley sounds").

    python tools/sounds/make_tire_thump.py

Writes companion/assets/needs/insp_thump_1.wav .. _3.wav: a tire knocker / hammer on an inflated truck tire - a dull,
low, short "dhuk": a soft contact click, the casing's low thud (about 70-110 Hz, the pitch falling as it settles) and a
little hollow body ring, gone within ~0.25 s. Three takes (different strength, pitch, length) so no two thumps in a
row sound the same; _4 / _5 (0.73.96) boom on with a small room's reverb. insp_thump_flat_1..2.wav - a tire with
no pressure: short, dull, dead - no ring, no reverb (the maintainer). Synthesised, no samples; 22050 Hz mono 16-bit like the other bundled sounds.
"""
from __future__ import annotations

import math
import random

from make_radio_sounds import RATE, write


def thump(seed: int, f0: float, length: float, ring: float, click: float) -> list[float]:
    rng = random.Random(seed)
    n = int(RATE * length)
    out, lp, lp2, phase, phase2 = [], 0.0, 0.0, 0.0, 0.0
    for i in range(n):
        t = i / RATE
        # the casing: a low sine whose pitch drops ~30 % in the first 60 ms (the rubber giving, then settling)
        f = f0 * (0.7 + 0.3 * math.exp(-t / 0.02))
        phase += 2 * math.pi * f / RATE
        body = math.sin(phase) * math.exp(-t / (length * 0.28))
        # the air inside: a faint hollow ring, a bit above the thud
        phase2 += 2 * math.pi * (f0 * 2.6) / RATE
        hollow = math.sin(phase2) * math.exp(-t / 0.035) * ring
        # the contact: noise, low-passed twice (rubber, not metal), very short
        lp += (rng.uniform(-1, 1) - lp) * 0.18
        lp2 += (lp - lp2) * 0.25
        hit = lp2 * math.exp(-t / 0.006) * click
        # a soft attack (no digital click at sample 0)
        att = min(1.0, t / 0.002)
        out.append((body * 0.8 + hollow + hit * 3.0) * att)
    peak = max(abs(s) for s in out) or 1.0
    return [s / peak * 0.85 for s in out]


def reverb(dry: list[float], tail_s: float, wet: float) -> list[float]:
    """A small room: four feedback combs in parallel, two all-passes after (Schroeder), the tail padded on."""
    x = dry + [0.0] * int(RATE * tail_s)
    n = len(x)
    out = [0.0] * n
    for ms, g in ((29.7, 0.78), (37.1, 0.76), (41.1, 0.74), (43.7, 0.72)):
        d = int(RATE * ms / 1000)
        buf = [0.0] * n
        for i in range(n):
            buf[i] = x[i] + (buf[i - d] * g if i >= d else 0.0)
            out[i] += buf[i] * 0.25
    for ms, g in ((5.0, 0.7), (1.7, 0.7)):
        d = int(RATE * ms / 1000)
        y = [0.0] * n
        for i in range(n):
            xd = out[i - d] if i >= d else 0.0
            yd = y[i - d] if i >= d else 0.0
            y[i] = -g * out[i] + xd + g * yd
        out = y
    return [x[i] + out[i] * wet for i in range(n)]


def boom(seed: int, f0: float, length: float) -> list[float]:
    """0.73.96: a firm tire with the yard behind it (first made as the "flat" one - the maintainer: "that sounds over-inflated,
    keep it for the good tires"): the casing booming, a flabby wobble, a small room's reverb behind it."""
    rng = random.Random(seed)
    n = int(RATE * length)
    out, lp, lp2, phase, phase2, phase3 = [], 0.0, 0.0, 0.0, 0.0, 0.0
    for i in range(n):
        t = i / RATE
        f = f0 * (0.55 + 0.45 * math.exp(-t / 0.03))      # it gives way further, then sags
        phase += 2 * math.pi * f / RATE
        wobble = 1.0 + 0.35 * math.sin(2 * math.pi * 17 * t) * math.exp(-t / 0.10)
        body = math.sin(phase) * math.exp(-t / (length * 0.30)) * wobble
        phase2 += 2 * math.pi * (f0 * 3.3) / RATE            # the empty inside, a drum-like boom, ringing on
        phase3 += 2 * math.pi * (f0 * 5.1) / RATE
        hollow = (math.sin(phase2) * 0.55 + math.sin(phase3) * 0.22) * math.exp(-t / 0.16)
        lp += (rng.uniform(-1, 1) - lp) * 0.16               # the slap, darker than a full tire's
        lp2 += (lp - lp2) * 0.24
        hit = lp2 * math.exp(-t / 0.012) * 1.5
        att = min(1.0, t / 0.002)
        out.append((body * 0.8 + hollow + hit * 3.0) * att)
    out = reverb(out, 0.45, 0.55)
    peak = max(abs(s) for s in out) or 1.0
    fade = int(RATE * 0.05)                                  # no click at the very end of the tail
    out = [s / peak * 0.92 * (min(1.0, (len(out) - i) / fade)) for i, s in enumerate(out)]
    return out


def dead(seed: int, f0: float, length: float) -> list[float]:
    """0.73.96 (the maintainer: "a tire with no pressure sounds WITHOUT reverb"): a flat tire swallows the knock - a short
    dull "thup", low, no ring, no room, the casing does not spring back at all."""
    rng = random.Random(seed)
    n = int(RATE * length)
    out, lp, lp2, lp3, phase = [], 0.0, 0.0, 0.0, 0.0
    for i in range(n):
        t = i / RATE
        f = f0 * (0.6 + 0.4 * math.exp(-t / 0.012))
        phase += 2 * math.pi * f / RATE
        body = math.sin(phase) * math.exp(-t / 0.022)          # over almost at once: the rubber just gives
        lp += (rng.uniform(-1, 1) - lp) * 0.10                   # a muffled slap, very dark
        lp2 += (lp - lp2) * 0.15
        lp3 += (lp2 - lp3) * 0.2
        hit = lp3 * math.exp(-t / 0.009) * 4.0
        att = min(1.0, t / 0.003)
        out.append((body + hit) * att)
    peak = max(abs(s) for s in out) or 1.0
    return [s / peak * 0.75 for s in out]


def main() -> None:
    takes = [(11, 92.0, 0.24, 0.16, 0.9), (23, 78.0, 0.28, 0.12, 0.7), (37, 104.0, 0.21, 0.20, 1.0)]
    for k, (seed, f0, length, ring, click) in enumerate(takes, 1):
        print(write(f"insp_thump_{k}", thump(seed, f0, length, ring, click)))
    for k, (seed, f0, length) in enumerate([(41, 60.0, 0.45), (53, 54.0, 0.50)], 4):     # good tires too, roomy
        print(write(f"insp_thump_{k}", boom(seed, f0, length)))
    for k, (seed, f0, length) in enumerate([(61, 64.0, 0.12), (67, 56.0, 0.14)], 1):
        print(write(f"insp_thump_flat_{k}", dead(seed, f0, length)))


if __name__ == "__main__":
    main()
