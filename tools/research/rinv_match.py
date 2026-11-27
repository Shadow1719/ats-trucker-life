"""0.74.23: name the passes of a render capture by their SHAPE (F0, the in-world half).

The game makes every shader at start, before our plugin loads, so a capture names them only as objects (PS ?xxxxxx).
But each draw shows which texture slots the shader read (t0..t15), what it wrote (the target's format and size) and
how many vertices it drew; the effect archive (shader_table.json, the SHDO interfaces) says which slots each effect's
pixel shader declares. A full-screen pass (3 / 4 / 6 vertices) with slots {t0, t1, t12, t14} and an sRGB8 target is
def.tonemap.col.drr.*; {t10, t11, t13..t15} is def.compose.lighting; {t2, t3, t12, t13, t15} with a 1 KB constant
range is def.apply.light.sun. The order of the passes (shadows -> G-buffer -> lights -> compose -> adapt -> bloom ->
tonemap -> resize -> UI) is the same as Snowymoon's frame.txt.

    python tools/research/rinv_match.py <render_inventory_*.txt> [--table docs/research/shader_table.json]

For every pixel shader object of the capture: the slots it was seen with, the passes it drew in, and the effects whose
declared slots fit (exact first, then the ones whose declared slots are a subset of the seen ones - the engine binds
more than a shader declares, never less). Prints the frame's small draws in order with their best name.
"""
from __future__ import annotations

import argparse
import collections
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parents[2]
PASS = re.compile(r"^#(\d+) (?:\[#\d+\] )?PASS  (.*?)  - (\d+) draws")
DRAW = re.compile(r"^\s+PS (\?[0-9a-f]{6}|[0-9a-f]{16}) x(\d+)(?: \((\d+) vertices/indices\))?.*?   (.*?)(?:  dumps.*)?$")
SLOT = re.compile(r"\bt(\d+)=R(\d+)")
CB = re.compile(r"\bb0=(\d+)B")


def declared(table: dict) -> dict[str, tuple[frozenset, int, str]]:
    """effect name -> (texture slots it declares, bytes of its b0, family)."""
    out = {}
    lay = table.get("layout") or {}
    for sid, uses in table["ps"].items():
        recs = lay.get(sid)
        if not recs:
            continue
        slots = frozenset(r["slot"] for r in recs if r["kind"] in ("texture", "engine texture"))
        cb = max((r["offset"] + r["count"] * max(16, r.get("elem", 16)) for r in recs if r["kind"] == "const"), default=0)
        for u in uses:
            out[f"{u['effect']}#{u['pass']}"] = (slots, cb, u["effect"].split(".")[0])
    return out


def parse(text: str):
    passes, cur = [], None
    for line in text.splitlines():
        m = PASS.match(line)
        if m:
            cur = {"n": int(m.group(1)), "head": m.group(2), "draws": int(m.group(3)), "shaders": []}
            passes.append(cur)
            continue
        if cur is None:
            continue
        d = DRAW.match(line)
        if d:
            slots = frozenset(int(s) for s, _ in SLOT.findall(d.group(4)))
            cb = int(CB.search(d.group(4)).group(1)) if CB.search(d.group(4)) else 0
            verts = int(d.group(3)) if d.group(3) else 0
            n = int(d.group(2))
            cur["shaders"].append({"ps": d.group(1), "n": n, "verts": verts, "small": n > 0 and verts // n <= 6, "slots": slots, "cb": cb})
    return passes


def match(seen: frozenset, cb: int, decl: dict, fullscreen: bool) -> list[tuple[int, str]]:
    out = []
    for name, (slots, dcb, fam) in decl.items():
        if fullscreen and fam not in ("def", "post_scene_fx", "dry", "ui", "yuv2rgb"):
            continue
        if not fullscreen and fam != "eut2":
            continue
        if not slots <= seen:
            continue
        extra = len(seen - slots)
        cbfit = 0 if dcb <= cb else 1                         # a declared cbuffer larger than the bound range: unlikely
        score = extra * 2 + cbfit * 3 + (0 if slots == seen else 1)
        out.append((score, name))
    out.sort()
    best = out[:6]
    return [(s, n) for s, n in best if s <= best[0][0] + 2] if best else []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("capture")
    ap.add_argument("--table", default=str(HERE / "docs" / "research" / "shader_table.json"))
    a = ap.parse_args()
    table = json.loads(Path(a.table).read_text(encoding="utf-8"))
    decl = declared(table)
    passes = parse(Path(a.capture).read_text(encoding="utf-8", errors="replace"))
    # one frame: up to the first overlay boundary (the capture holds three)
    seen_by_ps: dict[str, dict] = {}
    for p in passes:
        for sh in p["shaders"]:
            e = seen_by_ps.setdefault(sh["ps"], {"slots": set(), "cb": 0, "passes": [], "small": False, "n": 0})
            e["slots"] |= sh["slots"]
            e["cb"] = max(e["cb"], sh["cb"])
            e["passes"].append(p["n"])
            e["small"] = e["small"] or sh["small"]
            e["n"] += sh["n"]
    print(f"{len(passes)} passes, {len(seen_by_ps)} pixel shaders\n")
    print("FULL-SCREEN DRAWS IN ORDER (first frame) - the shape's best names")
    first_boundary = None
    names: dict[str, str] = {}
    for p in passes:
        for sh in p["shaders"]:
            if not sh["small"]:
                continue
            e = seen_by_ps[sh["ps"]]
            cands = match(frozenset(e["slots"]), e["cb"], decl, True)
            tag = ", ".join(f"{n}" + (f" (+{s})" if s else "") for s, n in cands[:3]) or "-"
            names.setdefault(sh["ps"], cands[0][1] if cands else "")
            print(f"  #{p['n']:<3d} {p['head'][:70]:<70s}  PS {sh['ps']}  t{{{','.join(str(x) for x in sorted(e['slots']))}}} b0={e['cb']}B  -> {tag}")
        if any("overlay frame boundary" in s for s in ()):      # (boundaries are not PASS lines)
            break
    print("\nOBJECT DRAWS (eut2 materials) - the busiest shaders")
    busy = sorted(((e["n"], ps) for ps, e in seen_by_ps.items() if not e["small"]), reverse=True)[:12]
    for n, ps in busy:
        e = seen_by_ps[ps]
        cands = match(frozenset(e["slots"]), e["cb"], decl, False)
        fams = collections.Counter(nm.split("#")[0].rsplit(".", 1)[0] for _s, nm in cands)
        print(f"  PS {ps}  x{n:<5d} t{{{','.join(str(x) for x in sorted(e['slots']))}}}  -> {', '.join(f'{k} ({v})' for k, v in fams.most_common(3)) or '-'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
