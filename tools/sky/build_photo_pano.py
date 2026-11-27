"""Build a 16K storm sky (16384 x 4096 RGB9E5, the app's "16K sky" slot) from a series of photos of ONE storm taken
from one spot (same light), placed round the horizon.

Each photo is projected as a level rectilinear camera (assumed horizontal field of view) centred on its own azimuth;
the sky part above its treeline becomes elevation 0..top, neighbours cross-fade in the overlaps, exposures are matched,
and above the photos the sky runs on, blurred, into an overcast zenith. Native photo pixels only - no upscaling.

    python tools/sky/build_photo_pano.py --out <folder> [--preview <png>] photo1:treeline_frac photo2:... (round order)

Writes <out>/sky_storm_outpaint_16k_az0.dds (+ .tobj from the installed one) - the name the app's 16K slot loads.
"""
import argparse
import math
import shutil
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from companion import sky_mod  # noqa: E402

W, H = 16384, 4096                  # 360 deg x 90 deg (row 0 = zenith, last row = horizon)
HFOV = 74.0                          # a 24 mm lens on full frame (the photos carry no EXIF)
FEATHER = 14.0                       # degrees of cross-fade at a photo's side edge
TOP_FADE = 6.0                       # degrees over which a photo's top edge hands over to the blurred extension


def srgb_lin(a):
    a = a / 255.0
    return np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4).astype(np.float32)


def load(path: Path, frac: float):
    im = Image.open(path).convert("RGB")
    yh = int(im.height * frac) - int(im.height * 0.006)          # a little above the treeline: no tree tips
    lin = srgb_lin(np.asarray(im, dtype=np.float32))
    small = im.resize((im.width // 16, im.height // 16), Image.BILINEAR).filter(ImageFilter.GaussianBlur(6))
    blur = srgb_lin(np.asarray(small, dtype=np.float32))
    return lin, blur, yh


def sample(img, x, y):
    """bilinear, x/y in pixels, clamped."""
    h, w = img.shape[:2]
    x = np.clip(x, 0, w - 1.001); y = np.clip(y, 0, h - 1.001)
    x0 = x.astype(np.int32); y0 = y.astype(np.int32)
    fx = (x - x0)[..., None]; fy = (y - y0)[..., None]
    a = img[y0, x0]; b = img[y0, x0 + 1]; c = img[y0 + 1, x0]; d = img[y0 + 1, x0 + 1]
    return (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy


def smooth(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def build(photos, out_rgb):
    n = len(photos)
    step = 360.0 / n
    half = HFOV / 2
    f_rel = 0.5 / math.tan(math.radians(half))                   # focal length in image widths
    # exposure match: every photo's sky mean to the series' mean (luminance fully, colour half way)
    means = np.array([p[0][: p[2]].reshape(-1, 3).mean(0) for p in photos])
    target = means.mean(0)
    gains = []
    for m in means:
        lum = (target.mean() / m.mean())
        col = (target / m) / (target / m).mean()
        gains.append((lum * (1 + 0.5 * (col - 1))).astype(np.float32))
    tops = [p[0][: max(2, int(p[2] * 0.2))].reshape(-1, 3).mean(0) for p in photos]     # each photo's top band
    common = np.mean([t * g for t, g in zip(tops, gains)], 0)
    tb_fix = [(common / t).astype(np.float32) for t in tops]
    zenith = (common * 0.8).astype(np.float32)
    az = (np.arange(W, dtype=np.float32) + 0.5) / W * 360.0
    for r0 in range(0, H, 256):
        el = (90.0 - (np.arange(r0, min(H, r0 + 256), dtype=np.float32) + 0.5) / H * 90.0)[:, None]
        acc = np.zeros((el.shape[0], W, 3), np.float32); wsum = np.zeros((el.shape[0], W, 1), np.float32)
        for i, ((lin, blur, yh), g) in enumerate(zip(photos, gains)):
            h, w = lin.shape[:2]
            daz = (az[None, :] - i * step + 180.0) % 360.0 - 180.0
            inside = np.abs(daz) < half
            if not inside.any():
                continue
            d = np.radians(daz); e = np.radians(el)
            dx, dy, dz = np.cos(e) * np.sin(d), np.sin(e), np.cos(e) * np.cos(d)
            ok = inside & (dz > 0.05)
            dz = np.where(ok, dz, 1.0)
            u = dx / dz * f_rel * w; v = dy / dz * f_rel * w          # pixels from the centre column / horizon row
            x = w / 2 + u; y = yh - v
            # side feather and the hand-over at the photo's top edge (in photo pixels: the edge curves)
            side = smooth((half - np.abs(daz)) / FEATHER)
            sharp = smooth(y / (yh * 0.08))
            px = sample(lin, x, np.maximum(y, 0)) * g
            # above the photo: its blurred top band held upwards, brought to the series' common top-band colour (no
            # vertical bands between photos), then the overcast zenith
            yy = np.maximum(-y, 0)
            ext = sample(blur, x / 16, np.full_like(x, yh * 0.04 / 16))     # the blurred top band, held upwards
            ext = ext * tb_fix[i]
            up = smooth(yy / (yh * 0.6))[..., None]
            ext = ext * (1 - up) + zenith * up
            col = px * sharp[..., None] + ext * (1 - sharp[..., None])
            wgt = (side * ok)[..., None]
            acc += col * wgt; wsum += wgt
        out_rgb[r0:r0 + el.shape[0]] = np.where(wsum > 1e-3, acc / np.maximum(wsum, 1e-6), zenith)
        print(f"rows {r0}..{r0 + el.shape[0]}", flush=True)


def mips(rgb):
    lv = rgb
    while True:
        yield lv
        if lv.shape[0] == 1 and lv.shape[1] == 1:
            return
        h2, w2 = max(1, lv.shape[0] // 2), max(1, lv.shape[1] // 2)
        lv = lv[: h2 * 2 if lv.shape[0] > 1 else 1, : w2 * 2 if lv.shape[1] > 1 else 1]
        lv = lv.reshape(h2, lv.shape[0] // h2, w2, lv.shape[1] // w2, 3).mean((1, 3)).astype(np.float32)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--preview")
    ap.add_argument("--gain", type=float, default=1.0)
    ap.add_argument("--fast", action="store_true", help="a 4096 x 1024 preview only, no DDS")
    ap.add_argument("photos", nargs="+")
    a = ap.parse_args()
    global W, H
    if a.fast:
        W, H = 4096, 1024
    photos = []
    for spec in a.photos:
        p, frac = spec.rsplit(":", 1)
        photos.append(load(Path(p), float(frac)))
        print("loaded", p, flush=True)
    rgb = np.zeros((H, W, 3), np.float32)
    build(photos, rgb)
    rgb *= a.gain
    if a.fast:
        pv = np.clip(rgb[::2, ::2] / np.percentile(rgb, 99.5), 0, 1) ** (1 / 2.2)
        Image.fromarray((pv * 255).astype(np.uint8)).save(a.preview)
        return
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    src = sky_mod.hd_dir() / f"{sky_mod.HD_NAME}.dds"
    head = bytearray(open(src, "rb").read(128))                    # the installed 16K file's legacy header
    struct.pack_into("<II", head, 12, H, W)
    dds = out / f"{sky_mod.HD_NAME}.dds"
    with open(dds, "wb") as f:
        f.write(head)
        for k, lv in enumerate(mips(rgb)):
            for r0 in range(0, lv.shape[0], 512):
                f.write(sky_mod.rgb9e5_encode(lv[r0:r0 + 512]).astype("<u4").tobytes())
    shutil.copyfile(src.with_suffix(".tobj"), out / f"{sky_mod.HD_NAME}.tobj")
    print("wrote", dds, dds.stat().st_size, "(installed one:", src.stat().st_size, ")")
    if a.preview:
        pv = rgb[::8, ::8]
        pv = np.clip(pv / np.percentile(pv, 99.5), 0, 1) ** (1 / 2.2)
        Image.fromarray((pv * 255).astype(np.uint8)).save(a.preview)


if __name__ == "__main__":
    main()
