"""Road surface data for the app: every road of the parsed map with the template look of each side.

Research 2026-10-11 (docs/research/road_surface_2026-10.md). The telemetry gives every asphalt the same substance
("road"); the map item of a road carries rightTemplateLook / leftTemplateLook (or a plain road `material`). The stock
truckermudgeon parser drops them; the local patch in maps-main/packages/clis/parser/game-files/sector-parser.ts
(toRoad) keeps them. Run the parser with NODE_OPTIONS=--max-old-space-size=10240 (it needs ~8 GB).

Output: road_surface.json - line segments of every road's centre line (the same cubic Hermite curve the game and
truckermudgeon use), in a 250 m grid, each naming the look of its right / left side (an index into "looks");
companion/road_surface.py groups the looks into classes.

    python tools/map/road_surface.py [--map C:\\ade\\work\\maps\\out2] [--out <data>/road_surface.json]

Limits: prefabs (junctions, truck stops) are not roads. 0.73.38: map mods too - parse with TL_MODS (the parser's
zip-archive.ts patch) and pass the same archive names with --mods "a.scs|b.scs|workshop 123"; the app compares them
with the active map mods (mod_scan.map_check).
"""
from __future__ import annotations

import argparse
import collections
import json
import math
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from companion.road_surface import MATERIALS, classify  # noqa: E402

CELL = 250.0


def spline(p0, r0, p1, r1):
    """The road's centre line: cubic Hermite between the two nodes (same as the game / truckermudgeon)."""
    steps = min(8, int(abs(math.tan(r0 - r1)) * 20) + 1)
    d = math.dist(p0, p1)
    m0 = (math.cos(r0) * d, math.sin(r0) * d)
    m1 = (math.cos(r1) * d, math.sin(r1) * d)
    pts = []
    for i in range(steps + 1):
        t = i / steps
        t2, t3 = t * t, t * t * t
        a, b, c, e = 2 * t3 - 3 * t2 + 1, t3 - 2 * t2 + t, -2 * t3 + 3 * t2, t3 - t2
        pts.append((a * p0[0] + b * m0[0] + c * p1[0] + e * m1[0], a * p0[1] + b * m0[1] + c * p1[1] + e * m1[1]))
    return pts


def look_of(road: dict, side: str) -> str | None:
    look = road.get(f"{side}TemplateLook")
    if look:
        return look
    mat = road.get("material")
    if side == "right" and mat is not None and not road.get("rightTemplateLook"):
        try:
            return "mat:" + MATERIALS.get(int(mat), f"road_mat_{mat}")
        except ValueError:
            return None
    return None


def build(map_dir: Path) -> dict:
    nodes = {n["uid"]: n for n in json.loads((map_dir / "usa-nodes.json").read_text(encoding="utf-8"))}
    roads = json.loads((map_dir / "usa-roads.json").read_text(encoding="utf-8"))
    looks: list[str] = []
    index: dict[str, int] = {}

    def idx(name):
        if name not in index:
            index[name] = len(looks)
            looks.append(name)
        return index[name]
    cells = collections.defaultdict(list)
    meters = collections.Counter()
    by_look = collections.Counter()
    for r in roads:
        if r.get("hidden"):
            continue
        a, b = nodes.get(r["startNodeUid"]), nodes.get(r["endNodeUid"])
        right = look_of(r, "right")
        if not a or not b or not right or classify(right) == "rail":
            continue
        left = look_of(r, "left") or right
        ri, li = idx(right), idx(left)
        meters[classify(right)] += r.get("length") or 0
        by_look[right] += r.get("length") or 0
        pts = spline((a["x"], a["y"]), a["rotation"], (b["x"], b["y"]), b["rotation"])
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            seg = [round(x1, 1), round(y1, 1), round(x2, 1), round(y2, 1), ri, li]
            keys = {(int(x // CELL), int(y // CELL)) for x, y in ((x1, y1), (x2, y2), ((x1 + x2) / 2, (y1 + y2) / 2))}
            for k in keys:
                cells[f"{k[0]},{k[1]}"].append(seg)
    return {"version": 1, "cell": CELL, "looks": looks, "cells": cells,
            "meters": {k: round(v) for k, v in meters.most_common()},
            "by_look": {k: round(v) for k, v in by_look.most_common()}}


def main() -> int:
    data = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ATSDriverExpenses"
    ap = argparse.ArgumentParser()
    ap.add_argument("--map", default=r"C:\ade\work\maps\out2")
    ap.add_argument("--out", default=str(data / "road_surface.json"))
    ap.add_argument("--mods", default="", help='the map mods parsed with it: "a.scs|b.scs|workshop 123"')
    a = ap.parse_args()
    res = build(Path(a.map))
    res["mods"] = sorted(m.strip() for m in a.mods.split("|") if m.strip())
    Path(a.out).write_text(json.dumps(res, separators=(",", ":")), encoding="utf-8")
    total = sum(res["meters"].values()) or 1
    print(f"{sum(len(v) for v in res['cells'].values())} segments in {len(res['cells'])} cells, "
          f"{len(res['looks'])} looks -> {a.out} ({Path(a.out).stat().st_size / 1e6:.1f} MB)")
    for k, v in res["meters"].items():
        print(f"  {k:9s} {v / 1609.344:8.0f} mi  {100 * v / total:5.1f}%")
    print("  top looks:", ", ".join(f"{k} {100 * v / total:.1f}%" for k, v in list(res["by_look"].items())[:12]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
