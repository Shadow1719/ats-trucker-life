"""0.74.25.17: a recording of someone walking -> single footsteps for the walk-around (the maintainer's own sound, put on the
NAS). Finds each footfall (an energy onset), cuts ~0.32 s from just before it, fades it out, levels them, and writes
<kind>_<n>.wav (44.1 kHz mono 16-bit) into companion/assets/sounds/steps - replacing that surface's synthesised ones.

Run: python -I tools/sfx/slice_footsteps.py <recording.mp3|wav> <kind: asphalt|gravel|grass|metal> [max]"""
from __future__ import annotations

import sys
import wave
from pathlib import Path

import numpy as np

SR = 44100
OUT = Path(__file__).resolve().parents[2] / "companion" / "assets" / "sounds" / "steps"


def load(path: Path) -> np.ndarray:
    import miniaudio
    d = miniaudio.decode_file(str(path), output_format=miniaudio.SampleFormat.SIGNED16, nchannels=1, sample_rate=SR)
    return np.frombuffer(d.samples, dtype="<i2").astype(np.float64) / 32768.0


def onsets(x: np.ndarray, min_gap: float = 0.28) -> list[int]:
    win = int(0.010 * SR)
    env = np.convolve(np.abs(x), np.ones(win) / win, mode="same")
    floor = np.percentile(env, 30)
    peak = np.percentile(env, 99)
    thr = floor + (peak - floor) * 0.25
    out, last = [], -10 ** 9
    i = 0
    while i < len(env):
        if env[i] > thr and i - last > min_gap * SR:
            j = i
            while j > 0 and env[j] > floor + (thr - floor) * 0.3 and i - j < int(0.05 * SR):
                j -= 1                                    # back to where it rises
            out.append(j)
            last = i
            i += int(min_gap * SR)
        else:
            i += 1
    return out


def write(path: Path, x: np.ndarray):
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def main():
    src, kind = Path(sys.argv[1]), sys.argv[2]
    most = int(sys.argv[3]) if len(sys.argv) > 3 else 8
    x = load(src)
    pts = onsets(x)
    pre, longest = int(0.012 * SR), int(0.26 * SR)
    cuts = []                                             # (how clean, the cut): one footfall each, not the next one
    for k, p in enumerate(pts):
        a = max(0, p - pre)
        end = min(a + longest, (pts[k + 1] - int(0.01 * SR)) if k + 1 < len(pts) else a + longest, len(x))
        seg = x[a:end].copy()
        if len(seg) < int(0.12 * SR):
            continue
        win = int(0.01 * SR)
        env = np.convolve(np.abs(seg), np.ones(win) / win, mode="same")
        if np.argmax(env) > int(0.06 * SR):
            continue                                      # its loudest part is not at the start: not one clean step
        late = env[int(0.10 * SR):].max() / (env.max() + 1e-9) if len(env) > int(0.10 * SR) else 0
        cuts.append((late, seg))
    if not cuts:
        print("no clean footsteps found"); return
    # 0.74.25.22 (the maintainer: "one of them sounds hollow - like another, softer material"): keep the steps of the same
    # timbre - the spectral centroid near the median of the clean ones - then the cleanest of those
    def centroid(c):
        s_ = np.abs(np.fft.rfft(c * np.hanning(len(c))))
        f_ = np.fft.rfftfreq(len(c), 1 / SR)
        return float((s_ * f_).sum() / (s_.sum() + 1e-9))
    def low(c):
        s_ = np.abs(np.fft.rfft(c * np.hanning(len(c))))
        f_ = np.fft.rfftfreq(len(c), 1 / SR)
        return float(s_[f_ < 300].sum() / (s_.sum() + 1e-9))
    cents, lows = [centroid(c) for _l, c in cuts], [low(c) for _l, c in cuts]
    med, mlow = float(np.median(cents)), float(np.median(lows))
    alike = [t for t, ce, lo in zip(cuts, cents, lows)
             if abs(ce - med) <= 0.18 * med and lo <= mlow * 1.15 + 0.02] or cuts   # the boomy one out too
    keep = [c for _l, c in sorted(alike, key=lambda t: t[0])][:most]
    while len(keep) < most:                                # the core picks among 6: the cleanest again, a little softer
        keep.append(keep[len(keep) % max(1, len(alike))].copy() * 0.85)
    for old in OUT.glob(f"{kind}_*.wav"):
        old.unlink()
    fade_in, fade_out = int(0.004 * SR), int(0.08 * SR)
    for i, c in enumerate(keep):
        c[:fade_in] *= np.linspace(0, 1, fade_in)
        c[-fade_out:] *= np.linspace(1, 0, fade_out)
        c = c / (np.max(np.abs(c)) + 1e-9) * 0.6
        write(OUT / f"{kind}_{i}.wav", c)
    print(f"{len(pts)} footfalls found, {len(cuts)} clean, {len(keep)} written as {kind}_0..{len(keep) - 1}.wav")


if __name__ == "__main__":
    main()
