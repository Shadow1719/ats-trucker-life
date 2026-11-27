"""The engine smoke's sprite model for the SCS conversion tools (0.74.23.9): a copy of the game's own particle sprite
(a quad, effect eut2.particle.over - converted once with ConverterPIX) with ONE look that samples OUR texture
/model/particle/tl_pipe, a 260 x 260 RGBA puff (a size nothing else in the game uses: the probe's smoke_tex.hpp finds
the texture by it and paints its colour live). Writes the conversion project:

    C:/ade/tools-scs/smoke/project/model/particle (sources; the game files land in C:/ade/tools-scs/conv/smoke/project/@cache)/{tl_smoke.pim, tl_smoke.pit, tl_pipe.tga, tl_pipe.tobj}

then build.bat runs resconvert on it; the game files land in the project's @cache. The puff in the shipped texture is a
neutral grey at a low opacity: what the game shows when the probe is not running."""
import math
import struct
import sys
from pathlib import Path

SRC = Path(r"C:\Users\Administrator\Desktop\Claude-GPT\from_gpt\REQ_058\converted\model\particle")
PROJECT = Path(r"C:\ade\tools-scs\smoke\project")
OUT = PROJECT / "model" / "particle"
W = H = 260


def puff(w, h):
    """The same mask as smoke_tex.hpp's make_mask (radial, a little hashed noise at the rim), as 0..255."""
    cx, cy = (w - 1) * 0.5, (h - 1) * 0.5
    r0 = min(cx, cy)
    out = bytearray(w * h)
    for y in range(h):
        for x in range(w):
            dx, dy = (x - cx) / r0, (y - cy) / r0
            d = math.sqrt(dx * dx + dy * dy)
            hh = ((x * 73856093) ^ (y * 19349663)) & 0xFFFFFFFF
            hh ^= hh >> 13
            hh = (hh * 0x5BD1E995) & 0xFFFFFFFF
            hh ^= hh >> 15
            noise = ((hh & 0xFFFF) / 65535.0 - 0.5) * 0.18
            a = 1.0 - (d + noise)
            a = 0.0 if a <= 0 else 1.0 if a >= 1 else a
            a = a * a * (3 - 2 * a)
            out[y * w + x] = int(a * 255 + 0.5)
    return out


def write_tga(path, w, h, rgb, alpha, mask):
    """An uncompressed 32-bit TGA (bottom-up, BGRA), as the conversion tools read it."""
    hdr = struct.pack("<BBBHHBHHHHBB", 0, 0, 2, 0, 0, 0, 0, 0, w, h, 32, 8)
    px = bytearray()
    for y in range(h - 1, -1, -1):
        row = mask[y * w:(y + 1) * w]
        for a in row:
            px += bytes((rgb[2], rgb[1], rgb[0], int(a * alpha + 0.5)))
    path.write_bytes(hdr + px)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    pim = (SRC / "smoke.pim").read_text(encoding="utf-8")
    pim = pim.replace('Name: "smoke"', 'Name: "tl_smoke"').replace('Skeleton: "smoke.pis"', 'Skeleton: "tl_smoke.pis"')
    pim = pim.replace('Alias: "mat_0000_snow"', 'Alias: "mat_0000_tl"')
    (OUT / "tl_smoke.pim").write_text(pim, encoding="utf-8", newline="\n")
    pit = (SRC / "smoke.pit").read_text(encoding="utf-8")
    head, rest = pit.split("Look {", 1)
    # one look only: the "pipe" one, renamed, with our texture
    looks = ["Look {" + x for x in rest.split("Look {")]
    pipe = next(x for x in looks if 'Name: "pipe"' in x)
    pipe = pipe.replace('Name: "pipe"', 'Name: "tl"').replace('Alias: "mat_0000_snow"', 'Alias: "mat_0000_tl"')
    pipe = pipe.replace('Value: "/model/particle/pipe"', 'Value: "/model/particle/tl_pipe"')
    # the Variant block (after the last look) stays
    tail = pipe.split("}\n}", 1)
    pipe_block = tail[0] + "}\n}"
    after = ""
    last = looks[-1]
    if "Variant" in last:
        after = "\n" + last[last.index("Variant"):]
    head = head.replace('Name: "smoke"', 'Name: "tl_smoke"').replace("LookCount: 6", "LookCount: 1")
    (OUT / "tl_smoke.pit").write_text(head + pipe_block + after, encoding="utf-8", newline="\n")
    if (SRC / "smoke.pis").is_file():
        (OUT / "tl_smoke.pis").write_bytes((SRC / "smoke.pis").read_bytes())
    mask = puff(W, H)
    write_tga(OUT / "tl_pipe.tga", W, H, (140, 140, 145), 0.35, mask)
    (OUT / "tl_pipe.tobj").write_text("map\t2d\ttl_pipe.tga\naddr\tclamp_to_edge\tclamp_to_edge\nnomips\n", encoding="ascii", newline="\n")
    for p in sorted(OUT.iterdir()):
        print(p.name, p.stat().st_size)
    return 0


if __name__ == "__main__":
    sys.exit(main())
