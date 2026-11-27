"""Upscale the storm / tornado skies on a PC with a GPU (any: the upscaler and texconv run on Vulkan / DirectCompute).

the maintainer's choice (2026-10-20): A and B at 16k (16384 x 4096), the tornado's gradual steps at 8k, all BC6H (4x smaller
than the game's RGB9E5, 1 mip as the tested 16k skies). The output folder goes into the app: Settings > Weather >
Storm and tornado skies > Sky textures folder, then Build the mod.

Per pair:
  1. A and B (the bundled 4k, RGB9E5) -> 8-bit PNG, padded left / right with the other side (the sky wraps round, so
     the upscaler sees no edge at 0 / 360 deg);
  2. the upscaler (NCNN: upscayl-bin or realesrgan-ncnn-vulkan, any 4x model) makes them 16k, the padding is cut off;
  3. B is rebuilt from the upscaled A outside the funnel (the mask = where the 4k A and B differ, widened and
     feathered), so A and B stay identical except the tornado;
  4. A / B -> BC6H 16k; the steps (A + t(B - A), the same percentages as the app) at 8k -> BC6H;
  5. a .tobj for each, pointing at /asset/skybox/trucker_life/<name>.dds.

Needs: Python 3 with numpy and Pillow (the app's own), the upscaler and texconv (see README_RO.md).

  py -3 upscale_skies.py --upscaler C:\\up\\upscayl-bin.exe --models C:\\up\\models --model 4x_foolhardy_Remacri
                         --texconv C:\\up\\texconv.exe --src .\\sky_4k --out .\\sky_16k [--steps 9] [--pairs sky_storm4]
  py -3 upscale_skies.py --test ...   one 1024 x 512 piece of one sky through EVERY model in --models -> test\\*.png
"""
from __future__ import annotations

import argparse
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

PAIRS = ("sky_storm", "sky_storm2", "sky_storm3", "sky_storm4", "sky_storm5", "sky_storm6", "sky_storm7")
SKY_DIR = "/asset/skybox/trucker_life"
PAD = 64                       # wrap padding (4k pixels) on each side
GAMMA = 2.2                    # the 8-bit trip: v^(1/2.2) out, ^2.2 back (fewer steps in the dark clouds)
Image.MAX_IMAGE_PIXELS = None


# -- the game's sky DDS (legacy 128-byte header, RGB9E5 texels) -------------------------------------------------------
def read_rgb9e5(path: Path) -> np.ndarray:
    data = path.read_bytes()
    if data[:4] != b"DDS ":
        raise SystemExit(f"{path}: not a DDS")
    h, w = struct.unpack_from("<2I", data, 12)
    off = 148 if data[84:88] == b"DX10" else 128
    v = np.frombuffer(data, dtype=np.uint32, offset=off, count=w * h).reshape(h, w)
    scale = np.exp2((v >> 27).astype(np.float32) - 24.0)
    return np.stack([(v & 511), (v >> 9) & 511, (v >> 18) & 511], axis=-1).astype(np.float32) * scale[..., None]


def fade_steps(n: int) -> tuple:
    """The app's step percentages (companion/sky_mod.fade_steps): 4 = 15/30/50/75, else evenly spaced."""
    n = max(0, min(9, int(n)))
    if n == 4:
        return (15, 30, 50, 75)
    return tuple(round(100 * k / (n + 1)) for k in range(1, n + 1))


# -- 8-bit trip through the upscaler ---------------------------------------------------------------------------------
def to_png(rgb: np.ndarray, path: Path) -> None:
    padded = np.concatenate([rgb[:, -PAD:], rgb, rgb[:, :PAD]], axis=1)
    img = np.clip(padded, 0.0, 1.0) ** (1.0 / GAMMA)
    Image.fromarray((img * 255.0 + 0.5).astype(np.uint8), "RGB").save(path)


def from_png(path: Path, scale: int) -> np.ndarray:
    with Image.open(path) as im:
        a = np.asarray(im.convert("RGB"), dtype=np.float32)
    p = PAD * scale
    return (a[:, p:-p] / 255.0) ** GAMMA


def upscale(exe: Path, models: Path, model: str, src: Path, dst: Path, tile: int) -> None:
    cmd = [str(exe), "-i", str(src), "-o", str(dst), "-s", "4", "-m", str(models), "-n", model, "-f", "png"]
    if tile:
        cmd += ["-t", str(tile)]
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not dst.is_file():
        raise SystemExit(f"the upscaler failed ({r.returncode}):\n{' '.join(cmd)}\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
    print(f"    upscaled {src.name} in {time.time() - t0:.0f} s", flush=True)


def resize(rgb: np.ndarray, w: int, h: int) -> np.ndarray:
    return np.stack([np.asarray(Image.fromarray(np.ascontiguousarray(rgb[..., c]), "F").resize((w, h), Image.LANCZOS))
                     for c in range(3)], axis=-1)


def funnel_mask(a4: np.ndarray, b4: np.ndarray, w: int, h: int) -> np.ndarray:
    """1 where the tornado is (A and B differ at 4k), widened by 6 px and feathered, at the target size."""
    m = Image.fromarray((np.abs(a4 - b4).max(axis=-1) > 1e-4).astype(np.uint8) * 255, "L")
    m = m.filter(ImageFilter.MaxFilter(13)).filter(ImageFilter.GaussianBlur(4))
    return np.asarray(m.resize((w, h), Image.BILINEAR), dtype=np.float32)[..., None] / 255.0


# -- BC6H through texconv --------------------------------------------------------------------------------------------
def write_f16_dds(rgb: np.ndarray, path: Path) -> None:
    """R16G16B16A16_FLOAT DDS (DX10 header, 1 mip) - texconv's input."""
    h, w = rgb.shape[:2]
    rgba = np.empty((h, w, 4), dtype=np.float16)
    rgba[..., :3] = np.clip(rgb, 0.0, 65000.0)
    rgba[..., 3] = 1.0
    head = struct.pack("<4s7I44x", b"DDS ", 124, 0x1 | 0x2 | 0x4 | 0x8 | 0x1000, h, w, w * 8, 0, 1)
    pf = struct.pack("<2I4s5I", 32, 0x4, b"DX10", 0, 0, 0, 0, 0)
    caps = struct.pack("<5I", 0x1000, 0, 0, 0, 0)
    dx10 = struct.pack("<5I", 10, 3, 0, 1, 0)
    with open(path, "wb") as f:
        f.write(head + pf + caps + dx10)
        f.write(rgba.tobytes())


def to_bc6h(texconv: Path, rgb: np.ndarray, name: str, tmp: Path, out: Path) -> None:
    src = tmp / f"{name}.dds"
    write_f16_dds(rgb, src)
    cmd = [str(texconv), "-f", "BC6H_UF16", "-m", "1", "-y", "-nologo", "-o", str(out), str(src)]
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True)
    src.unlink(missing_ok=True)
    if r.returncode != 0 or not (out / f"{name}.dds").is_file():
        raise SystemExit(f"texconv failed ({r.returncode}):\n{' '.join(cmd)}\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
    print(f"    {name}.dds  {rgb.shape[1]} x {rgb.shape[0]} BC6H in {time.time() - t0:.0f} s", flush=True)


def relight(rgb: np.ndarray, bnd: str) -> np.ndarray:
    """The app's times of day (companion/sky_mod.relight): g = low sun (glow at u = 0.5), t, n."""
    hh, ww = rgb.shape[:2]
    v = ((np.arange(hh, dtype=np.float32) + 0.5) / hh)[:, None]
    u = ((np.arange(ww, dtype=np.float32) + 0.5) / ww)[None, :]
    lum = (rgb * np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)).sum(-1, keepdims=True)

    def desat(k):
        return lum + (rgb - lum) * (1.0 - k)

    if bnd == "n":
        return desat(0.6) * 0.03 * np.array([0.75, 0.85, 1.3], dtype=np.float32)
    if bnd == "t":
        return desat(0.35) * 0.15 * np.array([0.8, 0.88, 1.2], dtype=np.float32)
    k = np.clip((v - 0.55) / 0.43, 0.0, 1.0)
    k = (k * k * (3.0 - 2.0 * k))[..., None]
    around = np.array([1.03, 0.97, 0.93], dtype=np.float32) * (1 - k) + np.array([1.12, 0.95, 0.82], dtype=np.float32) * k
    d = np.abs(((u - 0.5) + 0.5) % 1.0 - 0.5)
    sun = (np.exp(-(d / 0.13) ** 2)[..., None] * k).astype(np.float32)
    warm = around * (1 - sun) + np.array([1.7, 1.05, 0.5], dtype=np.float32) * sun
    return rgb * 0.55 * warm


def make_tobj(template: bytes, name: str) -> bytes:
    p = f"{SKY_DIR}/{name}.dds".encode("ascii")
    return template[:0x28] + struct.pack("<Q", len(p)) + p


# -- the run ---------------------------------------------------------------------------------------------------------
def do_pair(n: str, a: argparse.Namespace, tmp: Path) -> None:
    print(f"\n== {n}", flush=True)
    a4, b4 = read_rgb9e5(a.src / f"{n}_a.dds"), read_rgb9e5(a.src / f"{n}_b.dds")
    h4, w4 = a4.shape[:2]
    W, H = w4 * 4, h4 * 4
    big = {}
    for x, rgb in (("a", a4), ("b", b4)):
        to_png(rgb, tmp / f"{n}_{x}_in.png")
        upscale(a.upscaler, a.models, a.model, tmp / f"{n}_{x}_in.png", tmp / f"{n}_{x}_up.png", a.tile)
        big[x] = from_png(tmp / f"{n}_{x}_up.png", 4)
        if big[x].shape[:2] != (H, W):
            raise SystemExit(f"{n}_{x}: the upscaler gave {big[x].shape[1]} x {big[x].shape[0]}, not {W} x {H} "
                             "(use a 4x model)")
    m = funnel_mask(a4, b4, W, H)
    big["b"] = big["a"] + m * (big["b"] - big["a"])          # identical outside the tornado
    del m
    tpl = (a.src / f"{n}_a.tobj").read_bytes()
    for x in "ab":
        to_bc6h(a.texconv, big[x], f"{n}_{x}", tmp, a.out)
        (a.out / f"{n}_{x}.tobj").write_bytes(make_tobj(tpl, f"{n}_{x}"))
    a8, b8 = resize(big["a"], W // 2, H // 2), resize(big["b"], W // 2, H // 2)
    del big
    for t in fade_steps(a.steps):
        name = f"{n}_f{t}"
        to_bc6h(a.texconv, a8 + (b8 - a8) * (t / 100.0), name, tmp, a.out)
        (a.out / f"{name}.tobj").write_bytes(make_tobj(tpl, name))
    if a.tod:                                    # the times of day, at 8k (the same as the app makes from the 4k)
        for bnd in ("g", "t", "n"):
            la, lb = relight(a8, bnd), relight(b8, bnd)
            for x, rgb in (("a", la), ("b", lb)):
                to_bc6h(a.texconv, rgb, f"{n}_{x}_{bnd}", tmp, a.out)
                (a.out / f"{n}_{x}_{bnd}.tobj").write_bytes(make_tobj(tpl, f"{n}_{x}_{bnd}"))
            if bnd == "g":
                for t in fade_steps(a.steps):
                    name = f"{n}_f{t}_g"
                    to_bc6h(a.texconv, la + (lb - la) * (t / 100.0), name, tmp, a.out)
                    (a.out / f"{name}.tobj").write_bytes(make_tobj(tpl, name))


def do_test(a: argparse.Namespace, tmp: Path) -> None:
    """One 1024 x 512 piece (round the funnel of the first pair asked) through every model -> test/<model>.png."""
    n = (a.pairs or ["sky_storm4"])[0]
    b4 = read_rgb9e5(a.src / f"{n}_b.dds")
    a4 = read_rgb9e5(a.src / f"{n}_a.dds")
    ys, xs = np.nonzero(np.abs(a4 - b4).max(axis=-1) > 1e-4)
    cx = int(xs.mean()) if len(xs) else b4.shape[1] // 2
    x0 = max(0, min(b4.shape[1] - 256, cx - 128))
    piece = b4[b4.shape[0] - 512:, x0:x0 + 256] if b4.shape[0] >= 512 else b4[:, x0:x0 + 256]
    out = a.out / "test"
    out.mkdir(parents=True, exist_ok=True)
    src = tmp / "piece.png"
    Image.fromarray((np.clip(piece, 0, 1) ** (1 / GAMMA) * 255 + 0.5).astype(np.uint8), "RGB").save(src)
    Image.fromarray((np.clip(piece, 0, 1) ** (1 / GAMMA) * 255 + 0.5).astype(np.uint8), "RGB").resize(
        (piece.shape[1] * 4, piece.shape[0] * 4), Image.LANCZOS).save(out / "_plain_resize.png")
    for p in sorted(a.models.glob("*.param")):
        dst = out / f"{p.stem}.png"
        try:
            upscale(a.upscaler, a.models, p.stem, src, dst, a.tile)
        except SystemExit as e:
            print(f"    {p.stem}: failed ({str(e).splitlines()[0]})")
    print(f"\nCompare the pictures in {out} (the funnel of {n}, 4x). _plain_resize = no AI, for reference.")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    here = Path(__file__).resolve().parent
    ap.add_argument("--upscaler", type=Path, required=True, help="upscayl-bin.exe or realesrgan-ncnn-vulkan.exe")
    ap.add_argument("--models", type=Path, required=True, help="the folder with the model .param / .bin files")
    ap.add_argument("--model", default="", help="model name (the .param file name without .param)")
    ap.add_argument("--texconv", type=Path, help="texconv.exe (Microsoft DirectXTex)")
    ap.add_argument("--src", type=Path, default=here / "sky_4k", help="the 4k skies (the app's assets/sky)")
    ap.add_argument("--out", type=Path, default=here / "sky_16k", help="the output folder (for the app)")
    ap.add_argument("--steps", type=int, default=9, help="the tornado's gradual steps - the same as in the app (2-9)")
    ap.add_argument("--pairs", nargs="*", help="only these pairs (default all seven)")
    ap.add_argument("--no-tod", dest="tod", action="store_false",
                    help="no sunrise / dusk / night versions (the app setting 'times of day' off)")
    ap.add_argument("--tile", type=int, default=0, help="upscaler tile size (lower it if the GPU runs out of memory)")
    ap.add_argument("--test", action="store_true", help="only compare the models on one piece of sky")
    a = ap.parse_args(argv)
    for k in ("upscaler", "models", "texconv", "src", "out"):
        if getattr(a, k):
            setattr(a, k, getattr(a, k).resolve())
    for f in [a.upscaler] + ([] if a.test else [a.texconv]):
        if not f or not Path(f).is_file():
            raise SystemExit(f"not found: {f}")
    if not a.models.is_dir():
        raise SystemExit(f"not found: {a.models}")
    a.out.mkdir(parents=True, exist_ok=True)
    tmp = a.out / "_work"
    tmp.mkdir(exist_ok=True)
    try:
        if a.test:
            do_test(a, tmp)
            return 0
        if not a.model or not (a.models / f"{a.model}.param").is_file():
            raise SystemExit(f"model not found: {a.models / (a.model + '.param')} (see --test to pick one)")
        pairs = a.pairs or list(PAIRS)
        for n in pairs:
            if n not in PAIRS:
                raise SystemExit(f"unknown pair {n} (one of {', '.join(PAIRS)})")
        t0 = time.time()
        for n in pairs:
            do_pair(n, a, tmp)
        print(f"\nDone in {(time.time() - t0) / 60:.0f} min: {a.out}\nIn the app: Settings > Weather > Storm and tornado "
              f"skies > Sky textures folder = {a.out}, steps = {a.steps}, then Build the mod (ATS closed).")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
