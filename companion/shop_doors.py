"""0.74.25.55: the shop doors around the truck (the maintainer 2026-11-01: "a working shopping menu - so we do not have them for
nothing"). companion/data/shop_doors.json (tools/map/shop_doors.py) = one entrance per gas station shop, from the
station models' own door faces (docs/research/doors_2026-11-01). The app sends the core the doors near the truck
(SHOPDOORS); the core shows "[F] Shop" when you stand at one on foot and sends "shop_door" when F is pressed."""
from __future__ import annotations

from . import res  # 0.80.0: the Framework's / the addons' own files (res.find)
import json
import math
from pathlib import Path

DATA = res.find("data", "shop_doors.json")
RADIUS_M = 1500.0          # sent when the truck is within this of a door (a walk from the parking is a few hundred m)
MAX_SENT = 24


class ShopDoors:
    def __init__(self, path: Path = DATA):
        try:
            self.doors = [tuple(float(v) for v in r[:5]) for r in json.loads(Path(path).read_text(encoding="utf-8"))["doors"]]
        except (OSError, ValueError, KeyError, TypeError):
            self.doors = []
        self.cell = 2000.0
        self.grid: dict = {}
        for i, d in enumerate(self.doors):
            self.grid.setdefault((int(d[0] // self.cell), int(d[2] // self.cell)), []).append(i)

    def near(self, x: float, z: float, radius: float = RADIUS_M, limit: int = MAX_SENT) -> list:
        """The doors within radius of (x, z), nearest first: [(index, (x, y, z, nx, nz)), ...]."""
        if not self.doors or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in (x, z)):
            return []
        cx, cz, k = int(x // self.cell), int(z // self.cell), int(radius // self.cell) + 1
        out = []
        for i in range(cx - k, cx + k + 1):
            for j in range(cz - k, cz + k + 1):
                for n in self.grid.get((i, j), ()):
                    d = self.doors[n]
                    dist = math.hypot(d[0] - x, d[2] - z)
                    if dist <= radius:
                        out.append((dist, n, d))
        out.sort()
        return [(n, d) for _dist, n, d in out[:limit]]


def command(doors: list) -> str:
    """SHOPDOORS <i>,<x>,<y>,<z>,<nx>,<nz>;...  (empty list = none near)."""
    return "SHOPDOORS " + ";".join(f"{n},{d[0]:.2f},{d[1]:.2f},{d[2]:.2f},{d[3]:.3f},{d[4]:.3f}" for n, d in doors)
