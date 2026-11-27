"""The fuel nozzle in the hand, three variants ( rear A/B/C, the maintainer: "le putem folosi la diferite benzinarii"), one layer per material so it reacts to the
light (docs/RULES.md 2.7). The rubber is stored neutral: the core tints it per chain. Run once, the results are committed:
    python tools/art/make_nozzle.py
companion/assets/needs/nozzle_<a|b|c>_{cloth,skin,rubber,metal}.png"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

SRC = Path(r"C:\Users\Administrator\Desktop\Claude-GPT\from_gpt")
OUT = Path(__file__).resolve().parents[2] / "companion" / "assets" / "needs"
SIZE = 1024
NEUTRAL_GAIN = 1.75         # the green boot's own brightness, lifted: the core multiplies it by the chain's colour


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


def cut(name: str, path: Path):
    im = Image.open(path).convert("RGBA").resize((SIZE, SIZE), Image.LANCZOS)
    a = np.array(im).astype(float)
    r, g, b, alpha = a[..., 0] / 255, a[..., 1] / 255, a[..., 2] / 255, a[..., 3]
    opaque = alpha > 8
    mx, mn = np.max([r, g, b], axis=0), np.min([r, g, b], axis=0)
    sat = (mx - mn) / np.maximum(mx, 1e-3)
    cloth = opaque & (b > r * 1.12) & (b >= g * 0.98)
    rubber = opaque & (g > r * 1.06) & (g > b * 1.04) & (sat > 0.10)
    skin = opaque & ~cloth & ~rubber & (r > g * 1.08) & (g > b * 1.02) & (r > 0.24)
    metal = opaque & ~cloth & ~rubber & ~skin
    layers = {"cloth": layer(im, alpha, cloth), "skin": layer(im, alpha, skin), "metal": layer(im, alpha, metal, base=True)}   # drawn first
    grey = np.clip((0.25 * r + 0.65 * g + 0.10 * b) * NEUTRAL_GAIN * 255, 0, 255).astype("uint8")
    n = np.stack([grey, grey, grey, np.minimum(rubber.astype(float) * 255, alpha).astype("uint8")], axis=2)
    layers["rubber"] = Image.fromarray(n, "RGBA")
    OUT.mkdir(parents=True, exist_ok=True)
    for k, v in layers.items():
        v.save(OUT / f"nozzle_{name}_{k}.png", optimize=True)
    print(name, {k: int(m.sum()) for k, m in (("cloth", cloth), ("skin", skin), ("rubber", rubber), ("metal", metal))})
    return layers


def preview(all_layers, out: Path):
    tints = {"a": (0.42, 0.72, 0.48), "b": (0.80, 0.22, 0.20), "c": (0.20, 0.34, 0.75)}
    sheet = Image.new("RGB", (SIZE // 2 * 3, SIZE // 2), (70, 74, 82))
    for i, (k, ls) in enumerate(all_layers.items()):
        c = Image.new("RGBA", (SIZE, SIZE), (70, 74, 82, 255))
        for nm in ("metal", "cloth", "skin"):
            c.alpha_composite(ls[nm])
        ru = np.array(ls["rubber"]).astype(float)
        for j, t in enumerate(tints[k]):
            ru[..., j] = np.clip(ru[..., j] * t, 0, 255)
        c.alpha_composite(Image.fromarray(ru.astype("uint8"), "RGBA"))
        sheet.paste(c.convert("RGB").resize((SIZE // 2, SIZE // 2), Image.LANCZOS), (i * SIZE // 2, 0))
    sheet.save(out)


def main() -> int:
    ls = {}
    for name, f in (("a", "REQ_125_nozzle_pov_rear_A.png"), ("b", "REQ_125_nozzle_pov_rear_B.png"), ("c", "REQ_125_nozzle_pov_rear_C.png")):
        ls[name] = cut(name, SRC / f)
    preview(ls, Path(r"C:\ade\research\pumps\nozzle_preview.jpg"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
