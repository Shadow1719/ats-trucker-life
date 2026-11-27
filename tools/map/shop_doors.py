"""0.74.25.55: companion/data/shop_doors.json from the door research (docs/research/doors_2026-11-01/station_doors.json):
one shop entrance per gas station, world x / y (height) / z + the door's outward direction (nx, nz).

    python tools/map/shop_doors.py

Rows: [x, y, z, nx, nz] (metres, 2 decimals; direction 3). Built from the vanilla 1.61 map + DLC (map mods: not yet)."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "docs" / "research" / "doors_2026-11-01" / "station_doors.json"
OUT = ROOT / "companion" / "data" / "shop_doors.json"

rows, seen = [], set()
for s in json.loads(SRC.read_text(encoding="utf-8")):
    e = s["entrance"]
    key = (round(e["x"], 1), round(e["z"], 1))
    if key in seen:                                   # two stations sharing one shop
        continue
    seen.add(key)
    rows.append([round(e["x"], 2), round(e["y"], 2), round(e["z"], 2), round(e["nx"], 3), round(e["nz"], 3)])
rows.sort()
OUT.write_text(json.dumps({"version": 1, "source": "vanilla 1.61.3 + DLC map, door research 2026-11-01",
                           "doors": rows}, separators=(",", ":")), encoding="utf-8")
print(len(rows), "doors ->", OUT, OUT.stat().st_size, "bytes")
