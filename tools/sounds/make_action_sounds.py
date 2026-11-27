"""Generate the bundled driver-action cues (companion/assets/needs/act_*.wav).

Synthesised here from noise, clicks and resonances (nothing recorded or copyrighted):
  act_snack    wrapper crinkle, then a few chews
  act_food     a few more chews (food bought at the gas station)
  act_meal     cutlery on a plate, chewing (a sit-down meal)
  act_water    bottle cap twist, three gulps, a breath out
  act_soda     can opening (click + fizz), two gulps
  act_coffee   lid pop, a hot slurp, a breath out
  act_stretch  joints cracking, a long whispered "aah"
  act_police   a police pull-over: two "whoop" chirps and a short yelp, muffled by the cab

They are placeholders: the user's own files in <data>/sounds (same names, .wav or
.mp3, e.g. from ElevenLabs sound effects) always win over these.

    python tools/sounds/make_action_sounds.py
"""
from __future__ import annotations

import math
import random
import struct
import wave
from pathlib import Path

import numpy as np

RATE = 22050
OUT = Path(__file__).resolve().parents[2] / "companion" / "assets" / "needs"
rng = np.random.default_rng(7)
prng = random.Random(7)


def biquad(x, kind, fc, q=0.707, gain_db=0.0):
    w = 2 * math.pi * fc / RATE
    cw, sw = math.cos(w), math.sin(w)
    al = sw / (2 * q)
    if kind == "hp":
        b = [(1 + cw) / 2, -(1 + cw), (1 + cw) / 2]; a = [1 + al, -2 * cw, 1 - al]
    elif kind == "lp":
        b = [(1 - cw) / 2, 1 - cw, (1 - cw) / 2]; a = [1 + al, -2 * cw, 1 - al]
    elif kind == "bp":
        b = [al, 0.0, -al]; a = [1 + al, -2 * cw, 1 - al]
    else:
        A = 10 ** (gain_db / 40)
        b = [1 + al * A, -2 * cw, 1 - al * A]; a = [1 + al / A, -2 * cw, 1 - al / A]
    b = [v / a[0] for v in b]; a1, a2 = a[1] / a[0], a[2] / a[0]
    y = np.zeros_like(x); x1 = x2 = y1 = y2 = 0.0
    for i, v in enumerate(x):
        o = b[0] * v + b[1] * x1 + b[2] * x2 - a1 * y1 - a2 * y2
        x2, x1, y2, y1 = x1, v, y1, o
        y[i] = o
    return y


def sec(s):
    return int(s * RATE)


def env(n, attack, release):
    e = np.ones(n)
    a, r = min(n, sec(attack)), min(n, sec(release))
    if a:
        e[:a] = np.linspace(0, 1, a)
    if r:
        e[-r:] *= np.linspace(1, 0, r) ** 2
    return e


def place(track, clip, at):
    i = sec(at)
    j = min(len(track), i + len(clip))
    track[i:j] += clip[:j - i]


def noise(n):
    return rng.uniform(-1, 1, n)


def click(fc=3000, length=0.012, q=4.0, amp=0.8):
    n = sec(length)
    return biquad(noise(n) * env(n, 0.0005, length * 0.8), "bp", fc, q) * amp * 6


def crinkle(length=1.1):
    t = np.zeros(sec(length))
    pos = 0.0
    while pos < length - 0.03:
        burst = noise(sec(prng.uniform(0.003, 0.02))) * prng.uniform(0.2, 1.0)
        burst *= env(len(burst), 0.0005, 0.004)
        place(t, burst, pos)
        pos += prng.uniform(0.004, 0.05)
    t = biquad(biquad(t, "hp", 2200), "peak", 5500, 1.0, 6)
    return t * 0.35 * env(len(t), 0.05, 0.15)


def chew(count=4, start_gap=0.38):
    t = np.zeros(sec(count * start_gap + 0.4))
    for k in range(count):
        n = sec(0.16)
        thud = biquad(noise(n), "lp", prng.uniform(500, 800)) * env(n, 0.02, 0.1) * 1.3
        wet = biquad(noise(sec(0.03)), "bp", prng.uniform(1800, 2600), 3) * env(sec(0.03), 0.001, 0.02) * 0.5
        at = k * start_gap * prng.uniform(0.9, 1.1)
        place(t, thud, at)
        place(t, wet, at + 0.08)
    return t


def gulp():
    n = sec(0.28)
    tt = np.arange(n) / RATE
    f = 210 - 90 * tt / tt[-1]
    tone = np.sin(2 * np.pi * np.cumsum(f) / RATE) * np.exp(-tt * 9)
    body = biquad(noise(n), "lp", 400) * env(n, 0.01, 0.15) * 0.6
    return (tone * 0.5 + body) * 0.9


def breath_out(length=0.9, vowel=(750, 1150), amp=0.25):
    n = sec(length)
    x = noise(n)
    y = biquad(x, "bp", vowel[0], 5) + 0.6 * biquad(x, "bp", vowel[1], 6) + 0.15 * biquad(x, "hp", 2500)
    return y * env(n, 0.08, length * 0.6) * amp * 3


def ratchet(length=0.45, fc=2500, step=0.03):
    t = np.zeros(sec(length))
    pos = 0.0
    while pos < length - 0.02:
        place(t, click(fc * prng.uniform(0.9, 1.1), 0.008, 5, 0.25), pos)
        pos += step * prng.uniform(0.8, 1.2)
    return t


def fizz(length=0.6):
    n = sec(length)
    return biquad(noise(n), "hp", 3500) * np.exp(-np.arange(n) / RATE * 5) * 0.35


def slurp(length=0.45):
    n = sec(length)
    x = noise(n)
    out = np.zeros(n)
    seg = sec(0.03)
    for i in range(0, n, seg):                      # rising band = air sucked through liquid
        fc = 900 + 2200 * i / n
        out[i:i + seg] = biquad(x[i:i + seg], "bp", fc, 4)[:len(out[i:i + seg])]
    return out * env(n, 0.05, 0.1) * 1.4


def clink(fc):
    n = sec(0.35)
    tt = np.arange(n) / RATE
    s = sum(np.sin(2 * np.pi * fc * m * tt) / m for m in (1, 2.76, 5.4))
    return s * np.exp(-tt * 14) * 0.18


def crack():
    c = click(prng.uniform(1800, 3200), 0.006, 2, 1.0)
    return np.concatenate([c, np.zeros(sec(0.01)), click(prng.uniform(900, 1400), 0.01, 3, 0.4)])


def siren(length=3.0):
    """US police pull-over: two "whoop" chirps, then a short yelp, heard from outside the cab."""
    t = np.zeros(sec(length))
    for at in (0.0, 0.55):                              # whoop: fast upward sweep
        n = sec(0.35)
        tt = np.arange(n) / RATE
        f = 500 + 1100 * (tt / tt[-1]) ** 0.7
        place(t, np.sign(np.sin(2 * np.pi * np.cumsum(f) / RATE)) * env(n, 0.01, 0.08) * 0.5, at)
    n = sec(1.6)
    tt = np.arange(n) / RATE
    f = 900 + 450 * np.sign(np.sin(2 * np.pi * 3.5 * tt))   # yelp
    place(t, np.sign(np.sin(2 * np.pi * np.cumsum(f) / RATE)) * env(n, 0.05, 0.4) * 0.45, 1.2)
    t = biquad(biquad(t, "lp", 2400), "hp", 300)           # through the cab: no sharp edges
    return t


def build():
    out = {}
    t = np.zeros(sec(3.0)); place(t, crinkle(1.1), 0); place(t, chew(4), 1.25); out["act_snack"] = t
    t = np.zeros(sec(2.6)); place(t, chew(6, 0.36), 0.1); out["act_food"] = t
    t = np.zeros(sec(3.2))
    for at, fc in ((0.0, 2350), (0.35, 2900), (0.9, 2600)):
        place(t, clink(fc), at)
    place(t, chew(5, 0.36), 1.3); out["act_meal"] = t
    t = np.zeros(sec(3.2)); place(t, ratchet(0.45), 0.0); place(t, click(1200, 0.02, 2, 0.5), 0.5)
    for k in range(3):
        place(t, gulp(), 0.9 + k * 0.42)
    place(t, breath_out(0.7), 2.3); out["act_water"] = t
    t = np.zeros(sec(2.4)); place(t, click(3500, 0.01, 2, 1.0), 0.0); place(t, fizz(0.7), 0.01)
    for k in range(2):
        place(t, gulp(), 1.0 + k * 0.42)
    out["act_soda"] = t
    t = np.zeros(sec(2.6)); place(t, click(1500, 0.015, 3, 0.8), 0.0); place(t, click(2400, 0.01, 3, 0.4), 0.05)
    place(t, slurp(0.45), 0.6); place(t, breath_out(0.8, (650, 1050), 0.3), 1.35); out["act_coffee"] = t
    t = np.zeros(sec(3.0))
    for at in (0.0, 0.18, 0.5, 0.62):
        place(t, crack(), at)
    place(t, breath_out(1.6, (700, 1100), 0.35), 0.9); out["act_stretch"] = t
    out["act_police"] = siren()
    return out


def write(name, x):
    x = biquad(x, "hp", 60)
    x = x / (np.abs(x).max() or 1) * 0.6
    pcm = struct.pack(f"<{len(x)}h", *(int(v * 32767) for v in np.clip(x, -1, 1)))
    with wave.open(str(OUT / f"{name}.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE); w.writeframes(pcm)
    print(f"{name}.wav  {len(x) / RATE:.1f}s")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for n, x in build().items():
        write(n, x)
