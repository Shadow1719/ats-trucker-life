"""Gas stations of the map with their chain (for the 0.48 loyalty cards).

The chain comes from the station prefab's name (prefab/gas/us_gas_hearts_truck_5rows_roof.ppd -> Hearts) or, for the
many "trigger only" stations whose look is built from map models, from the nearest branded model within NEAR_M
(model/building/shop/gas_shop_chemron_01.pmd -> Chemron). Stations without a known chain are "independent".

    python tools/map/gas_stations.py [--map C:\\ade\\work\\maps\\out2] [--out companion/data/gas_stations.json]
"""
from __future__ import annotations

import argparse
import collections
import json
import math
from pathlib import Path

NEAR_M = 80.0
# keyword in a prefab / model path -> chain name as the game shows it (fictional SCS brands)
CHAINS = (("gallon", "Gallon Oil"), ("chemron", "Chemron"), ("hearts", "Hearts"), ("vortex", "Vortex"),
          ("greenpetrol", "Green Petrol"), ("green_petrol", "Green Petrol"), ("fusion", "Fusion"), ("aron", "Aron"),
          ("_naf", "NAF"), ("_gp_", "GP"), ("_gp.", "GP"), ("station1_gp", "GP"), ("corner_gp", "GP"),
          ("gas_gp", "GP"), ("_wp_", "WP"), ("gas_wp", "WP"), ("bucees", "Buc-ee's"))


def chain_of(path: str) -> str | None:
    p = path.lower()
    for key, name in CHAINS:
        if key in p:
            return name
    return None


def build(map_dir: Path) -> dict:
    pois = json.loads((map_dir / "usa-pois.json").read_text(encoding="utf-8"))
    by_prefab = collections.defaultdict(list)
    for p in pois:
        if p.get("icon") == "gas_ico":
            by_prefab[p["prefabUid"]].append(p)
    descs = {d["token"]: d["path"] for d in json.loads((map_dir / "usa-modelDescriptions.json").read_text(encoding="utf-8"))}
    branded = [(m["x"], m["y"], chain_of(descs.get(m["token"], ""))) for m in
               json.loads((map_dir / "usa-models.json").read_text(encoding="utf-8"))]
    branded = [b for b in branded if b[2]]
    grid = collections.defaultdict(list)
    for x, y, c in branded:
        grid[(int(x // 200), int(y // 200))].append((x, y, c))
    stations, how = [], collections.Counter()
    for uid, ps in by_prefab.items():
        x = sum(p["x"] for p in ps) / len(ps)
        y = sum(p["y"] for p in ps) / len(ps)
        chain = chain_of(ps[0]["prefabPath"])
        if chain:
            how["prefab"] += 1
        else:
            best, bd = None, NEAR_M
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for mx, my, c in grid.get((int(x // 200) + dx, int(y // 200) + dy), ()):
                        d = math.hypot(mx - x, my - y)
                        if d < bd:
                            best, bd = c, d
            chain = best
            how["model" if chain else "independent"] += 1
        stations.append({"x": round(x, 1), "y": round(y, 1), "chain": chain or "independent"})
    return {"version": 1, "stations": stations, "how": dict(how),
            "chains": dict(collections.Counter(s["chain"] for s in stations).most_common())}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--map", default=r"C:\ade\work\maps\out2")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[2] / "companion" / "data" / "gas_stations.json"))
    a = ap.parse_args()
    res = build(Path(a.map))
    Path(a.out).write_text(json.dumps(res, separators=(",", ":")), encoding="utf-8")
    print(len(res["stations"]), "stations", res["how"], res["chains"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
