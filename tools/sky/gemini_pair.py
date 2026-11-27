"""Make a storm sky pair (A = the sky, B = the same sky + one of our tornadoes) from a generated panorama.

The input is a 16:9 (or 2:1) panorama whose horizon is the image's middle row (Gemini, from the prompt in the chat
2026-10-31): its top half is 360 x 90 deg, resized to the game's 4096 x 1024 (a 4K 16:9 image needs no resize). The
left / right edges are cross-faded so the wrap has no seam. B only darkens A where the tornado is: the funnel is
taken from one of our approved pairs (how much it darkens its own sky), scaled to reach from the horizon up to the wall
cloud base above it, so it takes the new sky's own light.

    python tools/sky/gemini_pair.py <panorama> --name sky_storm8 --out <folder> [--funnel sky_storm] [--x 0.42]
        [--preview <png>]

Writes <name>_a / _b .dds (RGB9E5 + mips, the bundled skies' format) and .tobj into <out>.
"""
import argparse
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from companion import sky_mod  # noqa: E402

W, H = 4096, 1024
ASSETS = ROOT / "companion" / "assets" / "sky"
SEAM = 64                                   # px cross-faded at the wrap


def srgb_lin(a):
    a = a / 255.0
    return np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4).astype(np.float32)


def read_dds(p: Path) -> np.ndarray:
    b = p.read_bytes()
    h, w = struct.unpack_from("<II", b, 12)
    return sky_mod.rgb9e5_decode(np.frombuffer(b, "<u4", h * w, sky_mod.data_offset(b)).reshape(h, w))


def sky_half(path: Path) -> np.ndarray:
    im = Image.open(path).convert("RGB")
    im = im.crop((0, 0, im.width, im.height // 2))
    if im.size != (W, H):
        im = im.resize((W, H), Image.LANCZOS)
    a = np.asarray(im, np.float32)
    left, right = a[:, :SEAM].copy(), a[:, -SEAM:].copy()
    mid, t = (left + right) / 2, np.linspace(0, 1, SEAM)[None, :, None]
    a[:, :SEAM] = mid * (1 - t) + left * t
    a[:, -SEAM:] = right * (1 - t) + mid * t
    return srgb_lin(a)


def funnel_alpha(pair: str) -> np.ndarray:
    """How much the pair's tornado darkens its own sky, cropped to the funnel."""
    a, b = read_dds(ASSETS / f"{pair}_a.dds"), read_dds(ASSETS / f"{pair}_b.dds")
    la, lb = a.mean(-1), b.mean(-1)
    dark = np.clip((la - lb) / np.maximum(la, 1e-4), 0, 1) * (np.abs(b - a).mean(-1) > 0.002)
    ys, xs = np.nonzero(dark > 0.05)
    return dark[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def wall_base(sky: np.ndarray, cx: int) -> int:
    """The lowest row of the dark cloud above column cx (the funnel hangs from it)."""
    col = sky[:, max(0, cx - 60):cx + 60].mean((1, 2))
    rows = [y for y in range(H // 2, H - 8) if col[y] < col[H - 8] * 0.75]
    return max(rows) if rows else int(H * 0.86)


def darkest_column(sky: np.ndarray) -> int:
    band = sky[int(H * 0.75):int(H * 0.9)].mean((0, 2))
    k = np.convolve(band, np.ones(200) / 200, mode="same")
    return int(np.argmin(k))


def write_pair(a: np.ndarray, b: np.ndarray, name: str, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    tmpl = (ASSETS / "sky_storm_a.dds").read_bytes()
    head = bytearray(tmpl[:sky_mod.data_offset(tmpl)])
    tobj = (ASSETS / "sky_storm_a.tobj").read_bytes()
    for kind, img in (("a", a), ("b", b)):
        with open(out / f"{name}_{kind}.dds", "wb") as f:
            f.write(head)
            lv = img
            while True:
                f.write(sky_mod.rgb9e5_encode(lv).astype("<u4").tobytes())
                if lv.shape[0] == 1 and lv.shape[1] == 1:
                    break
                h2, w2 = max(1, lv.shape[0] // 2), max(1, lv.shape[1] // 2)
                lv = lv[:h2 * (2 if lv.shape[0] > 1 else 1), :w2 * (2 if lv.shape[1] > 1 else 1)]
                lv = lv.reshape(h2, lv.shape[0] // h2, w2, lv.shape[1] // w2, 3).mean((1, 3))
        (out / f"{name}_{kind}.tobj").write_bytes(sky_mod.make_tobj(tobj, f"/{sky_mod.SKY_DIR}/{name}_{kind}.dds"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("panorama")
    ap.add_argument("--name", default="sky_storm8")
    ap.add_argument("--out", required=True)
    ap.add_argument("--funnel", default="sky_storm", help="the approved pair whose tornado is used")
    ap.add_argument("--x", type=float, help="the tornado's place, 0..1 across the panorama (default: darkest base)")
    ap.add_argument("--strength", type=float, default=0.85)
    ap.add_argument("--preview")
    a = ap.parse_args()
    sky = sky_half(Path(a.panorama))
    ref = read_dds(ASSETS / "sky_storm_a.dds")
    sky *= ref.mean() / max(sky.mean(), 1e-6)                    # the bundled pairs' brightness
    cx = int(a.x * W) if a.x is not None else darkest_column(sky)
    base = wall_base(sky, cx)
    cut = funnel_alpha(a.funnel)
    th = H - base + 25                                           # tucked a little into the cloud
    tw = max(8, int(cut.shape[1] * th / cut.shape[0]))
    cut = np.asarray(Image.fromarray((cut * 255).astype(np.uint8)).resize((tw, th), Image.LANCZOS)
                     .filter(ImageFilter.GaussianBlur(0.8)), np.float32) / 255
    alpha = np.zeros((H, W), np.float32)
    x0 = cx - tw // 2
    for i in range(tw):                                          # wraps round the seam if needed
        alpha[H - th:, (x0 + i) % W] = cut[:, i]
    b = sky * (1 - alpha[..., None] * a.strength)
    write_pair(sky, b, a.name, Path(a.out))
    print(f"{a.name}: tornado at x={cx} ({cx / W * 360:.0f} deg), wall cloud base row {base}, funnel {tw}x{th}px")
    if a.preview:
        pv = np.concatenate([sky, b], 0)[::2, ::2]
        pv = np.clip(pv / np.percentile(pv, 99.5), 0, 1) ** (1 / 2.2)
        Image.fromarray((pv * 255).astype(np.uint8)).save(a.preview)


if __name__ == "__main__":
    main()
