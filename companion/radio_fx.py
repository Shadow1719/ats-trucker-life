"""CB radio sound: band-limited voice, a little distortion, hiss by signal strength,
dropouts on weak signals, squelch bursts at key-up / release. Pure Python (no numpy).

0.21.1: tuned against 20 minutes of real US channel-19 audio (175 transmissions):
steep cut below ~300 Hz and above ~3.5 kHz, most energy at 600-800 Hz, a presence
bump around 2.5-3 kHz, heavy compression (about 12 dB between loud and quiet parts
of a transmission), a quiet in-band hiss and no big noise burst at the end.
"""
from __future__ import annotations

import io
import math
import random
import struct
import wave
from pathlib import Path

RATE = 16000
SIGNALS = {"strong": (0.008, 0.0), "medium": (0.035, 0.02), "weak": (0.07, 0.08)}   # hiss level, dropout chance / 100 ms


def _read(path: Path) -> list[float]:
    if Path(path).suffix.lower() == ".mp3":         # voice packs (ElevenLabs); needs the miniaudio module
        try:
            import miniaudio
            d = miniaudio.decode_file(str(path), output_format=miniaudio.SampleFormat.SIGNED16,
                                      nchannels=1, sample_rate=RATE)
        except Exception:  # noqa: BLE001 - missing module or a broken file: skip the clip
            return []
        return [x / 32768.0 for x in d.samples]
    with wave.open(str(path)) as w:
        n, width, rate, ch = w.getnframes(), w.getsampwidth(), w.getframerate(), w.getnchannels()
        raw = w.readframes(n)
    if width != 2:
        return []
    s = [x / 32768.0 for x in struct.unpack(f"<{len(raw) // 2}h", raw)]
    if ch == 2:
        s = [(s[i] + s[i + 1]) / 2 for i in range(0, len(s) - 1, 2)]
    if rate != RATE:                        # nearest-sample resample, good enough for a CB speaker
        step = rate / RATE
        s = [s[int(i * step)] for i in range(int(len(s) / step))]
    return s


def _onepole(xs: list[float], fc: float, high: bool) -> list[float]:
    a = math.exp(-2 * math.pi * fc / RATE)
    out, y = [], 0.0
    for x in xs:
        y = (1 - a) * x + a * y
        out.append(x - y if high else y)
    return out


def _biquad(xs: list[float], kind: str, fc: float, q: float = 0.707, gain_db: float = 0.0) -> list[float]:
    """RBJ cookbook filter: "hp", "lp" or "peak"."""
    w = 2 * math.pi * fc / RATE
    cw, sw = math.cos(w), math.sin(w)
    al = sw / (2 * q)
    if kind == "hp":
        b0, b1, b2 = (1 + cw) / 2, -(1 + cw), (1 + cw) / 2
        a0, a1, a2 = 1 + al, -2 * cw, 1 - al
    elif kind == "lp":
        b0, b1, b2 = (1 - cw) / 2, 1 - cw, (1 - cw) / 2
        a0, a1, a2 = 1 + al, -2 * cw, 1 - al
    else:
        A = 10 ** (gain_db / 40)
        b0, b1, b2 = 1 + al * A, -2 * cw, 1 - al * A
        a0, a1, a2 = 1 + al / A, -2 * cw, 1 - al / A
    b0, b1, b2, a1, a2 = b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0
    out, x1, x2, y1, y2 = [], 0.0, 0.0, 0.0, 0.0
    for x in xs:
        y = b0 * x + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        x2, x1, y2, y1 = x1, x, y1, y
        out.append(y)
    return out


def _band(xs: list[float]) -> list[float]:
    """The CB speaker/mic band: ~400 Hz - 3.5 kHz, steep, with a 2.8 kHz presence bump."""
    for _ in range(2):
        xs = _biquad(xs, "hp", 420)
        xs = _biquad(xs, "lp", 3500)
    xs = _biquad(xs, "peak", 700, 0.8, 3.0)
    return _biquad(xs, "peak", 2800, 1.0, 9.0)


def _compress(xs: list[float], target: float = 0.5) -> list[float]:
    """Fast AGC like a CB mic preamp: loud and quiet syllables end up close."""
    env, out = 1e-4, []
    att, rel = math.exp(-1 / (0.004 * RATE)), math.exp(-1 / (0.06 * RATE))
    for x in xs:
        v = abs(x)
        env = att * env + (1 - att) * v if v > env else rel * env + (1 - rel) * v
        g = min(8.0, target / max(env, 0.02))
        out.append(x * g)
    return out


def _noise(n: int, rng: random.Random, level: float) -> list[float]:
    lp, out = 0.0, []
    for _ in range(n):
        lp += 0.45 * (rng.uniform(-1, 1) - lp)          # softer than white: radio hiss
        out.append(lp * level)
    return out


def squelch(rng: random.Random, seconds: float | None = None, level: float = 0.12) -> list[float]:
    n = int((seconds or rng.uniform(0.06, 0.15)) * RATE)
    burst = _band(_noise(n, rng, level * 3))
    for i in range(min(40, n)):                          # key click
        burst[i] += 0.3 * (1 - i / 40) * (1 if i % 2 else -1)
    fade = int(0.04 * RATE)
    for i in range(max(0, n - fade), n):
        burst[i] *= (n - i) / fade
    return burst


def silence(seconds: float) -> list[float]:
    return [0.0] * int(seconds * RATE)


def radio(voice: list[float], rng: random.Random, signal: str = "medium", drive: float = 1.6) -> list[float]:
    hiss, drop = SIGNALS.get(signal, SIGNALS["medium"])
    x = _compress(_band(voice))
    peak = max((abs(v) for v in x), default=0) or 1.0
    x = [math.tanh(drive * v / peak) * 0.75 for v in x]     # normalise + soft clip
    x = _biquad(x, "lp", 3500)                               # the clipping's overtones stay in the band
    n = len(x)
    noise = _band(_noise(n, rng, hiss * 3))
    flutter_hz, flutter = rng.uniform(0.3, 1.2), (0.15 if signal == "weak" else 0.05)
    out = []
    block = int(0.1 * RATE)
    gate = 1.0
    for i in range(n):
        if i % block == 0:
            gate = 0.05 if rng.random() < drop else 1.0
        amp = gate * (1 - flutter + flutter * math.sin(2 * math.pi * flutter_hz * i / RATE))
        out.append(x[i] * amp + noise[i] * (2.5 if gate < 1 else 1.0))
    return out


def transmission_samples(voice: list[float], rng: random.Random, signal: str = "medium") -> list[float]:
    """Like transmission(), for a voice already in memory (several clips joined)."""
    body = radio(voice, rng, signal) if voice else _band(_noise(int(rng.uniform(0.4, 1.2) * RATE), rng, 0.5))
    return squelch(rng) + body + squelch(rng, rng.uniform(0.04, 0.1), 0.05)


def transmission(voice_wav: Path | None, rng: random.Random, signal: str = "medium") -> list[float]:
    """Key-up burst, the voice through the radio, release burst."""
    voice = _read(voice_wav) if voice_wav else []
    body = radio(voice, rng, signal) if voice else _band(_noise(int(rng.uniform(0.4, 1.2) * RATE), rng, 0.5))
    return squelch(rng) + body + squelch(rng, rng.uniform(0.04, 0.1), 0.05)


def clean(voice_wav: Path | None) -> list[float]:
    """A voice without the radio (the player's driver in the cab), at a level close to the transmissions."""
    voice = _read(voice_wav) if voice_wav else []
    peak = max((abs(v) for v in voice), default=0) or 1.0
    return [v / peak * 0.7 for v in voice]


def to_wav(samples: list[float], volume: float = 1.0) -> bytes:
    pcm = struct.pack(f"<{len(samples)}h", *(max(-32767, min(32767, int(s * volume * 32767))) for s in samples))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)
    return buf.getvalue()
