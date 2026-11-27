"""Sleep spots from the parsed map (truckermudgeon/maps parser output, <out>/usa-*.json): every place the game lets
you sleep (parking icon), classified as motel / truck_stop / rest_area / parking, with its world position.

    python tools/map/sleep_spots.py [--map C:\\ade\\work\\maps\\out] [--out <data>/sleep_spots.json]

How a spot is classified (research 2026-10-10, brief section 2):
* prefab-based parking: prefab/motel/* -> motel; prefab/gas/* -> truck_stop; garages, dealers, truck washes,
  service, depots are left out (not a place on the road to spend the night);
* trigger-based parking (sleep areas placed in the map): a motel building model (model/building/hotel/*motel*)
  within MOTEL_M -> motel; a gas station within GAS_M -> truck_stop; a rest-area building model
  (restarea*, *reststop*, *rest_stop*, park_toilet: toilets / shelters) within REST_M -> rest_area; else parking.
* OVERRIDES (below) correct single spots by rounded position when the guess is wrong.
Limits: the parser reads the base game and the official DLCs only, not map mods (C2C, Canada...).
"""
from __future__ import annotations

import argparse
import collections
import json
import math
import os
from pathlib import Path

GAS_M, MOTEL_M, REST_M = 150.0, 150.0, 200.0
SKIP_PREFABS = ("prefab/garage_player/", "prefab/truck_dealer/", "prefab/truck_wash/", "prefab/service/", "prefab/depots/")
OVERRIDES: dict[tuple[int, int], str] = {}      # (round(x), round(y)) -> type, filled when a spot is checked in game


class Grid:
    def __init__(self, pts, cell=500.0):
        self.cell, self.g = cell, collections.defaultdict(list)
        for p in pts:
            self.g[(int(p[0] // cell), int(p[1] // cell))].append(p)

    def within(self, x, y, r) -> bool:
        cx, cy = int(x // self.cell), int(y // self.cell)
        return any(math.hypot(x - p[0], y - p[1]) <= r
                   for dx in (-1, 0, 1) for dy in (-1, 0, 1) for p in self.g.get((cx + dx, cy + dy), []))


def classify(map_dir: Path) -> list[dict]:
    pois = json.loads((map_dir / "usa-pois.json").read_text(encoding="utf-8"))
    models = json.loads((map_dir / "usa-models.json").read_text(encoding="utf-8"))
    desc = json.loads((map_dir / "usa-modelDescriptions.json").read_text(encoding="utf-8"))
    path_of = {d.get("token"): str(d.get("path", "")).lower() for d in desc} if isinstance(desc, list) else \
              {k: str(v.get("path", "")).lower() for k, v in desc.items()}
    motel_tokens = {t for t, p in path_of.items() if "/hotel/" in p and "motel" in p and "abandoned" not in p}
    rest_tokens = {t for t, p in path_of.items()                    # rest-area toilets / shelters, not restaurants
                   if any(w in p for w in ("/parking/restarea", "reststop", "rest_stop", "park_toilet"))}
    motels = Grid([(m["x"], m["y"]) for m in models if m.get("token") in motel_tokens])
    rests = Grid([(m["x"], m["y"]) for m in models if m.get("token") in rest_tokens])
    gas = Grid([(p["x"], p["y"]) for p in pois if p.get("icon") == "gas_ico"])
    spots = []
    for p in pois:
        if p.get("icon") != "parking_ico":
            continue
        x, y, pre = p["x"], p["y"], (p.get("prefabPath") or "")
        if pre:
            if pre.startswith(SKIP_PREFABS):
                continue
            kind = "motel" if pre.startswith("prefab/motel/") else "truck_stop" if pre.startswith("prefab/gas/") else "parking"
            src = "prefab"
        elif motels.within(x, y, MOTEL_M):
            kind, src = "motel", "near_motel_building"
        elif gas.within(x, y, GAS_M):
            kind, src = "truck_stop", "near_gas"
        elif rests.within(x, y, REST_M):
            kind, src = "rest_area", "near_restarea_building"
        else:
            kind, src = "parking", "trigger"
        kind = OVERRIDES.get((round(x), round(y)), kind)
        spots.append({"x": round(x, 1), "y": round(y, 1), "type": kind, "source": src, "dlc": p.get("dlcGuard", 0)})
    return spots


def nearest(spots: list[dict], x: float, y: float, types=None) -> tuple[dict | None, float]:
    """The closest spot (optionally of the given types) and its distance in metres."""
    best, bd = None, float("inf")
    for s in spots:
        if types and s["type"] not in types:
            continue
        d = math.hypot(s["x"] - x, s["y"] - y)
        if d < bd:
            best, bd = s, d
    return best, bd


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--map", default=r"C:\ade\work\maps\out")
    ap.add_argument("--out", default=str(Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ATSDriverExpenses" / "sleep_spots.json"))
    a = ap.parse_args()
    spots = classify(Path(a.map))
    Path(a.out).write_text(json.dumps({"version": 1, "spots": spots}), encoding="utf-8")
    print(len(spots), "spots:", dict(collections.Counter(s["type"] for s in spots)))
    print("by source:", dict(collections.Counter(s["source"] for s in spots)))
    print("written", a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
