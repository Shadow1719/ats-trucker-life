"""0.74.23: the engine's own reflection of a precompiled shader (the SHDO container of effect/*/_shd/<md5>.sm5x.fso).

The DXBC inside has its RDEF stripped, but the SHDO header lists what the engine binds: every constant parameter with
its byte offset in the shader's one constant buffer and its size in float4s, every texture, the cbuffer itself. Read
from the bytes of def.bloom.init / def.fog (2026-10-28):

    SHDO  u32 version(7)  u32 (21)  u32 records_offset(0x1c)  u32 record_count  u32 header_len  u32 dxbc_len
    then record_count records of 23 bytes each, from records_offset:
      u32 name_off   (relative to the record's own start -> a NUL-terminated name after the records)
      u8[8]          (0 so far)
      u16 offset     (bytes into the cbuffer; textures: 0)
      u8  kind       (1 = constant parameter, 4 = texture, 6 = the cbuffer)
      u8  a          (1 for constants; textures: 4 = 2D?; cbuffer: 4)
      u8  b          (constants: 4 = float4 element?; textures: a slot-like number; cbuffer: 0)
      u32 count      (constants: float4s; textures 0x0101?; cbuffer: 1)
      u16 elem       (constants: 16 = bytes per float4; else 0)
    then the names, then the DXBC.
The unknowns are printed raw: the layout grows as more shaders are read.

    python tools/research/shdo_reflect.py def.fog def.tonemap.col.drr.mbdist ...   (effect names, or a blob file name)
"""
from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from companion.economy_mod import ATS, HashFS  # noqa: E402

KINDS = {1: "const", 3: "engine texture", 4: "texture", 6: "cbuffer"}
TYPES = {(1, 2): "float2", (1, 3): "float3", (1, 4): "float4", (2, 1): "float", (3, 11): "float3x4", (3, 17): "float4x4"}


def reflect(blob: bytes) -> dict:
    if blob[:4] != b"SHDO":
        raise ValueError("not an SHDO container")
    ver, _x, rec_off, count, head_len, dxbc_len = struct.unpack_from("<6I", blob, 4)
    recs = []
    for i in range(count):
        o = rec_off + i * 23
        name_off, = struct.unpack_from("<I", blob, o)
        n0 = o + name_off
        name = blob[n0:blob.find(b"\0", n0)].decode("latin-1", "replace")
        # +4: u8 slot (textures: the t# register; the engine's own buffers - G-buffer "attributes", lighting - too),
        # +12: u16 byte offset in the cbuffer, u8 kind, u8 type class (1 float vector, 2 scalar, 3 matrix, 4 texture),
        # u8 type detail (vector: components; matrix: 11 = 3x4?, 17 = 4x4), u16 ?, u16 count (float4 rows), u16 elem bytes
        off, kind, a, b, _pad, cnt, elem = struct.unpack_from("<HBBBHHH", blob, o + 12)
        # the texture register: an effect texture (kind 4) carries it at +6 (in-game: def_light_texture_r_0 = t2,
        # bloom_texture = t1, distortion = t2); the engine's own buffers (kind 3: attributes, lighting) at +4 (t10..t15)
        slot = blob[o + 6] if kind == 4 else blob[o + 4]
        raw8 = blob[o + 4:o + 12]
        recs.append({"name": name, "kind": KINDS.get(kind, f"kind{kind}"), "offset": off, "count": cnt, "a": a, "b": b,
                     "elem": elem, "slot": slot, "raw8": raw8.hex()})
    i = blob.find(b"DXBC")
    return {"version": ver, "header_len": head_len, "dxbc_len": dxbc_len, "dxbc_at": i,
            "id": blob[i + 4:i + 20].hex() if i >= 0 else None, "records": recs}


def main() -> int:
    table = json.loads((Path(__file__).resolve().parents[2] / "docs/research/shader_table.json").read_text(encoding="utf-8"))
    h = HashFS(str(Path(ATS) / "effect.scs"))
    for arg in sys.argv[1:] or ["def.fog", "def.tonemap.col.drr.mbdist"]:
        blobs = []
        if arg.endswith(".fso") or arg.endswith(".vso"):
            blobs = [("deferred", arg)]
        else:
            for sid, uses in table["ps"].items():
                for u in uses:
                    if u["effect"] == arg:
                        blobs.append((u["effect"].split(".")[0], u["blob"]))
            blobs = list(dict.fromkeys(blobs))
        if not blobs:
            print(f"== {arg}: not in the table")
            continue
        for fam, blob in blobs:
            folder = {"def": "deferred", "post_scene_fx": "deferred", "eut2": "eut2"}.get(fam, "generic")
            b = h.read(f"effect/{folder}/_shd/{blob}")
            if isinstance(b, str):
                b = b.encode("latin-1", "replace")
            r = reflect(b)
            print(f"\n== {arg}  ({blob}; PS {r['id'][:16]}; header {r['header_len']} B, DXBC {r['dxbc_len']} B)")
            for rec in r["records"]:
                if rec["kind"] == "const":
                    ty = TYPES.get((rec["a"], rec["b"]), f"type({rec['a']},{rec['b']})")
                    arr = f"[{rec['count']}]" if rec["count"] > 1 and ty != "float4x4" and ty != "float3x4" else ""
                    print(f"   b0 @{rec['offset']:>4}  {ty:<9s}{arr:<5s} {rec['name']}"
                          + (f"   (elem {rec['elem']}, rows {rec['count']})" if ty.endswith("x4") else ""))
                elif rec["kind"] in ("texture", "engine texture"):
                    print(f"   t{rec['slot']:<2d}        {rec['name']:<44s} {rec['kind']}" + (f"   (raw {rec['raw8']})" if rec['b'] != 41 else ""))
                else:
                    print(f"   {rec['kind']}  {rec['name']}  (count {rec['count']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
