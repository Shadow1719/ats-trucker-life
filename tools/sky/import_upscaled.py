"""the maintainer's own upscaled storm skies -> the sky textures folder (Settings > Weather > Sky textures folder).

2026-11-02: the maintainer upscaled our 4k pairs himself (Topaz Gigapixel, 6x -> 24576 x 6144 PNG, exported the way
upscale_skies.to_png does: clip 0..1, ^(1/2.2), no padding). This takes those PNGs and writes what upscale_skies.py would:
A and B at 16k (16384 x 4096) BC6H, B made identical to A outside the funnel (the 4k mask), the gradual steps and the
times of day at 8k BC6H, a .tobj for each.

    py -3 tools/sky/import_upscaled.py --src "\\\\192.0.2.1\\AI\\skies\\1st run" --out C:\\sky16k
        --texconv C:\\ade\\tools-texconv\\texconv.exe [--steps 9] [--pairs sky_storm sky_storm2]

A PNG is found by its pair name: <pair>_a*.png / <pair>_b*.png (e.g. "sky_storm2_a-gigapixel-standard v2-6x.png").
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from upscale_skies import GAMMA, fade_steps, funnel_mask, make_tobj, read_rgb9e5, relight, resize, to_bc6h  # noqa: E402

Image.MAX_IMAGE_PIXELS = None
ASSETS = Path(__file__).resolve().parents[2] / "companion" / "assets" / "sky"
W, H = 16384, 4096


def find_png(src: Path, n: str, x: str) -> Path:
    hits = sorted(p for p in src.glob(f"{n}_{x}*.png") if p.name[len(n) + 2:len(n) + 3] in ("", "-", "_", "."))
    if not hits:
        raise SystemExit(f"no {n}_{x}*.png in {src}")
    return hits[0]


def load(path: Path) -> np.ndarray:
    """The PNG at 16k, linear light (the 8-bit trip undone)."""
    im = Image.open(path).convert("RGB")
    if im.size != (W, H):
        im = im.resize((W, H), Image.LANCZOS)                 # 6x -> the game's largest sky (in 8 bit: cheap)
    return (np.asarray(im, dtype=np.float32) / 255.0) ** GAMMA


def do_pair(n: str, a: argparse.Namespace, tmp: Path) -> None:
    print(f"\n== {n}", flush=True)
    big = {x: load(find_png(a.src, n, x)) for x in "ab"}
    a4, b4 = read_rgb9e5(ASSETS / f"{n}_a.dds"), read_rgb9e5(ASSETS / f"{n}_b.dds")
    m = funnel_mask(a4, b4, W, H)
    big["b"] = big["a"] + m * (big["b"] - big["a"])          # identical outside the tornado
    del m
    tpl = (ASSETS / f"{n}_a.tobj").read_bytes()
    for x in "ab":
        to_bc6h(a.texconv, big[x], f"{n}_{x}", tmp, a.out)
        (a.out / f"{n}_{x}.tobj").write_bytes(make_tobj(tpl, f"{n}_{x}"))
    a8, b8 = resize(big["a"], W // 2, H // 2), resize(big["b"], W // 2, H // 2)
    del big
    for t in fade_steps(a.steps):
        name = f"{n}_f{t}"
        to_bc6h(a.texconv, a8 + (b8 - a8) * (t / 100.0), name, tmp, a.out)
        (a.out / f"{name}.tobj").write_bytes(make_tobj(tpl, name))
    for bnd in ("g", "t", "n"):                              # the times of day, at 8k
        la, lb = relight(a8, bnd), relight(b8, bnd)
        for x, rgb in (("a", la), ("b", lb)):
            to_bc6h(a.texconv, rgb, f"{n}_{x}_{bnd}", tmp, a.out)
            (a.out / f"{n}_{x}_{bnd}.tobj").write_bytes(make_tobj(tpl, f"{n}_{x}_{bnd}"))
        if bnd == "g":
            for t in fade_steps(a.steps):
                name = f"{n}_f{t}_g"
                to_bc6h(a.texconv, la + (lb - la) * (t / 100.0), name, tmp, a.out)
                (a.out / f"{name}.tobj").write_bytes(make_tobj(tpl, name))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--texconv", type=Path, required=True)
    ap.add_argument("--steps", type=int, default=9)
    ap.add_argument("--pairs", nargs="*", default=["sky_storm", "sky_storm2", "sky_storm3"])
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    tmp = a.out / "_tmp"
    tmp.mkdir(exist_ok=True)
    try:
        for n in a.pairs:
            do_pair(n, a, tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\ndone: {a.out}")


if __name__ == "__main__":
    main()
