"""2026-11-09: companion/data/pumps.json = every fuel pump of the map, world x / y (height) / z, for refuel on foot (the maintainer: "te duci la pompa sa iei pistolul"; "toate pompele au
aceeasi textura sau ceva similar"; on the stand's mesh, the nozzle on its hook: "there you go. asta e partea comuna in toate statiile. unde gasesti asta acolo e benzinarie").
Sources, from docs/research/pumps_2026-11-09 (scan_pumps.py, scan_stands.py -> C:/ade/research/pumps/pump_models*.json):
  - the pump stands: models with a *_gas_pump texture, placed on the map (usa-stationModels.json, the parser's data-only patch; the stock export keeps only buildings);
  - a canopy prefab's own pump-sized invisible boxes, where no stand stands (a station built into its prefab).
Prefab placement: the description's node at originNodeIndex lands on the item's first map node, turned by the difference of their rotations; checked against the item's other node.
    python tools/map/pumps.py
Rows: [x, y, z]. The map mods are not in here."""
import collections
import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RES = Path(r"C:\ade\research\pumps")
MAP = Path(r"C:\ade\work\maps\out161")
DOORS = ROOT / "docs" / "research" / "doors_2026-11-01"
OUT = ROOT / "companion" / "data" / "pumps.json"
NEAR_POI = 130.0
# a stand with the pump and its nozzles; not an air pump, a trash can with the brand's sticker, an oil service
STAND = re.compile(r"(_stand|stand_|gas_single|_single_|truckstop|travel_plaza|wa_hearts|loves|gas_stand)", re.I)
NOT_FUEL = re.compile(r"air_pump|trashcap|oil_service|waterpump|gloves|static\.pmd", re.I)


def load(name):
    return json.loads((MAP / f"usa-{name}.json").read_text(encoding="utf-8"))


def spots_of(v):
    """the pumps of one model, its own space: the faces of the pump texture that stand (not the island under them, not the sign on top), one per 1.6 m"""
    parts = [f for f in v.get("pump_faces") or [] if f["floor"] <= 1.6 and f["size"][1] >= 0.3 and max(f["size"][0], f["size"][2]) <= 1.7 and f["floor"] + f["size"][1] <= 3.4 and f["verts"] >= 20]
    parts.sort(key=lambda f: -f["verts"])
    out = []
    for f in parts:
        for c in out:
            if math.hypot(c[0] - f["c"][0], c[1] - f["c"][1]) < 1.6:
                break
        else:
            out.append((f["c"][0], f["c"][1], f["floor"]))
    if not out:
        out = [(b["c"][0], b["c"][1], b["floor"]) for b in v.get("boxes") or []]
    return out


def main() -> int:
    prefab_models = json.loads((RES / "pump_models.json").read_text(encoding="utf-8"))
    stands = json.loads((RES / "pump_models2.json").read_text(encoding="utf-8"))
    gas = json.loads((DOORS / "gas_prefabs.json").read_text(encoding="utf-8"))
    ppd_to_pmd = {g["prefab"]: g.get("pmd") for g in gas}
    pois = [p for p in load("pois") if p.get("icon") == "gas_ico"]
    want = {p.get("prefabPath") for p in pois if p.get("prefabPath")}
    desc = {x["token"]: x for x in load("prefabDescriptions")}
    nodes = {n["uid"]: n for n in load("nodes")}
    grid = collections.defaultdict(list)
    for p in pois:
        grid[(int(p["x"] // NEAR_POI), int(p["y"] // NEAR_POI))].append(p)

    def near_poi(x, z):
        cx, cz = int(x // NEAR_POI), int(z // NEAR_POI)
        return any(math.hypot(q["x"] - x, q["y"] - z) < NEAR_POI for i in (-1, 0, 1) for j in (-1, 0, 1) for q in grid.get((cx + i, cz + j), ()))

    # the stands
    rows = []
    kinds = collections.Counter()
    for it in load("stationModels"):
        path = it.get("path") or ""
        v = stands.get(path)
        if not v or NOT_FUEL.search(path) or not isinstance(it.get("rotation"), (int, float)):
            continue
        spots = spots_of(v)
        if not spots or not near_poi(it["x"], it["y"]):
            continue
        # a map node's rotation turns (x, z) of the model the same way a prefab's does (checked on the prefabs below: see the check)
        ca, sa = math.cos(it["rotation"]), math.sin(it["rotation"])
        for px, pz, fl in spots:
            rows.append([round(it["x"] + px * ca - pz * sa, 2), round((it.get("z") or 0) + fl, 2), round(it["y"] + px * sa + pz * ca, 2)])
        kinds[path] += 1
    print("stands placed", sum(kinds.values()), "pumps", len(rows))
    # the prefabs' own, where no stand is near
    cell = collections.defaultdict(list)
    for r in rows:
        cell[(int(r[0] // 8), int(r[2] // 8))].append(r)
    checks = []
    added = 0
    for it in load("prefabs"):
        de = desc.get(it["token"])
        if not de or de["path"] not in want:
            continue
        pm = prefab_models.get(ppd_to_pmd.get(de["path"]) or "")
        if not pm or pm.get("fail"):
            continue
        spots = spots_of(pm)
        if not spots:
            continue
        uids = it.get("nodeUids") or []
        oi = it.get("originNodeIndex", 0)
        if oi >= len(de["nodes"]) or not uids or uids[0] not in nodes:
            continue
        mn, dn = nodes[uids[0]], de["nodes"][oi]
        ang = mn["rotation"] - dn["rotation"]
        ca, sa = math.cos(ang), math.sin(ang)

        def place(px, pz):
            dx, dz = px - dn["x"], pz - dn["y"]
            return mn["x"] + dx * ca - dz * sa, mn["y"] + dx * sa + dz * ca

        if len(uids) > 1 and uids[1] in nodes and len(de["nodes"]) > 1:
            other = de["nodes"][1 if oi == 0 else 0]
            ox, oz = place(other["x"], other["y"])
            checks.append(math.hypot(ox - nodes[uids[1]]["x"], oz - nodes[uids[1]]["y"]))
        for px, pz, fl in spots:
            x, z = place(px, pz)
            k = (int(x // 8), int(z // 8))
            if near_poi(x, z) and not any(math.hypot(q[0] - x, q[2] - z) < 3.5 for i in (-1, 0, 1) for j in (-1, 0, 1) for q in cell[(k[0] + i, k[1] + j)]):
                rows.append([round(x, 2), round(mn["z"] + fl, 2), round(z, 2)])
                added += 1
    rows.sort()
    seen = collections.defaultdict(list)
    keep = []
    for r in rows:
        k = (int(r[0] // 2), int(r[2] // 2))
        if any(math.hypot(q[0] - r[0], q[2] - r[2]) < 1.0 for i in (-1, 0, 1) for j in (-1, 0, 1) for q in seen[(k[0] + i, k[1] + j)]):
            continue
        seen[k].append(r)
        keep.append(r)
    checks.sort()
    if checks:
        print("prefab placement check, metres: median", round(checks[len(checks) // 2], 2), "p95", round(checks[int(len(checks) * 0.95)], 2), "of", len(checks))
    print("from the prefabs' boxes:", added, "->", len(keep), "pumps", OUT)
    OUT.write_text(json.dumps({"version": 2, "source": "ATS 1.61.3.18 map + DLC on the sandbox, 2026-11-09", "pumps": keep}, separators=(",", ":")), encoding="utf-8")
    print(OUT.stat().st_size, "bytes; top stands", kinds.most_common(10))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
