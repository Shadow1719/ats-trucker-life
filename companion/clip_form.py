"""2026-11-09 (the maintainer: "e perfect asa"): the pre-trip form printed on the clipboard's sheet, at the picture's own angle. The core
cannot turn text, so the app draws the sheet (printed words, ticks in blue pen, notes) into a picture whenever a line changes
and the core shows it as the paper layer. tools/art/make_clipboard.py made the layers and the sheet's corners."""
from __future__ import annotations

import json
from pathlib import Path

from . import res

W, H = 1000, 1400
TOP = 165                    # under the clip
INK, BLACK, RED, RULE = (28, 58, 150, 255), (40, 40, 44, 255), (190, 30, 30, 255), (150, 150, 155, 255)


def _font(names, size):
    from PIL import ImageFont
    for n in names:
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _mono(s, bold=False):
    return _font(["courbd.ttf" if bold else "cour.ttf", "DejaVuSansMono.ttf"], s)


def _pen(s):
    return _font(["Inkfree.ttf", "segoepr.ttf", "cour.ttf"], s)


def perspective(dst: list) -> tuple:
    """PIL's PERSPECTIVE coefficients: the picture's pixels -> the form's, for the sheet's four corners (TL, TR, BR, BL)."""
    import numpy as np
    src = [(0, 0), (W, 0), (W, H), (0, H)]
    rows = []
    for (x, y), (u, v) in zip(dst, src):
        rows.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        rows.append([0, 0, 0, x, y, 1, -v * x, -v * y])
    return tuple(np.linalg.solve(np.array(rows, float), np.array(src, float).reshape(8)))


def draw_form(rows: list, unit: str = "", when: str = ""):
    """rows: [{"label", "state": 0 to do / 1 ok / 2 found, "note"}] -> the flat form (transparent paper)."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    done = sum(1 for r in rows if r.get("state"))
    d.text((60, TOP), "DRIVER VEHICLE INSPECTION REPORT", font=_mono(39, True), fill=BLACK)
    d.line((60, TOP + 52, W - 60, TOP + 52), fill=BLACK, width=3)
    d.text((60, TOP + 64), "Unit:", font=_mono(29), fill=BLACK)
    d.text((160, TOP + 54), unit[:18], font=_pen(42), fill=INK)
    d.text((590, TOP + 64), "Date:", font=_mono(29), fill=BLACK)
    d.text((690, TOP + 54), when[:12], font=_pen(42), fill=INK)
    d.text((60, TOP + 112), "PRE-TRIP - each point, as you see it", font=_mono(28), fill=BLACK)
    d.text((W - 180, TOP + 108), f"{done}/{len(rows)}", font=_pen(44), fill=INK)
    d.line((60, TOP + 160, W - 60, TOP + 160), fill=BLACK, width=2)
    y = TOP + 175
    room = H - y - 90
    step = min(53, room / max(1, len(rows)))
    k = step / 53
    for i, r in enumerate(rows):
        yi = int(y)
        d.rectangle((62, yi + 8 * k, 94, yi + 40 * k), outline=BLACK, width=3)
        d.text((114, yi + 5 * k), str(r.get("label") or "")[:34], font=_mono(int(32 * k)), fill=BLACK)
        st, j = r.get("state"), (i * 37) % 7 - 3                    # a hand, not a stamp
        if st == 1:
            d.line([(66, yi + 24 * k), (77 + j * 0.4, yi + 37 * k), (102 + j, yi + 1 * k)], fill=INK, width=7, joint="curve")
        elif st == 2:
            d.line([(66, yi + 10 * k), (92, yi + 38 * k)], fill=RED, width=7)
            d.line([(92, yi + 10 * k), (66, yi + 38 * k)], fill=RED, width=7)
        if r.get("note"):
            d.text((W - 150, yi + 4 * k), str(r["note"])[:7], font=_pen(int(36 * k)), fill=RED if st == 2 else INK)
        d.line((60, yi + 49 * k, W - 60, yi + 49 * k), fill=RULE, width=1)
        y += step
    d.text((60, int(y) + 16), "Driver:", font=_mono(29), fill=BLACK)
    d.line((190, int(y) + 48, 620, int(y) + 48), fill=BLACK, width=2)
    return img


def render(rows: list, out: Path, unit: str = "", when: str = "") -> bool:
    """The paper layer with the form on it, written to out. False = no layers here (the core keeps its drawn clipboard)."""
    from PIL import Image
    try:
        meta = json.loads(res.find("assets", "needs", "insp_clip.json").read_text(encoding="utf-8"))
        paper = Image.open(res.find("assets", "needs", "insp_clip_paper.png")).convert("RGBA")
    except (OSError, ValueError):
        return False
    form = draw_form(rows, unit, when).transform(paper.size, Image.PERSPECTIVE, perspective(meta["sheet"]), Image.BICUBIC)
    # only on the sheet's own pixels: the clip and the thumb stay in front
    from PIL import ImageChops
    form.putalpha(ImageChops.multiply(form.getchannel("A"), paper.getchannel("A")))
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    Image.alpha_composite(paper, form).save(out)
    return True


from .hand_light import ambient  # noqa: E402,F401 - 2026-11-10: moved (the washer uses it too)
