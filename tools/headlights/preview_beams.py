"""Headlight beam + flare preview (the maintainer 2026-10-27: "draw me how they would look in game").

Our own beam math, nothing taken from Better Flares or other mods: each beam is a hot spot (a Gaussian in
horizontal/vertical degrees) plus a wide spill, cut by a soft sigmoid along the cutoff line. NA (SAE-style) low beam
= a soft, nearly flat cutoff; ECE low beam = a sharp cutoff with the 15 degree step rising to the right. The road is
lit physically (I / d^2 * cos), seen from the driver's eye of a US truck. The flare panels are the lamps seen from
an oncoming car: core + halo + faint star streaks, dry and on a wet road.

Out: one contact sheet PNG. Run: py -3 tools/headlights/preview_beams.py <out.png>
"""
from __future__ import annotations

import math
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H = 960, 540
EYE = np.array([-0.55, 2.55, -2.2])          # driver's eye (left seat), metres; lamps at z = 0
LAMPS = [np.array([-0.95, 1.12, 0.0]), np.array([0.95, 1.12, 0.0])]
LED = np.array([1.0, 0.96, 0.90])            # light colour (a warm LED white)
CURVE = 0.00045                              # the road bends gently right: x offset = CURVE * z^2


def _sig(x):
    return 1.0 / (1.0 + np.exp(np.clip(x, -60, 60)))


def beam(kind: str, h, v):
    """Luminous intensity (cd) of ONE lamp toward horizontal h / vertical v degrees (h > 0 = right)."""
    def spot(pk, h0, v0, sh, sv):
        return pk * np.exp(-((h - h0) ** 2) / (2 * sh * sh) - ((v - v0) ** 2) / (2 * sv * sv))
    if kind == "na_low":
        vc = -0.5 + 0.35 * _sig(-(h - 1.0) / 0.8)            # nearly flat, slightly higher on the right
        lit = spot(21000, 2.0, -1.6, 4.2, 1.3) + spot(4200, 0, -3.5, 16, 3.5) + spot(900, 0, -8, 30, 6)
        return lit * (_sig((v - vc) / 0.32) * 0.985 + 0.015)
    if kind == "ece_low":
        elbow = np.clip(h, 0, None) * math.tan(math.radians(15))
        vc = -0.57 + np.minimum(elbow, 1.45)                  # flat on the left, the 15 deg step to the right
        lit = spot(30000, 1.6, -1.1, 3.6, 1.0) + spot(5200, 2, -3.0, 19, 3.0) + spot(900, 0, -8, 32, 6)
        return lit * (_sig((v - vc) / 0.11) * 0.992 + 0.008)
    if kind == "high":
        return beam("na_low", h, v) + spot(72000, 0, 0.2, 4.6, 2.0) + spot(9000, 0, 0, 17, 4.5)
    raise ValueError(kind)


def _rays(pitch_deg=-2.6, fov_deg=62):
    f = (W / 2) / math.tan(math.radians(fov_deg / 2))
    xs, ys = np.meshgrid(np.arange(W) - W / 2 + 0.5, H / 2 - np.arange(H) - 0.5)
    d = np.stack([xs, ys, np.full_like(xs, f)], -1)
    p = math.radians(pitch_deg)
    y2 = d[..., 1] * math.cos(p) + d[..., 2] * math.sin(p)
    z2 = -d[..., 1] * math.sin(p) + d[..., 2] * math.cos(p)
    d = np.stack([d[..., 0], y2, z2], -1)
    return d / np.linalg.norm(d, axis=-1, keepdims=True), f


def _project(pt, f, pitch_deg=-2.6):
    r = pt - EYE
    p = math.radians(pitch_deg)
    y = r[1] * math.cos(p) - r[2] * math.sin(p)
    z = r[1] * math.sin(p) + r[2] * math.cos(p)
    return W / 2 + f * r[0] / z, H / 2 - f * y / z, z


def illum(kind, px, py, pz, nrm):
    """Illuminance (lux) at world points from both lamps, surface normal nrm (unit, broadcast)."""
    e = 0.0
    for L in LAMPS:
        dx, dy, dz = px - L[0], py - L[1], pz - L[2]
        d2 = dx * dx + dy * dy + dz * dz
        d = np.sqrt(d2)
        h = np.degrees(np.arctan2(dx, dz))
        v = np.degrees(np.arctan2(dy, np.sqrt(dx * dx + dz * dz)))
        cosi = np.clip(-(dx * nrm[0] + dy * nrm[1] + dz * nrm[2]) / d, 0, 1)
        e = e + beam(kind, h, v) * cosi / d2 * (dz > 0.3)
    return e


def tone(lum, k=1.6):
    x = lum * k
    return np.clip((x / (1 + x)) ** (1 / 2.2), 0, 1)


def road_panel(kind: str, wet=False):
    d, f = _rays()
    t = np.where(d[..., 1] < -1e-4, -EYE[1] / np.minimum(d[..., 1], -1e-4), np.inf)
    px, pz = EYE[0] + d[..., 0] * t, EYE[2] + d[..., 2] * t
    pz = np.where(np.isfinite(pz), pz, 1e6)
    px = np.where(np.isfinite(px), px, 0)
    u = px - CURVE * np.clip(pz, 0, None) ** 2                      # across the (curved) road
    ground = np.isfinite(t) & (pz < 600)
    rho = np.full(u.shape, 0.065)                                  # asphalt
    col = np.ones(u.shape + (3,))
    grass = (u < -6.2) | (u > 4.1)
    shoulder = ((u > 1.95) & (u <= 4.1)) | ((u >= -6.2) & (u < -5.65))
    rho[shoulder] = 0.09
    rho[grass] = 0.10
    col[grass] = [0.55, 0.75, 0.45]
    yel = (np.abs(u + 1.85) < 0.06) | (np.abs(u + 1.70) < 0.06)    # double yellow center line
    wht = (np.abs(u - 1.85) < 0.08) | ((np.abs(u + 5.55) < 0.08))
    rho[yel] = 0.30
    col[yel] = [1.0, 0.82, 0.30]
    rho[wht] = 0.38
    if wet:
        rho = rho * 0.55
    e = np.where(ground, illum(kind, px, np.zeros_like(px), pz, (0, 1, 0)), 0)
    lum = rho * e / math.pi
    img = tone(lum)[..., None] * col * LED
    sky = np.clip((d[..., 1] + 0.05) * 3, 0, 1)[..., None]
    night = np.array([0.012, 0.016, 0.030]) * (1 - sky) + np.array([0.004, 0.006, 0.014]) * sky
    img = np.where(ground[..., None], img + 0.004, night)
    # a faint tree line on the horizon
    hy = _project(np.array([0, 0, 600.0]), f)[1]
    rows = np.arange(H)[:, None]
    tl = (rows > hy - 6 - 4 * np.abs(np.sin(np.arange(W) * 0.07))[None, :]) & (rows < hy)
    img[tl] = [0.006, 0.008, 0.010]
    im = Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8))
    dr = ImageDraw.Draw(im)
    for z in range(15, 400, 25):                                  # reflective posts on the right shoulder
        x = 3.4 + CURVE * z * z
        top = np.array([x, 1.1, float(z)])
        sx, sy, sz = _project(top, f)
        if sz < 1:
            continue
        e = illum(kind, np.array([x]), np.array([1.0]), np.array([float(z)]), (0, 0, -1))[0]
        c = tone(np.array([e * 0.35]), 1.6)[0]
        w = max(1, int(600 / sz))
        bx, by, _ = _project(np.array([x, 0, float(z)]), f)
        dr.rectangle([sx - w * 0.3, sy, sx + w * 0.3, by], fill=(20, 20, 22))
        dr.rectangle([sx - w * 0.3, sy, sx + w * 0.3, sy + w * 0.9],
                     fill=(int(255 * c), int(255 * c * 0.98), int(255 * c * 0.95)))
    for z in range(30, 400, 40):                                   # a sign on the left side, by the oncoming lane
        if z != 110:
            continue
        x = -7.5 + CURVE * z * z
        e = illum(kind, np.array([x]), np.array([2.4]), np.array([float(z)]), (0, 0, -1))[0]
        c = tone(np.array([e * 0.35]), 1.6)[0]
        a = _project(np.array([x - 0.6, 3.0, float(z)]), f)
        b = _project(np.array([x + 0.6, 1.8, float(z)]), f)
        dr.rectangle([a[0], a[1], b[0], b[1]], fill=(int(30 + 200 * c), int(110 * c + 25), int(60 * c + 20)))
    return im


def wall_panel(kinds=("na_low", "ece_low")):
    """A wall 10 m ahead, the heat of the light on it, with a 1 m grid and the H/V lines through the lamps' height."""
    out = Image.new("RGB", (W, H))
    for i, kind in enumerate(kinds):
        hh = H // len(kinds)
        xs, ys = np.meshgrid(np.linspace(-9, 9, W), np.linspace(4.2, -0.2, hh))
        e = illum(kind, xs, ys, np.full_like(xs, 10.0), (0, 0, -1))
        x = np.clip(np.log10(np.maximum(e, 0.05)) / 2.7, 0, 1)    # 1 .. 500 lux, log
        heat = np.stack([np.clip(x * 1.7, 0, 1), np.clip(x * 1.5 - 0.35, 0, 1), np.clip(x * 2.2 - 1.3, 0, 1)], -1)
        part = Image.fromarray((heat * 255).astype(np.uint8))
        dr = ImageDraw.Draw(part)
        for gx in range(-9, 10):
            X = (gx + 9) / 18 * (W - 1)
            dr.line([X, 0, X, hh], fill=(60, 60, 70))
        for gy in range(0, 5):
            Y = (4.2 - gy) / 4.4 * (hh - 1)
            dr.line([0, Y, W, Y], fill=(60, 60, 70))
        Y = (4.2 - 1.12) / 4.4 * (hh - 1)
        dr.line([0, Y, W, Y], fill=(120, 200, 255), width=1)
        dr.line([W / 2, 0, W / 2, hh], fill=(120, 200, 255), width=1)
        out.paste(part, (0, i * hh))
    return out


def _glow(img, x, y, rgb, core, halo, amp, streaks=0, sl=0.0, rot=0.0):
    hh, ww = img.shape[:2]
    yy, xx = np.mgrid[0:hh, 0:ww]
    dx, dy = xx - x, yy - y
    r2 = dx * dx + dy * dy
    g = amp * (np.exp(-r2 / (2 * core * core)) * 4.0 + np.exp(-r2 / (2 * halo * halo)) * 0.55
               + np.exp(-r2 / (2 * (halo * 3.5) ** 2)) * 0.10)
    if streaks:
        ang = np.arctan2(dy, dx) + rot
        r = np.sqrt(r2) + 1e-3
        spike = np.abs(np.cos(ang * streaks / 2)) ** 160 * np.exp(-r / sl) * 0.05
        g = g + amp * spike
    img += g[..., None] * np.asarray(rgb)[None, None, :]


def flare_panel(wet=False, style="ours"):
    img = np.zeros((H, W, 3))
    yy = np.arange(H)[:, None] / H
    img += (np.array([0.010, 0.013, 0.024]) * (1 - yy)[..., None]) + np.array([0.008, 0.008, 0.009]) * (yy > 0.55)[..., None]
    hor = int(H * 0.55)
    # the oncoming truck at ~45 m: two headlights, a row of amber clearance lights on the roof, amber side markers
    cx, base, sc = W * 0.40, hor + 14, 1.0
    lights = [(cx - 34, base, LED, 2.6, 13, 1.0, True), (cx + 34, base, LED, 2.6, 13, 1.0, True)]
    for k in range(5):
        lights.append((cx - 14 + k * 7, base - 58, np.array([1.0, 0.55, 0.12]), 1.1, 4, 0.30, False))
    for s in (-1, 1):
        lights.append((cx + s * 42, base - 6, np.array([1.0, 0.55, 0.12]), 1.0, 3.5, 0.22, False))
    # a car further back, our side's tail lights far ahead
    lights += [(W * 0.47 - 9, hor + 4, LED, 1.2, 5, 0.45, True), (W * 0.47 + 9, hor + 4, LED, 1.2, 5, 0.45, True)]
    lights += [(W * 0.62 - 10, hor + 3, np.array([1.0, 0.08, 0.04]), 1.0, 4, 0.30, False),
               (W * 0.62 + 10, hor + 3, np.array([1.0, 0.08, 0.04]), 1.0, 4, 0.30, False)]
    for (x, y, rgb, core, halo, amp, head) in lights:
        if style == "vanilla":
            _glow(img, x, y, rgb, core * 2.2, halo * 2.6, amp * 0.9)
        else:
            _glow(img, x, y, rgb, core, halo, amp, streaks=6 if head else 0, sl=30 * sc, rot=0.26)
        if wet:                                                    # the long broken reflection on the wet road
            hh, ww = img.shape[:2]
            ys = np.arange(int(y) + 6, hh)
            if len(ys):
                fall = np.exp(-(ys - y) / (150 if head else 70)) * (0.35 if head else 0.25) * amp
                rip = 0.65 + 0.35 * np.sin(ys * 0.9 + x) * np.sin(ys * 0.23)
                xs = np.arange(ww)
                wdt = (core * 1.6 + (ys - y) * 0.035)[:, None]
                band = np.exp(-((xs[None, :] - x) ** 2) / (2 * wdt ** 2))
                img[ys[0]:, :, :] += (band * (fall * rip)[:, None])[..., None] * np.asarray(rgb)
    if wet:                                                        # light rain in the beams' glow
        rng = np.random.default_rng(7)
        im = Image.fromarray((np.clip(img, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8))
        dr = ImageDraw.Draw(im)
        for _ in range(420):
            x, y = rng.uniform(0, W), rng.uniform(0, H)
            near = math.exp(-((x - cx) ** 2 + (y - base) ** 2) / (2 * 140 ** 2))
            c = int(30 + 120 * near)
            dr.line([x, y, x - 2, y + 9], fill=(c, c, c + 8))
        return im
    return Image.fromarray((np.clip(img, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8))


def label(im, title, sub=""):
    dr = ImageDraw.Draw(im)
    try:
        f1 = ImageFont.truetype("arialbd.ttf", 22)
        f2 = ImageFont.truetype("arial.ttf", 15)
    except OSError:
        f1 = f2 = ImageFont.load_default()
    dr.rectangle([0, 0, W, 54 if sub else 34], fill=(0, 0, 0))
    dr.text((12, 6), title, font=f1, fill=(242, 173, 46))
    if sub:
        dr.text((12, 32), sub, font=f2, fill=(200, 200, 200))
    return im


def main(out: str) -> None:
    panels = [
        label(road_panel("na_low"), "1. North American low beam (default)", "soft, almost flat cutoff - lights the right shoulder and posts, little glare left"),
        label(road_panel("high"), "2. High beam (NA)", "long hot spot on the road ahead, spill to both sides"),
        label(road_panel("ece_low"), "3. European (ECE) low beam", "sharp cutoff, the 15 deg step rising to the right - reaches further on the shoulder"),
        label(wall_panel(), "4. Wall at 10 m: NA low (top) vs ECE low (bottom)", "1 m grid, blue lines = lamp height and centre; heat = lux, log scale"),
        label(flare_panel(False, "vanilla"), "5. Oncoming truck - big round blobs (the look we want to avoid)", "every lamp a fuzzy disc, no core"),
        label(flare_panel(False, "ours"), "6. Oncoming truck - our flare: hard core + soft halo + faint star", "amber roof clearance lights, a car behind it, tail lights ahead"),
        label(road_panel("na_low", wet=True), "7. NA low beam on a WET road", "wet asphalt swallows light: shorter visible reach"),
        label(flare_panel(True, "ours"), "8. Oncoming truck in light rain - reflections on the wet road", "long broken streaks under every lamp"),
    ]
    sheet = Image.new("RGB", (W * 2 + 12, (H + 12) * 4), (18, 18, 20))
    for i, p in enumerate(panels):
        sheet.paste(p, ((i % 2) * (W + 12), (i // 2) * (H + 12)))
    sheet.save(out)
    print(out)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "headlights_preview.png")
