"""0.74.25.50: builds companion/data/station_tour.json - one stop per distinct gas station piece of the game + DLC.

the maintainer 2026-11-01: map mods reuse the game's own pieces, so mark each piece once (shop door, parking, pumps) instead
of every station on every map. The pieces:
- every gas prefab (prefab/gas/*.ppd);
- every model that makes a station's look: shop buildings, canopies, pumps, truck stop shops (the building models of
  the stock output + the non-building ones our local parser patch keeps near gas prefabs: usa-stationModels.json).

A greedy cover picks the fewest places that show every piece at least once: a place = one gas prefab placement (or a
'trigger only' cluster) with the pieces standing within RADIUS of it; base-game places first, then near a city.
The truck lands on the prefab's origin node (a road point, so never inside a building).

Input: the JSON of the truckermudgeon/maps parser (GPL-3.0; RUN for data only, none of its code is here), run with
our data-only patch (usa-stationModels.json). Usage:  python tools/map/station_tour.py <parser out dir>
"""
from __future__ import annotations

import json
import math
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "companion" / "data" / "station_tour.json"
RADIUS = 90.0            # m: a piece belongs to the station when it stands this close to a gas prefab
TRIGGER_ONLY = re.compile(r"trigger_only")
# the models that make a station's look (path words); drains, lamps, bins, signs posts are not pieces to mark
PIECE = re.compile(r"(gas_shop|gas_station|/gas/|truck_stop|truckstop|/shop/.*(gas|fuel|stop)|canopy|roof_gas|"
                   r"fuel_pump|gas_pump|pump_)", re.I)
NOT_PIECE = re.compile(r"(drain|rumble|lamp|light|bin|trash|bench|sign_post|curb|kerb|decal|grass|bush|tree)", re.I)


def load(d: Path, name: str):
    p = d / f"usa-{name}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


def heading(node: dict) -> float:
    """The game's yaw from the node quaternion [w, x, y, z]."""
    q = node.get("rotationQuat") or [1, 0, 0, 0]
    return 2.0 * math.atan2(q[2], q[0])


def short(path: str) -> str:
    return path.rsplit("/", 1)[-1].rsplit(".", 1)[0]


def main(src: Path) -> dict:
    pd = {d["token"]: d for d in load(src, "prefabDescriptions")}
    gas_tokens = {t for t, d in pd.items() if "/gas/" in d["path"]}
    prefabs = [p for p in load(src, "prefabs") if p["token"] in gas_tokens]
    nodes = {n["uid"]: n for n in load(src, "nodes")}
    cities = load(src, "cities")
    countries = {c["token"]: c.get("name", c["token"]) for c in load(src, "countries")}

    # the station pieces standing anywhere near a gas prefab
    md = {d["token"]: d["path"] for d in load(src, "modelDescriptions")}
    items = [(m["token"], md[m["token"]], m["x"], m["y"]) for m in load(src, "models") if m["token"] in md]
    items += [(m["token"], m["path"], m["x"], m["y"]) for m in load(src, "stationModels") if m.get("path")]
    G = 200.0
    grid = defaultdict(list)
    for t, path, x, y in items:
        if PIECE.search(path) and not NOT_PIECE.search(path):
            grid[(math.floor(x / G), math.floor(y / G))].append((t, path, x, y))

    def pieces_near(x, y):
        out = set()
        gx, gy = math.floor(x / G), math.floor(y / G)
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                for t, path, mx, my in grid.get((gx + i, gy + j), ()):
                    if (mx - x) ** 2 + (my - y) ** 2 <= RADIUS ** 2:
                        out.add(path)
        return out

    def near_city(x, y):
        if not cities:
            return None, None, 0.0
        c = min(cities, key=lambda c: (c["x"] - x) ** 2 + (c["y"] - y) ** 2)
        return c.get("name"), countries.get(c.get("countryToken"), c.get("countryToken")), math.hypot(c["x"] - x, c["y"] - y)

    # places: each gas prefab placement; 'trigger only' ones (one per pump) merged into one place per station
    places = []
    seen_trigger = []
    count = defaultdict(int)
    for p in prefabs:
        count[p["token"]] += 1
    for p in prefabs:
        path = pd[p["token"]]["path"]
        if TRIGGER_ONLY.search(path):
            if any(abs(p["x"] - q["x"]) < 60 and abs(p["y"] - q["y"]) < 60 for q in seen_trigger):
                continue
            seen_trigger.append(p)
        uids = p.get("nodeUids") or []
        k = p.get("originNodeIndex", 0)
        n = nodes.get(uids[k] if 0 <= k < len(uids) else None) or next((nodes[u] for u in uids if u in nodes), None)
        if n is None:
            continue
        covers = {path} | pieces_near(p["x"], p["y"])
        places.append({"p": p, "path": path, "node": n, "covers": covers, "dlc": p.get("dlcGuard", 0) or 0})

    every = set().union(*(pl["covers"] for pl in places)) if places else set()
    cells = defaultdict(set)                   # in how many towns (2 km cells) each piece stands: 1 = a landmark
    for pl in places:
        for x in pl["covers"]:
            cells[x].add((math.floor(pl["p"]["x"] / 2000), math.floor(pl["p"]["y"] / 2000)))
    used = {x: len(c) for x, c in cells.items()}
    todo = set(every)
    stops = []
    while todo:
        best = max(places, key=lambda pl: (len(pl["covers"] & todo), pl["dlc"] == 0, -pl["dlc"]))
        new = best["covers"] & todo
        if not new:
            break
        todo -= new
        places.remove(best)
        p, n = best["p"], best["node"]
        city, state, dist = near_city(p["x"], p["y"])
        trig = bool(TRIGGER_ONLY.search(best["path"]))
        new_pieces = sorted(short(x) for x in new if x != best["path"])
        new_models = sorted((x for x in new if x != best["path"]), key=lambda x: -used[x])
        if best["path"] in new:
            name = short(best["path"])
        else:
            name = ", ".join(short(x) for x in new_models[:3]) or short(best["path"])
        stops.append({
            "id": f"{p['uid']}",
            "kind": "trigger" if trig else ("prefab" if best["path"] in new else "model"),
            "name": name,
            "prefab": short(best["path"]),
            "new": new_pieces,
            "x": round(n["x"], 2), "h": round(n.get("z", 0.0), 2), "z": round(n["y"], 2), "a": round(heading(n), 4),
            "city": city, "state": state, "km": round(dist / 1000, 1),
            "count": count[p["token"]], "dlc": best["dlc"],
            "reused": max((used[x] for x in new), default=1),
        })
    # the order: the gas prefabs, then the pieces map mods reuse (seen at 2+ places), then the landmarks of one place
    order = {"prefab": 0, "model": 1, "trigger": 1}
    stops.sort(key=lambda s: (order[s["kind"]], s["reused"] < 2, s["x"]))
    version = (src / "usa-version.txt").read_text(encoding="utf-8").strip() if (src / "usa-version.txt").exists() else ""
    data = {"game": version, "pieces": len(every), "gas_prefabs": len(gas_tokens), "stops": stops}
    OUT.write_text(json.dumps(data, indent=1), encoding="utf-8")
    return data


if __name__ == "__main__":
    d = main(Path(sys.argv[1]))
    kinds = defaultdict(int)
    for s in d["stops"]:
        kinds[s["kind"]] += 1
    print(f"{len(d['stops'])} stops cover {d['pieces']} pieces ({d['gas_prefabs']} gas prefabs) - {dict(kinds)}")
