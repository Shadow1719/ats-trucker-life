"""Read-only reader of the game's model geometry (.pmg version 0x15, ATS 1.61) for the cab kitchen research
(the maintainer 2026-10-29: "the microwave in the Volvo cab is somewhere up high - inspect all the cabs, a daycab has none,
some big cabs have no microwave by default: do it right").

Only what the research needs: parts (named), locators (named), pieces (material, box) and their triangles.
Layout found on the game's own files (s860.pmg of the Volvo VNL 2018):
  header 112 bytes: version 0x15, "gmP", piece / part / bone count, weight width, locator count, skeleton hash,
                    centre, radius, box, then 10 offsets (skeleton, parts, locators, pieces, string pool + size,
                    vertex pool + size, index pool + size)
  part 24 bytes:    name token, piece count, first piece, locator count, first locator
  locator 44 bytes: name token, position, scale, rotation (w, x, y, z), hook-up string offset
  piece 100 bytes:  index count, vertex count, uv mask, uv channels, material, centre, radius, box min / max, then the
                    vertex stride and the offsets of position / normal / uv / colour / colour 2 / tangent / bone index /
                    bone weight, the index offset (interleaved vertices, 16-bit indices)
Coordinates: the model's own (x right, y up, z back); an interior's origin is the driver's head."""
from __future__ import annotations

import struct
from dataclasses import dataclass, field

ALPHA = "\0" + "0123456789abcdefghijklmnopqrstuvwxyz_"


def token(v: int) -> str:
    s = ""
    while v:
        s += ALPHA[v % 38]
        v //= 38
    return s


@dataclass
class Piece:
    index: int
    material: int
    box_min: tuple
    box_max: tuple
    verts: list = field(default_factory=list)     # [(x, y, z)]
    tris: list = field(default_factory=list)      # [(a, b, c)]
    part: str = ""


@dataclass
class Model:
    pieces: list
    parts: dict          # name -> [piece indexes]
    locators: dict       # name -> (x, y, z)
    box_min: tuple
    box_max: tuple
    loc_rot: dict = field(default_factory=dict)   # name -> rotation quaternion (w, x, y, z)


def read_pmg(data: bytes, geometry: bool = True) -> Model:
    if data[0] != 0x15 or data[1:4] != b"gmP":
        raise ValueError(f"not a version 0x15 model ({data[:4]!r})")
    piece_count, part_count, _bones, _ww, loc_count = struct.unpack_from("<IIIiI", data, 4)
    bmin = struct.unpack_from("<3f", data, 44)
    bmax = struct.unpack_from("<3f", data, 56)
    _skel, parts_off, loc_off, pieces_off, *_rest = struct.unpack_from("<10I", data, 72)
    locators, loc_rot = {}, {}
    for i in range(loc_count):
        b = loc_off + 44 * i
        nm = token(struct.unpack_from("<Q", data, b)[0])
        locators[nm] = struct.unpack_from("<3f", data, b + 8)
        loc_rot[nm] = struct.unpack_from("<4f", data, b + 24)
    pieces = []
    for i in range(piece_count):
        b = pieces_off + 100 * i
        n_idx, n_vert, _mask, _uvs, mat = struct.unpack_from("<5I", data, b)
        fl = struct.unpack_from("<10f", data, b + 20)
        stride, pos_off, *_mid, idx_off = struct.unpack_from("<10i", data, b + 60)
        p = Piece(i, mat, fl[4:7], fl[7:10])
        if geometry and stride > 0 and pos_off >= 0:
            p.verts = [struct.unpack_from("<3f", data, pos_off + stride * k) for k in range(n_vert)]
            idx = struct.unpack_from(f"<{n_idx}H", data, idx_off)
            p.tris = [(idx[k], idx[k + 1], idx[k + 2]) for k in range(0, n_idx - 2, 3)]
        pieces.append(p)
    parts = {}
    for i in range(part_count):
        nm, pc, pi, _lc, _li = struct.unpack_from("<Qiiii", data, parts_off + 24 * i)
        name = token(nm)
        parts[name] = list(range(pi, pi + pc))
        for k in range(pi, pi + pc):
            if 0 <= k < len(pieces):
                pieces[k].part = name
    return Model(pieces, parts, locators, bmin, bmax, loc_rot)


def read_pmd(data: bytes) -> dict:
    """Looks, variants, which parts each variant shows, the material paths of the first look."""
    (_ver, mats, looks, _pieces, variants, parts, attrs, attr_size, _mblock, look_off, var_off, pattr_off, aval_off,
     adef_off, mat_off, _mdata) = struct.unpack_from("<16I", data, 0)
    look_names = [token(struct.unpack_from("<Q", data, look_off + 8 * i)[0]) for i in range(looks)]
    variant_names = [token(struct.unpack_from("<Q", data, var_off + 8 * i)[0]) for i in range(variants)]
    defs = []
    for i in range(attrs):
        nm, ty, off = struct.unpack_from("<Qii", data, adef_off + 16 * i)
        defs.append((token(nm), ty, off))
    links = [struct.unpack_from("<ii", data, pattr_off + 8 * i) for i in range(parts)]
    # "visible" per part per variant: an int at aval_off + variant * attr_size + the attribute's offset
    visible = {}
    for v, vname in enumerate(variant_names):
        row = []
        for p, (frm, to) in enumerate(links):
            show = True
            for a in range(frm, to):
                name, _ty, off = defs[a]
                if name == "visible":
                    show = struct.unpack_from("<i", data, aval_off + v * attr_size + off)[0] != 0
            row.append(show)
        visible[vname] = row
    offs = struct.unpack_from(f"<{looks * mats}I", data, mat_off)
    materials = []
    for o in offs[:mats]:
        e = data.index(b"\0", o)
        materials.append(data[o:e].decode("utf-8", "replace"))
    return {"looks": look_names, "variants": variant_names, "visible": visible, "materials": materials}
