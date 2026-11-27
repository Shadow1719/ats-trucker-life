"""The recruitment agencies (where you hire drivers) -> companion/data/agencies.json, for the ADR course on foot
(the maintainer 2026-11-07: "Cursurile se fac doar mergand fizic la Agency").

Reads our map extraction (C:/ade/work/maps/out2, see docs/research/world_points_2026-11-01.md): the POIs with the
icon recruitment_ico (their prefab's place, game x / z) and the nearest city. Map mods' agencies are not in it.
    python tools/map/agencies.py [<out2 folder>]
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

OUT2 = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(r"C:\ade\work\maps\out2")
DEST = Path(__file__).resolve().parents[2] / "companion" / "data" / "agencies.json"


def main() -> int:
    pois = json.loads((OUT2 / "usa-pois.json").read_text(encoding="utf-8"))
    cities = json.loads((OUT2 / "usa-cities.json").read_text(encoding="utf-8"))
    rows = []
    for p in pois:
        if p.get("icon") != "recruitment_ico":
            continue
        x, z = float(p["x"]), float(p["y"])
        c = min(cities, key=lambda c: math.hypot(c["x"] - x, c["y"] - z))
        rows.append({"x": round(x, 1), "z": round(z, 1), "city": c["name"], "state": c["countryToken"],
                     "prefab": Path(p.get("prefabPath") or "").stem})
    rows.sort(key=lambda r: (r["state"], r["city"]))
    DEST.write_text(json.dumps({"source": "ATS map extraction (1.60.1.8 + official DLC), recruitment_ico POIs",
                                "agencies": rows}, indent=1) + "\n", encoding="utf-8")
    print(f"{len(rows)} agencies -> {DEST}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
