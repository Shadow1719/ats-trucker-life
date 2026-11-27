"""The pressure washer in the hands, one layer per material so it reacts to the light (docs/RULES.md 2.7).
the maintainer 2026-11-10: "cand speli partea de sus sa treaca pe celalalt grip (v2 implicit). v1 sa fie cand incerci sa speli
partea de jos. probabil ne mai trebuie unul pentru partea medie" -> three grips by where you aim:
    high =  v2 A/B/C (raised, the gun at the eye), low =  v1 A/B/C (lowered, held by the pistol grip),
    mid  =  (asked of GPT; until it comes the core uses high / low only).
Run once, the results are committed:
    python tools/art/make_washer.py
companion/assets/walk/washer_<high|low|mid>_<a|b|c>_{cloth,skin,plastic,metal}.png + washer_poses.json (the nozzle
tip in each picture, 0..1, for the spray later)."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

SRC = Path(r"C:\Users\Administrator\Desktop\Claude-GPT\from_gpt")
OUT = Path(__file__).resolve().parents[2] / "companion" / "assets" / "walk"
SIZE = 1024
SETS = {
    "high": ("REQ_126_washer_pov_v2_A.png", "REQ_126_washer_pov_v2_B.png", "REQ_126_washer_pov_v2_C.png"),
    "low": ("REQ_126_washer_pov_A.png", "REQ_126_washer_pov_B.png", "REQ_126_washer_pov_C.png"),
    "mid": ("REQ_128_washer_pov_mid_A.png", "REQ_128_washer_pov_mid_B.png", "REQ_128_washer_pov_mid_C.png"),
}


def layer(im, alpha, mask, base: bool = False):
    """One material's picture. 2026-11-10 (the maintainer: "zonele uzate sunt de fapt transparenta prin textura, si vezi prin el"):
    the materials' masks were blurred, so where two of them meet pixel by pixel (the worn rubber / metal) each layer was half
    transparent and the scene showed through both. Now the masks are hard (they add up to the whole picture) and the layer
    the core draws FIRST is the base: the whole silhouette, solid inside, so nothing behind it can show through."""
    if base:
        a = np.where(alpha >= 200, 255, alpha)
    else:
        a = np.minimum(mask.astype(float) * 255, alpha)
    out = im.copy()
    out.putalpha(Image.fromarray(a.astype("uint8")))
    return out


def cut(path: Path, stem: str) -> dict:
    im = Image.open(path).convert("RGBA").resize((SIZE, SIZE), Image.LANCZOS)
    a = np.array(im).astype(float)
    r, g, b, alpha = a[..., 0] / 255, a[..., 1] / 255, a[..., 2] / 255, a[..., 3]
    opaque = alpha > 8
    mx, mn = np.max([r, g, b], axis=0), np.min([r, g, b], axis=0)
    sat = (mx - mn) / np.maximum(mx, 1e-3)
    cloth = opaque & (b > r * 1.12) & (b >= g * 0.98)
    yellow = opaque & (r > 0.45) & (g > 0.35) & (b < g * 0.6)                 # the nozzle tip (brass / yellow)
    skin = opaque & ~cloth & ~yellow & (r > g * 1.08) & (g > b * 1.02) & (r > 0.24)
    # the lance, the fittings, the tip: bright grey only (the black gun's own highlights stay plastic; the core
    # lights plastic and metal the same, so a highlight on either side of the line never shows)
    metal = opaque & ~cloth & ~skin & (((sat < 0.12) & (mx > 0.52)) | yellow)
    plastic = opaque & ~cloth & ~skin & ~metal                                 # the gun, the grips, the hose
    for k, m in (("cloth", cloth), ("skin", skin), ("plastic", plastic), ("metal", metal)):
        layer(im, alpha, m, base=(k == "metal")).save(OUT / f"{stem}_{k}.png", optimize=True)   # metal is drawn first
    ys, xs = np.nonzero(yellow)
    tip = [round(float(xs.mean()) / SIZE, 4), round(float(ys.mean()) / SIZE, 4)] if len(xs) > 20 else None
    print(stem, {k: int(m.sum()) for k, m in (("cloth", cloth), ("skin", skin), ("plastic", plastic), ("metal", metal))}, "tip", tip)
    return {"tip": tip}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    poses: dict = {}
    for pose, files in SETS.items():
        for letter, f in zip("abc", files):
            if (SRC / f).is_file():
                poses[f"{pose}_{letter}"] = cut(SRC / f, f"washer_{pose}_{letter}")
            else:
                print("not yet:", f)
    (OUT / "washer_poses.json").write_text(json.dumps(poses, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
