"""0.74.25.19: the cab's own sounds from the maintainer's recordings (Pixabay, THIRD_PARTY_NOTICES.md) - cut by time into
companion/assets/sounds/cab: the driver's door opening / shutting, the seat belt off / on. Run: python -I tools/sfx/cut_clips.py"""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SR = 44100
ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "tools" / "sfx" / "sources"
OUT = ROOT / "companion" / "assets" / "sounds" / "cab"
DOOR = "freesound_community-opening-closing-car-truck-vehicle-door-101969.mp3"
BELT = "freesound_community-061486_seat-belt-unbuckle-amp-buckling-80281.mp3"
HUM = "freesound_community-refrigerator-hum-28604.mp3"
MW = "freesound_community-microwave-sound-63730.mp3"
PANE = "freesound_community-knocking-on-glass-pane-98196.mp3"
GLASS = "freesound_community-knocking-on-a-window-or-glass-32771.mp3"
DOOR_K = "universfield-door-knock-291150.mp3"
DOOR_FAST = "universfield-fast-knocking-on-door-352704.mp3"
# (out name, source, from s, to s) - read off the loudness of each recording (0.1 s steps)
CLIPS = (("door_open", DOOR, 1.30, 3.00), ("door_close", DOOR, 6.20, 7.60),
         ("belt_off", BELT, 0.30, 2.60), ("belt_on", BELT, 3.90, 6.00),
         # the flat tyre rolling (a seamless loop; 5 thumps a second as recorded). 0.74.25.24: back to the recording
         # (the maintainer: our synthesised loop sounded "the same, only more muffled") until a better one; the pop is ours
         # (tools/sfx/make_tyre.py)
         ("tyre/flat_loop", "flat_rolling.mp3", 2.00, 9.00),
         # 0.74.25.25: the cab kitchen (Pixabay, freesound_community): the fridge running (a loop while it is open), the
         # microwave - its door and buttons, running (a loop while it cooks), stopping
         ("kitchen/fridge_hum", HUM, 6.00, 26.00), ("kitchen/microwave_start", MW, 1.60, 7.50),
         ("kitchen/microwave_run", MW, 9.00, 21.00), ("kitchen/microwave_end", MW, 22.00, 26.00),
         # 0.74.25.56: a knock at the window / the door before a guard / an officer talks (the maintainer 2026-11-01, Pixabay:
         # freesound_community, universfield) - a short one (awake in the seat), bursts (standing / eating), insistent
         ("knock/glass_2", PANE, 0.25, 1.15), ("knock/glass_4", PANE, 0.25, 2.30),
         ("knock/glass_burst_a", GLASS, 0.60, 2.60), ("knock/glass_burst_b", GLASS, 5.70, 6.90),
         ("knock/glass_burst_c", GLASS, 9.25, 11.50), ("knock/glass_burst_d", GLASS, 13.90, 15.90),
         ("knock/glass_burst_e", GLASS, 19.95, 20.90),
         ("knock/door_4", DOOR_K, 0.05, 1.20), ("knock/door_fast", DOOR_FAST, 0.05, 1.85))
LOOPS = {"tyre/flat_loop", "kitchen/fridge_hum", "kitchen/microwave_run"}


def load(path: Path) -> np.ndarray:
    import miniaudio
    d = miniaudio.decode_file(str(path), output_format=miniaudio.SampleFormat.SIGNED16, nchannels=1, sample_rate=SR)
    return np.frombuffer(d.samples, dtype="<i2").astype(np.float64) / 32768.0


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    cache = {}
    for name, src, a, b in CLIPS:
        x = cache.setdefault(src, load(SRC / src))
        c = x[int(a * SR):int(b * SR)].copy()
        if name in LOOPS:                                  # the end blended into the start: no click at the seam
            xf = int(0.25 * SR)
            ramp = np.linspace(0, 1, xf)
            c[:xf] = c[:xf] * ramp + c[-xf:] * (1 - ramp)
            c = c[:-xf]
        else:
            fi, fo = int(0.01 * SR), int(0.12 * SR)
            c[:fi] *= np.linspace(0, 1, fi)
            c[-fo:] *= np.linspace(1, 0, fo)
        c = c / (np.max(np.abs(c)) + 1e-9) * 0.7
        (OUT / f"{name}.wav").parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(OUT / f"{name}.wav"), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes((np.clip(c, -1, 1) * 32767).astype("<i2").tobytes())
        print(name, f"{len(c) / SR:.2f} s")


if __name__ == "__main__":
    main()
