"""The pre-trip clipboard's layers from the picture he chose (2026-11-09, "asta pare ok"), one per material, so it
reacts to the light (docs/RULES.md 2.7: every hand / held picture). Run once, the results are committed:
    python tools/art/make_clipboard.py [<picture>]
companion/assets/needs/insp_clip_{cloth,skin,wood,metal,paper,glow}.png + insp_clip.json (the sheet's corners).
The materials are told apart by colour: blue = cloth, grey = metal, the sheet = bright and neutral, the wood / the skin by
where they are (left of the board's edge below its middle = the hand)."""
from __future__ import annotations

import colorsys
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

SRC = Path(sys.argv[1] if len(sys.argv) > 1 else r"C:\Users\Administrator\Desktop\Claude-GPT\from_gpt\REQ_124_clipboard_pov.webp")
OUT = Path(__file__).resolve().parents[2] / "companion" / "assets" / "needs"
SIZE = 1024


def main() -> int:
    im = Image.open(SRC).convert("RGBA").resize((SIZE, SIZE), Image.LANCZOS)
    a = np.array(im).astype(float)
    rgb, alpha = a[..., :3] / 255.0, a[..., 3]
    mx, mn = rgb.max(axis=2), rgb.min(axis=2)
    sat = (mx - mn) / np.maximum(mx, 1e-3)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    opaque = alpha > 8
    # the sheet: the biggest bright neutral area
    paper = opaque & (mn > 0.76) & (sat < 0.10)
    ys, xs = np.nonzero(paper)
    pts = np.stack([xs, ys], 1).astype(float)
    tl, tr = pts[np.argmin(xs + ys)], pts[np.argmax(xs - ys)]
    br, bl = pts[np.argmax(xs + ys)], pts[np.argmin(xs - ys)]
    # the numbers below belong to this picture (fractions of its size): the sleeve at the bottom left, the clip at the top
    yy, xx = np.mgrid[0:SIZE, 0:SIZE]
    u, v = xx / SIZE, yy / SIZE
    top = tl[1] + (tr[1] - tl[1]) * (xx - tl[0]) / max(1.0, tr[0] - tl[0])     # the sheet's top edge
    paper &= yy >= top - 1
    cloth = opaque & (b > r * 1.02) & (mx < 0.62) & (u < 0.30) & (v > 0.72)
    metal = opaque & (sat < 0.30) & (u > 0.33) & (u < 0.62) & (v < 0.30) & ~paper
    # the hand: left of the board's left edge, and the thumb in front of the board (paler than the wood)
    edge = tl[0] + (bl[0] - tl[0]) * (yy - tl[1]) / max(1.0, bl[1] - tl[1]) - 36 * SIZE / 1254
    pale = b / np.maximum(r, 1e-3) > 0.52
    skin = opaque & ~paper & ~cloth & ~metal & (v > 0.40) & ((xx < edge) | ((xx < edge + 60 * SIZE / 1254) & pale))
    wood = opaque & ~paper & ~cloth & ~metal & ~skin
    OUT.mkdir(parents=True, exist_ok=True)

    def layer(name, mask):
        m = Image.fromarray((mask * 255).astype("uint8")).filter(ImageFilter.GaussianBlur(0.6))
        out = im.copy()
        out.putalpha(Image.fromarray(np.minimum(np.array(m), alpha).astype("uint8")))
        out.save(OUT / f"insp_clip_{name}.png", optimize=True)
        print(name, int(mask.sum()))

    for name, mask in (("cloth", cloth), ("skin", skin), ("wood", wood), ("metal", metal), ("paper", paper)):
        layer(name, mask)
    # the headlamp's pool of light: warm, strongest on the sheet's middle, only on the picture itself
    cx, cy = (tl[0] + br[0]) / 2, (tl[1] + br[1]) / 2
    fall = np.clip(1 - np.hypot(xx - cx, yy - cy) / (SIZE * 0.52), 0, 1) ** 1.6
    glow = np.zeros((SIZE, SIZE, 4), "uint8")
    glow[..., 0], glow[..., 1], glow[..., 2] = 255, 236, 200
    glow[..., 3] = (fall * 255 * (alpha > 8)).astype("uint8")
    Image.fromarray(glow).save(OUT / "insp_clip_glow.png", optimize=True)
    (OUT / "insp_clip.json").write_text(json.dumps({"size": SIZE, "sheet": [list(map(float, p)) for p in (tl, tr, br, bl)]}) + "\n",
                                        encoding="utf-8")
    print("sheet", tl, tr, br, bl)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
