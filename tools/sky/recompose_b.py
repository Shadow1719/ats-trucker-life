"""Rebuild a storm sky pair after an AI upscale, so A and B stay identical outside the tornado.

An AI upscaler invents detail: upscaling A and B separately gives two different skies, and the sky would visibly
jump when the tornado appears. So only A and the tornado cut-out (GPT's `insert`) are upscaled; B is put back
together here:

    B = A_up * (1 - M_up) + insert_up * M_up,   and B = A_up wherever M_up == 0

M_up is the 4k mask resized to the upscaled size (smooth, Lanczos) - never AI-upscaled.

    py -3 tools/sky/recompose_b.py --a sky_storm4_a_up.png --insert sky_storm4_insert_up.png \
        --mask sky_storm4_mask.png --out sky_storm4_b_up.png [--dds out_dir --name sky_storm4]

--dds also writes the game files (RGB9E5 + mips, the format of the bundled skies) for A and B. Note: 16k RGB9E5 is
~360 MB per texture; BC6H (what the game also accepts for 16k) needs Microsoft's texconv, not done here.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image

Image.MAX_IMAGE_PIXELS = None


def recompose(a: np.ndarray, insert: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """a, insert: HxWx3 uint8; mask: HxW float 0..1 -> B, uint8; exactly A where mask == 0."""
    m = mask[..., None]
    b = np.rint(a.astype(np.float32) * (1.0 - m) + insert.astype(np.float32) * m).clip(0, 255).astype(np.uint8)
    zero = mask <= 0.0
    b[zero] = a[zero]
    return b


def load_rgb(path: Path) -> np.ndarray:
    return np.asarray(Image.open(path).convert("RGB"))


def mask_to(path: Path, size: tuple[int, int]) -> np.ndarray:
    m = Image.open(path).convert("L")
    if m.size != size:
        m = m.resize(size, Image.Resampling.LANCZOS)
    arr = np.asarray(m).astype(np.float32) / 255.0
    arr[arr < 1.0 / 255.0] = 0.0          # Lanczos ringing outside the funnel stays exactly A
    return arr.clip(0.0, 1.0)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--a", required=True, type=Path, help="upscaled A (no tornado)")
    ap.add_argument("--insert", required=True, type=Path, help="upscaled tornado insert (GPT's sky_stormN_insert)")
    ap.add_argument("--mask", required=True, type=Path, help="the ORIGINAL 4k mask (resized here, not AI-upscaled)")
    ap.add_argument("--out", required=True, type=Path, help="B as PNG")
    ap.add_argument("--dds", type=Path, help="also write <name>_a/_b .dds + .tobj here (RGB9E5)")
    ap.add_argument("--name", help="e.g. sky_storm4")
    ap.add_argument("--template", type=Path, help="GPT's format_template.json + hdr_format.py folder (for --dds)")
    args = ap.parse_args(argv)
    a, ins = load_rgb(args.a), load_rgb(args.insert)
    if ins.shape != a.shape:
        ins = np.asarray(Image.fromarray(ins).resize((a.shape[1], a.shape[0]), Image.Resampling.LANCZOS))
    m = mask_to(args.mask, (a.shape[1], a.shape[0]))
    b = recompose(a, ins, m)
    Image.fromarray(b).save(args.out)
    outside = m <= 0.0
    diff = int(np.abs(a.astype(np.int16) - b.astype(np.int16))[outside].max()) if outside.any() else 0
    print(f"B: {args.out} {b.shape[1]}x{b.shape[0]}, max difference to A outside the tornado: {diff}")
    if args.dds:
        if not (args.name and args.template):
            print("--dds needs --name and --template", file=sys.stderr)
            return 2
        sys.path.insert(0, str(args.template))
        import json
        import struct
        from hdr_format import make_dds, make_tobj   #  exporter (reviewed)
        cfg = json.loads((args.template / "format_template.json").read_text())
        head = bytearray(bytes.fromhex(cfg["dds_header_hex"]))
        struct.pack_into("<II", head, 12, b.shape[0], b.shape[1])          # height, width
        args.dds.mkdir(parents=True, exist_ok=True)
        for key, arr in (("a", a), ("b", b)):
            blob, sizes = make_dds(arr, bytes(head))
            blob = bytearray(blob)
            struct.pack_into("<I", blob, 28, len(sizes))                    # mip count
            (args.dds / f"{args.name}_{key}.dds").write_bytes(bytes(blob))
            (args.dds / f"{args.name}_{key}.tobj").write_bytes(
                make_tobj(bytes.fromhex(cfg["tobj_header_hex"]), f"{args.name}_{key}"))
        print(f"DDS / TOBJ in {args.dds}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
