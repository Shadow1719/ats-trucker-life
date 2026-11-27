"""0.74.25.23 (the maintainer: "make them yourself, as close as you can - no copyright trouble"): the flat tyre sounds,
synthesised here - our own, no samples from anyone. 44.1 kHz mono 16-bit WAV, into companion/assets/sounds/cab/tyre.

blowout.wav    the bang (a pressure pulse and the tyre body ringing), the air rushing out (bright noise, falling), the
               rubber flapping in the stream, and a long low tail (the rim and the tyre ringing, an outdoor echo)
flat_loop.wav  a seamless loop of a flat rolling: 5 turns a second (LOOP_K in flat_ui.py counts on that) - a continuous
               low rumble swelling once a turn, the squashed sidewall's soft whomp; no clicks, no hiss

Only the coarse shape was matched by ear and by numbers (length, the bands, the thump rate) - nothing is taken from a
recording. Run: python tools/sfx/make_tyre.py [--loop <out.wav>]   (numpy only; the loop is not shipped - see main)"""
from __future__ import annotations

import sys
import wave
from pathlib import Path

import numpy as np

SR = 44100
OUT = Path(__file__).resolve().parents[2] / "companion" / "assets" / "sounds" / "cab" / "tyre"
THUMPS_PER_S = 5.0
LOOP_S = 6.8                                     # 34 thumps: a whole number, so the loop closes on the beat


def band(x: np.ndarray, lo: float, hi: float) -> np.ndarray:
    """Band-pass by the spectrum (soft edges)."""
    f = np.fft.rfftfreq(len(x), 1 / SR)
    m = np.clip((f - lo * 0.7) / (lo * 0.3 + 1e-9), 0, 1) * np.clip((hi * 1.3 - f) / (hi * 0.3), 0, 1)
    return np.fft.irfft(np.fft.rfft(x) * m, len(x))


def tilt(x: np.ndarray, f0: float, slope_db: float) -> np.ndarray:
    """A spectral tilt: slope_db per octave above f0 (negative = darker)."""
    f = np.fft.rfftfreq(len(x), 1 / SR)
    g = np.where(f > f0, (np.maximum(f, 1) / f0) ** (slope_db / 6.02), 1.0)
    return np.fft.irfft(np.fft.rfft(x) * g, len(x))


def mode(n: int, at: float, freq: float, decay: float, gain: float, rng) -> np.ndarray:
    """A damped ring (a body mode), a slightly wandering pitch."""
    t = np.arange(n) / SR - at
    on = t >= 0
    tt = np.where(on, t, 0)
    ph = 2 * np.pi * freq * (tt + 0.004 * np.sin(2 * np.pi * rng.uniform(1, 3) * tt))
    return np.where(on, np.sin(ph + rng.uniform(0, 6.28)) * np.exp(-tt / decay), 0.0) * gain


def echo(x: np.ndarray, delays_ms, gains) -> np.ndarray:
    y = x.copy()
    for d, g in zip(delays_ms, gains):
        k = int(SR * d / 1000)
        y[k:] += x[:-k] * g
    return y


def norm(x: np.ndarray, peak: float) -> np.ndarray:
    return x / (np.abs(x).max() + 1e-12) * peak


def write(path: Path, x: np.ndarray):
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def blowout(rng) -> np.ndarray:
    n = int(SR * 3.9)
    t = np.arange(n) / SR
    t0 = 0.03                                                    # almost at once: the pop is played on the event
    x = np.zeros(n)
    # the bang: an N-wave (the pressure front), a crack of broadband noise, the tyre body ringing (250 Hz - 1 kHz)
    tt = t - t0
    nw = np.where((tt >= 0) & (tt < 0.0035), np.sin(np.pi * tt / 0.0035 * 2) * (1 - tt / 0.0035), 0.0)
    x += nw * 1.0
    crack = band(rng.standard_normal(n), 300, 9000) * np.where(tt >= 0, np.exp(-np.maximum(tt, 0) / 0.006), 0)
    x += crack * 0.55
    for f, d, g in ((190, 0.11, 0.30), (420, 0.05, 0.34), (640, 0.035, 0.30), (880, 0.025, 0.18), (1350, 0.015, 0.10)):
        x += mode(n, t0, f * rng.uniform(0.96, 1.04), d, g, rng)
    # the air rushing out: bright noise, its colour rising then falling, -15 dB to quiet in ~2.5 s
    ta = t - (t0 + 0.02)
    air_env = np.where(ta >= 0, np.minimum(ta / 0.015, 1) * (0.7 * np.exp(-np.maximum(ta, 0) / 0.30)
                                                             + 0.3 * np.exp(-np.maximum(ta, 0) / 0.75)), 0)
    air = band(rng.standard_normal(n), 900, 14500)
    air = tilt(air, 3000, -1.0)
    flap = 1 + 0.35 * np.sin(2 * np.pi * 12.5 * t + rng.uniform(0, 6.28)) * np.exp(-np.maximum(ta, 0) / 0.6)
    x += air * air_env * flap * 0.32
    # the shredded rubber and the stream's turbulence: mid noise in bursts (500 Hz - 2 kHz), dying out
    deb = band(rng.standard_normal(n), 450, 2200)
    bursts = np.clip(np.sin(2 * np.pi * 12.5 * t + rng.uniform(0, 6.28)), 0, 1) ** 2
    x += deb * bursts * np.where(ta >= 0, np.exp(-np.maximum(ta, 0) / 0.7), 0) * 0.10
    # the rubber flapping in the stream and the rim's low ring, a long tail (120-250 Hz)
    rum_env = np.where(ta >= 0, np.exp(-np.maximum(ta, 0) / 1.3), 0)
    rumble = band(rng.standard_normal(n), 110, 260)
    x += rumble * rum_env * 0.10
    x += mode(n, t0, 165, 1.2, 0.07, rng)
    # an outdoor echo: a few late reflections, darker
    wet = tilt(echo(np.zeros(n) + x, (47, 83, 131, 210, 330), (0.32, 0.24, 0.18, 0.12, 0.07)), 2000, -3)
    x = 0.65 * x + 0.35 * wet
    fade = np.clip((3.9 - t) / 0.4, 0, 1)
    return norm(band(x * fade, 25, 14500), 0.7)


def flat_loop(rng) -> np.ndarray:
    """0.74.25.24 (the maintainer: "a hiss that should not be there, and the flapping is too hard - like wood or plastic
    hitting the asphalt once a turn, not rubber that is on the asphalt all the time"): no clicks and nothing bright.
    The rubber never leaves the road: a continuous low rumble, swelling once a turn; the folded sidewall squashing
    under the rim is a soft, rounded 'whomp' (filtered noise, a slow attack), not a ringing knock."""
    n = int(SR * LOOP_S)
    t = np.arange(n) / SR
    per = 1.0 / THUMPS_PER_S
    turns = int(round(LOOP_S * THUMPS_PER_S))
    # one smooth swell per turn, each turn a little different (its time, its strength, its width); circular time
    swell = np.zeros(n)
    squash = np.zeros(n)
    for i in range(turns):
        at = i * per + rng.uniform(-0.008, 0.008)
        g = rng.uniform(0.8, 1.15)
        d = ((t - at + LOOP_S / 2) % LOOP_S) - LOOP_S / 2             # signed circular distance to this turn's hit
        w = per * rng.uniform(0.20, 0.28)
        swell += g * np.exp(-0.5 * (d / w) ** 2)                      # a wide bump: the load on the flat part
        a = np.where(d >= 0, d, 0.0)                                  # the squash: 20 ms rise, 60-90 ms fall
        squash += np.where(d >= -0.03, g * np.minimum((d + 0.03) / 0.03, 1) * np.exp(-a / rng.uniform(0.06, 0.09)), 0)
    # the body: a low rumble that is always there (the tyre on the road), swelling with each turn
    body = norm(band(rng.standard_normal(n), 40, 180), 1.0)
    x = body * (0.55 + 0.45 * swell / swell.max()) * 0.55
    # the whomp: the squashed sidewall - low noise, rounded, under 250 Hz most of it
    whomp = norm(band(rng.standard_normal(n), 55, 240), 1.0)
    x += whomp * squash / squash.max() * 0.75
    # the rubber flubbing: low-mid, soft, only around each squash
    flub = norm(band(rng.standard_normal(n), 220, 520), 1.0)
    x += flub * (0.35 + 0.65 * (squash / squash.max()) ** 1.5) * 0.42
    # a little rubber scrub on the road surface, dark and quiet, also only with the squash (no steady hiss)
    scrub = norm(tilt(band(rng.standard_normal(n), 600, 1400), 700, -6), 1.0)
    x += scrub * (squash / squash.max()) ** 2 * 0.10
    return norm(band(x, 30, 1600), 0.7)


def main():
    rng = np.random.default_rng(20261031)
    write(OUT / "blowout.wav", blowout(rng))
    if "--loop" in sys.argv:              # 0.74.25.24: not shipped (the maintainer: "the same, only more muffled"), a try only
        write(Path(sys.argv[sys.argv.index("--loop") + 1]), flat_loop(rng))
    print("written:", OUT)


if __name__ == "__main__":
    main()
