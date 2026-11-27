"""Measure screenshots the way GPT measured the three reference pictures for  (2026-10-28), so a capture from
the game can be compared with the targets in numbers instead of by eye.

    py -3 tools/research/frame_metrics.py <image> [<image> ...] [--box x0 y0 x1 y1] [--road x0 y0 x1 y1] [--csv out.csv]

Per image (sRGB-decoded luma Y = .2126 R + .7152 G + .0722 B on linear values): Y percentiles 1 / 5 / 50 / 95 / 99,
the HSV saturation median on the coded RGB ((max - min) / max, 0 for black), the share of pixels with a channel at
255 (clipped), the share with Y below .005 (crushed), and the sRGB medians of a road box (fractions of the frame; the
default is the road ahead of the hood). --box crops the frame first (fractions), to keep overlays and the app's window
out of the numbers. The references are GPT's measurements of the maintainer's pictures (/screenshot_metrics.csv): the
vanilla promo shot, the Snowymoon target and the Ford F-Max target. Nothing here is colorimetric truth - different
scenes, weather and cameras - it is the same ruler applied to everything."""
import argparse
import csv
import sys
from pathlib import Path

import numpy as np
from PIL import Image

REFERENCES = {                       # name: (Y p1, p5, p50, p95, p99, HSV S median, % clipped, % below .005)
    "vanilla promo": (0.000304, 0.004717, 0.217216, 0.764720, 0.881610, 0.2661, 0.556, 5.09),
    "snowymoon target": (0.002736, 0.014843, 0.210976, 0.607303, 0.650039, 0.0583, 0.0, 2.41),
    "f-max target": (0.000911, 0.002948, 0.110190, 0.355056, 0.508996, 0.1368, 0.0, 7.44),
}
COLUMNS = ("file", "w", "h", "Y_p01", "Y_p05", "Y_p50", "Y_p95", "Y_p99", "HSV_S_median", "pct_clipped", "pct_Y_below_0.005",
           "road_R", "road_G", "road_B")


def srgb_to_linear(c):
    c = c / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def crop(a, box):
    h, w = a.shape[:2]
    x0, y0, x1, y1 = box
    return a[int(y0 * h):max(int(y1 * h), int(y0 * h) + 1), int(x0 * w):max(int(x1 * w), int(x0 * w) + 1)]


def measure(path, box=None, road=(0.35, 0.80, 0.65, 0.95)):
    a = np.asarray(Image.open(path).convert("RGB"))
    if box:
        a = crop(a, box)
    h, w = a.shape[:2]
    lin = srgb_to_linear(a.astype(np.float64))
    y = lin[..., 0] * 0.2126 + lin[..., 1] * 0.7152 + lin[..., 2] * 0.0722
    p = np.percentile(y, (1, 5, 50, 95, 99))
    mx = a.max(axis=2).astype(np.float64)
    mn = a.min(axis=2).astype(np.float64)
    s = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1), 0.0)
    clipped = 100.0 * np.mean(mx >= 255)
    crushed = 100.0 * np.mean(y < 0.005)
    r = crop(a, road)
    med = np.median(r.reshape(-1, 3), axis=0)
    return {"file": Path(path).name, "w": w, "h": h, "Y_p01": p[0], "Y_p05": p[1], "Y_p50": p[2], "Y_p95": p[3], "Y_p99": p[4],
            "HSV_S_median": float(np.median(s)), "pct_clipped": clipped, "pct_Y_below_0.005": crushed,
            "road_R": med[0] / 255, "road_G": med[1] / 255, "road_B": med[2] / 255}


def row(name, v):
    return f"{name:<28} {v[0]:.6f} {v[1]:.6f} {v[2]:.6f} {v[3]:.6f} {v[4]:.6f}  {v[5]:.4f}  {v[6]:6.2f}  {v[7]:6.2f}"


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("images", nargs="+")
    ap.add_argument("--box", nargs=4, type=float, metavar=("X0", "Y0", "X1", "Y1"), help="crop (fractions) before measuring")
    ap.add_argument("--road", nargs=4, type=float, default=(0.35, 0.80, 0.65, 0.95), metavar=("X0", "Y0", "X1", "Y1"))
    ap.add_argument("--csv", help="append the rows to this CSV (GPT's columns)")
    a = ap.parse_args(argv)
    print(f"{'':<28} {'Y p1':>8} {'p5':>8} {'p50':>8} {'p95':>8} {'p99':>8}  {'S med':>6}  {'clip%':>6}  {'dark%':>6}")
    for name, v in REFERENCES.items():
        print(row(name, v))
    print("-" * 110)
    rows = []
    for img in a.images:
        m = measure(img, a.box, tuple(a.road))
        rows.append(m)
        v = (m["Y_p01"], m["Y_p05"], m["Y_p50"], m["Y_p95"], m["Y_p99"], m["HSV_S_median"], m["pct_clipped"], m["pct_Y_below_0.005"])
        print(row(m["file"][:28], v) + f"   road sRGB {m['road_R']:.3f} {m['road_G']:.3f} {m['road_B']:.3f}  ({m['w']}x{m['h']})")
        # the distance to each reference on the three dials that matter: midtone, highlight roll-off, saturation
        d = {k: abs(m["Y_p50"] - r[2]) / 0.2 + abs(m["Y_p99"] - r[4]) / 0.4 + abs(m["HSV_S_median"] - r[5]) / 0.2 for k, r in REFERENCES.items()}
        near = min(d, key=d.get)
        print(f"{'':<28} nearest: {near} (midtone {m['Y_p50'] - REFERENCES[near][2]:+.3f}, p99 {m['Y_p99'] - REFERENCES[near][4]:+.3f}, "
              f"saturation {m['HSV_S_median'] - REFERENCES[near][5]:+.3f})")
    if a.csv:
        new = not Path(a.csv).exists()
        with open(a.csv, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=COLUMNS)
            if new:
                w.writeheader()
            for m in rows:
                w.writerow(m)
        print("appended to", a.csv)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
