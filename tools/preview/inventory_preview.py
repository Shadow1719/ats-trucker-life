"""A picture of the in-game inventory (key I) without the game: the same layout as tools/spf-probe/inventory.hpp
draw_inventory (probe 0.8.91) - the same sizes, colours and rules - drawn with Pillow on the app's real data (a big
sleeper's storage, the real icons, the real texts). The fonts are Windows' Segoe UI, not the framework's own, so the
letters differ a little; everything else is the window as the probe draws it. Keep it in step with inventory.hpp.

    py -3 tools/preview/inventory_preview.py [background.png] [out_dir]
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from companion.cab_storage import KINDS, PIECE, SPACES  # noqa: E402
from companion.i18n import tr  # noqa: E402
from companion.needs import STOCK_TAGS, DriverNeeds, NeedsConfig  # noqa: E402

ICONS = ROOT / "companion" / "assets" / "inventory" / "gamey"
FONTS = {"bold": "segoeuib.ttf", "regular": "segoeui.ttf", "medium": "seguisb.ttf"}
EM = 1.25          # the framework's font size is the line's pixel height; Pillow's is the em

BG, EDGE, CARD, CARD_EDGE = (16, 31, 38), (58, 81, 75), (25, 45, 50), (53, 80, 73)
MINT, TEXT, DIM, CELL = (155, 230, 198), (237, 244, 242), (167, 184, 181), (20, 39, 45)
INK, RED, AMBER, OK = (18, 44, 34), (230, 90, 80), (242, 173, 46), (80, 220, 120)
STOCK_COL = {"water": (60, 125, 180), "soda": (170, 70, 70), "meal": (80, 145, 90), "snacks": (170, 120, 65),
             "coffee": (125, 88, 60), "first_aid": (175, 60, 60)}


def mix(a, b, t):
    return tuple(int(a[i] * (1 - t) + b[i] * t) for i in range(3))


def rgba(c, a=1.0):
    return (*c[:3], int(255 * max(0.0, min(1.0, a))))


class Canvas:
    def __init__(self, bg: Image.Image):
        self.img = bg.convert("RGBA")
        self.fonts = {}

    def font(self, kind, size):
        key = (kind, round(size, 1))
        if key not in self.fonts:
            self.fonts[key] = ImageFont.truetype(FONTS[kind], max(6, round(size / EM)))
        return self.fonts[key]

    def layer(self):
        return Image.new("RGBA", self.img.size, (0, 0, 0, 0))

    def put(self, layer):
        self.img = Image.alpha_composite(self.img, layer)

    def rect(self, x0, y0, x1, y1, fill=None, r=0, edge=None, w=1.0):
        lay = self.layer()
        ImageDraw.Draw(lay).rounded_rectangle([x0, y0, x1, y1], radius=r, fill=fill, outline=edge,
                                              width=max(1, round(w)) if edge else 0)
        self.put(lay)

    def line(self, x0, y0, x1, y1, col, w=1):
        lay = self.layer()
        ImageDraw.Draw(lay).line([x0, y0, x1, y1], fill=col, width=w)
        self.put(lay)

    def text_w(self, t, size, kind="regular"):
        return self.font(kind, size).getlength(t)

    def text(self, kind, size, x, y, col, t, wrap=0):
        f = self.font(kind, size)
        lay = self.layer()
        d = ImageDraw.Draw(lay)
        if wrap:
            words, lines, cur = t.split(), [], ""
            for w_ in words:
                nxt = (cur + " " + w_).strip()
                if f.getlength(nxt) > wrap and cur:
                    lines.append(cur)
                    cur = w_
                else:
                    cur = nxt
            lines.append(cur)
            for i, ln in enumerate(lines):
                d.text((x, y + i * size * 1.2), ln, font=f, fill=col)
        else:
            d.text((x, y), t, font=f, fill=col)
        self.put(lay)

    def image(self, path, x0, y0, x1, y1, turned=False, a=1.0):
        im = Image.open(path).convert("RGBA")
        if turned:
            im = im.transpose(Image.Transpose.ROTATE_270)        # a quarter clockwise, as the probe's quad
        im = im.resize((max(1, round(x1 - x0)), max(1, round(y1 - y0))), Image.LANCZOS)
        if a < 1:
            im.putalpha(im.getchannel("A").point(lambda v: int(v * a)))
        lay = self.layer()
        lay.paste(im, (round(x0), round(y0)), im)
        self.put(lay)


def icon(kind, units):
    if kind in PIECE:
        if kind == "coffee_jar":
            full = KINDS[kind].units
            q = units / full
            if 0 < units < full and q < 0.875:
                p = ICONS / f"{kind}_{75 if q >= 0.625 else 50 if q >= 0.375 else 25}.png"
                if p.is_file():
                    return p
        else:
            p = ICONS / f"{kind}_{units}.png"
            if p.is_file():
                return p
    p = ICONS / f"{kind}.png"
    return p if p.is_file() else None


def t(key, **kw):
    return tr(key, "en", **kw)


def fit(c, text, size, maxw, kind="medium"):
    """As inventory.hpp's fit(): cut to the width with "..." at the end."""
    if c.text_w(text, size, kind) <= maxw:
        return text
    while text and c.text_w(text + "...", size, kind) > maxw:
        text = text[:-1]
    return text.rstrip() + "..."


def draw(bg: Image.Image, nd: DriverNeeds, sel_uid=None, carry=None, paused=True) -> Image.Image:
    """carry = (uid, turned, space, x, y): an item in the hand over a square."""
    vw, vh = 1920, 1080
    c = Canvas(bg.resize((vw, vh), Image.LANCZOS))
    st = nd.storage
    s = max(0.7, vh / 1080)
    W, H = min(vw - 40, 1640 * s), min(vh - 40, 940 * s)
    X0, Y0, pad = (vw - W) / 2, (vh - H) / 2, 28 * s
    c.rect(0, 0, vw, vh, fill=(4, 9, 11, 130))
    hidden = {"cigarettes"}
    spaces = [{"id": sp, "label": t("inv_s_" + sp), "w": SPACES[sp].w, "h": SPACES[sp].h, "reach": SPACES[sp].reach}
              for sp in st.spaces]
    items = [i for i in st.items if i.kind not in hidden]
    at_hand, title, hint = t("inv_at_hand"), t("inv_title"), t("inv_hint")

    def button(x0, y0, x1, y1, label, primary, enabled=True):
        r = 8 * s
        if primary:
            c.rect(x0, y0, x1, y1, fill=rgba(MINT, 1 if enabled else 0.25), r=r)
        else:
            c.rect(x0, y0, x1, y1, fill=rgba(mix(CARD, BG, 0.3)), r=r, edge=rgba(CARD_EDGE), w=1.5 * s)
        fs = min(20 * s, (y1 - y0) * 0.45)
        c.text("bold", fs, (x0 + x1) / 2 - c.text_w(label, fs, "bold") / 2, (y0 + y1) / 2 - fs * 0.55,
               rgba(INK) if primary else rgba(TEXT), label)

    def pill(x, y, text, size, fill, ink):
        w = c.text_w(text, size, "bold") + size * 1.2
        h = size * 1.6
        c.rect(x, y, x + w, y + h, fill=fill, r=h / 2)
        c.text("bold", size, x + size * 0.6, y + size * 0.28, ink, text)
        return w

    # the panel and its head
    c.rect(X0, Y0, X0 + W, Y0 + H, fill=(*BG, 240), r=22 * s, edge=rgba(EDGE), w=1.2 * s)
    c.text("bold", 32 * s, X0 + pad, Y0 + pad - 4 * s, rgba(TEXT), title)
    c.text("regular", 17 * s, X0 + pad, Y0 + pad + 36 * s, rgba(DIM), hint)
    types = f"{len({i.kind for i in items})} {t('inv_types')}"
    pill(X0 + W - pad - c.text_w(types, 15 * s, "bold") - 18 * s, Y0 + pad, types, 15 * s, rgba(mix(CARD, MINT, 0.18)),
         rgba(MINT))
    FH, CY = 70 * s, Y0 + pad + 76 * s
    CB = Y0 + H - FH - 6 * s
    PW = 400 * s
    PX = X0 + W - pad - PW
    GX0, GX1 = X0 + pad, PX - 24 * s

    # the spaces: cards of squares, the squares as big as still fits
    cp, head, gap = 12 * s, 30 * s, 16 * s
    cell = 46 * s
    while cell >= 16:
        boxes, cx, cy, row_h, fits = [], GX0, CY, 0, True
        for sp in spaces:
            lw = c.text_w(sp["label"], 16 * s, "bold") + (c.text_w(at_hand, 12 * s, "bold") + 30 * s if sp["reach"] else 0)
            cw, ch = max(sp["w"] * cell, lw) + 2 * cp, head + sp["h"] * cell + cp
            if cx + cw > GX1 and cx > GX0:
                cx, cy, row_h = GX0, cy + row_h + gap, 0
            if cx + cw > GX1 + 1:
                fits = False
            boxes.append((sp, cx + cp, cy + head, cw))
            cx += cw + gap
            row_h = max(row_h, ch)
        if fits and cy + row_h <= CB:
            break
        cell -= 1
    box = {sp["id"]: (sp, x, y) for sp, x, y, _ in boxes}
    for sp, bx, by, cw in boxes:
        x0, y0 = bx - cp, by - head
        c.rect(x0, y0, x0 + cw, by + sp["h"] * cell + cp, fill=rgba(CARD), r=14 * s, edge=rgba(CARD_EDGE), w=1.2 * s)
        c.text("bold", 16 * s, x0 + cp, y0 + 7 * s, rgba(TEXT), sp["label"])
        if sp["reach"]:
            pill(x0 + cp + c.text_w(sp["label"], 16 * s, "bold") + 10 * s, y0 + 7 * s, at_hand, 12 * s, rgba(MINT, 0.18),
                 rgba(MINT))
        lay = c.layer()
        d = ImageDraw.Draw(lay)
        for gy in range(sp["h"]):
            for gx in range(sp["w"]):
                d.rounded_rectangle([bx + gx * cell + 1.5, by + gy * cell + 1.5, bx + (gx + 1) * cell - 1.5,
                                     by + (gy + 1) * cell - 1.5], radius=4 * s, fill=rgba(CELL))
        c.put(lay)

    def draw_item(it, x, y, turned, edge, edge_w, a=1.0):
        k = KINDS[it.kind]
        w, h = (k.h, k.w) if turned else (k.w, k.h)
        x0, y0, x1, y1 = x + 2.5, y + 2.5, x + w * cell - 2.5, y + h * cell - 2.5
        p = icon(it.kind, it.units)
        col = STOCK_COL.get(k.stock, (110, 112, 122))
        c.rect(x0, y0, x1, y1, fill=rgba(mix(CARD, col, 0.35 if p else 0.75), a), r=7 * s)
        if p:
            ip = min(5 * s, cell * 0.1)
            c.image(p, x0 + ip, y0 + ip, x1 - ip, y1 - ip, turned, a)
        else:
            c.text("bold", min(15 * s, cell * 0.36), x0 + 5 * s, y0 + 4 * s, rgba(TEXT, a), t("inv_a_" + it.kind))
        if it.units > 1:
            n = f"x{it.units}"
            fs = min(13 * s, cell * 0.32)
            bw = c.text_w(n, fs, "bold") + 8 * s
            c.rect(x1 - bw - 3 * s, y1 - fs * 1.5 - 3 * s, x1 - 3 * s, y1 - 3 * s, fill=(0, 0, 0, int(153 * a)), r=5 * s)
            c.text("bold", fs, x1 - bw + 1 * s, y1 - fs * 1.5 - 1 * s, rgba(TEXT, a), n)
        c.rect(x0, y0, x1, y1, r=7 * s, edge=edge, w=edge_w)

    picked = None
    if carry:
        picked = next(i for i in items if i.uid == carry[0])
    for it in items:
        if picked is not None and it.uid == picked.uid:
            continue
        sp, bx, by = box[it.space]
        sel = it.uid == sel_uid
        draw_item(it, bx + it.x * cell, by + it.y * cell, it.turned, rgba(MINT) if sel else (0, 0, 0, 90),
                  2.5 * s if sel else 1.2 * s)
    if picked is not None:
        _, turned, sp_id, tx, ty = carry
        sp, bx, by = box[sp_id]
        k = KINDS[picked.kind]
        w, h = (k.h, k.w) if turned else (k.w, k.h)
        ok = st.fits(picked.kind, sp_id, tx, ty, turned, skip=picked)
        lay = c.layer()
        d = ImageDraw.Draw(lay)
        for gy in range(max(0, ty), min(sp["h"], ty + h)):
            for gx in range(max(0, tx), min(sp["w"], tx + w)):
                d.rounded_rectangle([bx + gx * cell + 1.5, by + gy * cell + 1.5, bx + (gx + 1) * cell - 1.5,
                                     by + (gy + 1) * cell - 1.5], radius=4 * s, fill=rgba(OK if ok else RED, 0.35))
        c.put(lay)
        draw_item(picked, bx + tx * cell, by + ty * cell, turned, rgba(OK if ok else RED), 2.5 * s, 0.9)

    # in hand
    c.rect(PX, CY, PX + PW, CB, fill=rgba(CARD), r=16 * s, edge=rgba(CARD_EDGE), w=1.2 * s)
    ip = 22 * s
    c.text("bold", 13 * s, PX + ip, CY + 18 * s, rgba(MINT), t("inv_in_hand"))
    y = CY + 46 * s
    sel = next((i for i in items if i.uid == sel_uid), None)
    if sel is not None:
        k = KINDS[sel.kind]
        bh = 120 * s
        iw = min(PW - 2 * ip, bh * k.w / k.h)
        ih = iw * k.h / k.w
        ix, iy = PX + PW / 2 - iw / 2, y + (bh - ih) / 2
        p = icon(sel.kind, sel.units)
        if p:
            c.image(p, ix, iy, ix + iw, iy + ih)
        y += bh + 14 * s
        name = t("inv_k_" + sel.kind)
        c.text("bold", 26 * s, PX + PW / 2 - c.text_w(name, 26 * s, "bold") / 2, y, rgba(TEXT), name)
        y += 34 * s
        where = t("inv_s_" + sel.space) + (f"  -  {at_hand}" if SPACES[sel.space].reach else "")
        sub = (f"x{sel.units}   " if sel.units > 1 else "") + where
        c.text("regular", 16 * s, PX + PW / 2 - c.text_w(sub, 16 * s) / 2, y, rgba(DIM), sub)
        y += 34 * s
        act = t("inv_do_" + sel.kind)
        if sel.units > 0 and act != "-":
            button(PX + ip, y, PX + PW - ip, y + 50 * s, act, True)
            y += 62 * s
        pack = sel.kind in PIECE and sel.units > 0
        half = (PW - 2 * ip - 10 * s) / 2
        button(PX + ip, y, PX + ip + half if pack else PX + PW - ip, y + 40 * s, t("inv_drop"), False)
        if pack:
            button(PX + ip + half + 10 * s, y, PX + PW - ip, y + 40 * s, t("inv_unpack"), False)
        y += 54 * s
    else:
        c.text("regular", 17 * s, PX + ip, y + 40 * s, rgba(DIM), t("inv_empty"), PW - 2 * ip)
        y += 120 * s

    # restock
    c.line(PX + ip, y, PX + PW - ip, y, rgba(CARD_EDGE))
    y += 12 * s
    c.text("bold", 13 * s, PX + ip, y, rgba(MINT), t("inv_restock"))
    mm_w = 26 * s
    c.text("regular", 12 * s, PX + PW - ip - 4 * mm_w - 50 * s, y, rgba(DIM), t("inv_min"))
    c.text("regular", 12 * s, PX + PW - ip - 2 * mm_w - 22 * s, y, rgba(DIM), t("inv_max"))
    y += 22 * s
    stocks = [(tg, t("inv_" + tg), nd.total(tg), nd.target_min(tg), nd.target_max(tg)) for tg in STOCK_TAGS
              if nd.space(tg) > 0 or nd.total(tg) > 0]
    row = min(34 * s, (CB - 12 * s - y) / max(1, len(stocks)))
    for tg, label, have, mn, mx in stocks:
        if y + row > CB - 6 * s:
            break
        col = (RED if have == 0 else AMBER) if have <= mn else TEXT
        fs = min(16 * s, row * 0.5)
        have_x = PX + PW - ip - 4 * mm_w - 58 * s - 12 * s - c.text_w(str(have), fs, "bold")
        c.text("medium", fs, PX + ip, y + (row - fs) / 2 - 2 * s, rgba(TEXT),
               fit(c, label, fs, have_x - 10 * s - (PX + ip)))
        c.text("bold", fs, have_x, y + (row - fs) / 2 - 2 * s, rgba(col), str(have))
        for x, value in ((PX + PW - ip - 4 * mm_w - 58 * s, mn), (PX + PW - ip - 2 * mm_w - 24 * s, mx)):
            bh2 = row - 8 * s
            button(x, y + 4 * s, x + mm_w, y + 4 * s + bh2, "-", False)
            v = str(value)
            c.text("bold", fs, x + mm_w + 12 * s - c.text_w(v, fs, "bold") / 2, y + (row - fs) / 2 - 2 * s, rgba(TEXT), v)
            button(x + mm_w + 24 * s, y + 4 * s, x + 2 * mm_w + 24 * s, y + 4 * s + bh2, "+", False)
        y += row

    # the foot
    fy = Y0 + H - FH
    c.line(X0 + pad, fy, X0 + W - pad, fy, rgba(CARD_EDGE))
    fx = X0 + pad
    if paused:
        fx += pill(fx, fy + 20 * s, t("inv_paused"), 13 * s, rgba(MINT, 0.18), rgba(MINT)) + 14 * s
    c.text("regular", 15 * s, fx, fy + 22 * s, rgba(DIM), t("inv_moves"))
    close = t("inv_close", k="I")
    cw = max(170 * s, c.text_w(close, 18 * s, "bold") + 40 * s)
    button(X0 + W - pad - cw, fy + 14 * s, X0 + W - pad, fy + 58 * s, close, False)
    return c.img.convert("RGB")


def sample_needs() -> DriverNeeds:
    nd = DriverNeeds(NeedsConfig(grid_storage=True))
    nd.set_cabin({"water", "coffee", "soda", "snacks", "meal"}, cab="big_sleeper", source="my_truck", key="t1")
    nd.storage.add("first_aid_kit")                                    # an item of its own
    return nd


def main():
    bg_path = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "docs" / "previews"
    out.mkdir(parents=True, exist_ok=True)
    bg = Image.open(bg_path) if bg_path and bg_path.is_file() else Image.new("RGB", (1920, 1080), (40, 48, 52))
    nd = sample_needs()
    st = nd.storage
    sel = next((i for i in st.items if i.kind == "water_bottle" and SPACES[i.space].reach), st.items[0])
    draw(bg, nd, sel_uid=sel.uid).save(out / "inventory_0.74.23.21.png")
    # carrying a pack, turned, over a free spot of the floor (or wherever it fits turned)
    pack = next((i for i in st.items if i.kind in ("water_pack", "soda_pack")), None)
    if pack is not None:
        spot = None
        for sp in ("floor", "under_bunk", "overhead_1", "overhead_2", "overhead_3"):
            if sp in st.spaces:
                for y in range(SPACES[sp].h):
                    for x in range(SPACES[sp].w):
                        if spot is None and st.fits(pack.kind, sp, x, y, True, skip=pack):
                            spot = (sp, x, y)
        if spot:
            draw(bg, nd, sel_uid=pack.uid, carry=(pack.uid, True, *spot)).save(out / "inventory_0.74.23.21_turning.png")
    print(out)


if __name__ == "__main__":
    main()
