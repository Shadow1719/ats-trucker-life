"""0.46: which surface the truck is on, from the map (the telemetry calls every asphalt "road").

<data>/road_surface.json (tools/map/road_surface.py, shipped as a data pack) holds every road's centre line in a
grid; each segment names the template look (or the plain road material) of its right and left side. A look is the
material set of the road template model: asph_gran puts asphalt_granulated_lgt on the lanes, asph_con concrete, ...
LOOKS groups them; `Surfaces.at(x, z)` returns (class, look) of the side the truck is on, or None off road
(junctions, truck stops and other prefabs have no entry).

The classes follow the texture names only. Granulated / generic asphalt is the most common US road (over half of
the network), so it is plain "asphalt"; whether a look *feels* different in the game is for the player to say.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

MAX_M = 12.0          # farther than this from any road centre line: not on a road (junction, lot, off road)
CLASSES = ("asphalt", "fresh", "worn", "concrete", "patched", "dirty", "gravel", "brick", "parking", "rail", "unknown")
# template look -> class, by the texture each look puts on the driving surface (.pmd material tables, 2026-10-11)
LOOKS = {
    "asph_gran": "asphalt", "asp_gr_drk": "asphalt", "asph_gen": "asphalt",         # granulated light/dark, generic
    "asphalt": "asphalt", "asphalt_ca1": "asphalt", "asphalt_ca2": "asphalt", "asphalt_ca3": "asphalt",
    "asphalt3": "asphalt", "asp_rd_shld": "asphalt", "asp_drk_shld": "asphalt",      # asphalt_us0-3, shoulders
    "asph_fresh": "fresh",
    "asph_gr_curb": "worn",                                                          # edge crumbling into the ground
    "asph_con": "concrete", "asph_con3": "concrete",
    "asph_con2": "patched",                                                          # asphalt laid over concrete
    "asphalt_dirt": "dirty", "asph_dirt2": "dirty",
    "gravelroad1": "gravel", "gravel_dark": "gravel", "gravel_red": "gravel", "dirtroad2": "gravel",
    "reddirtroad1": "gravel", "reddirtroad2": "gravel", "reddirtroad3": "gravel", "dirt_gravel": "gravel",
    "dirt_deb_01": "gravel", "dirt_grav_03": "gravel", "y_gr_path3": "gravel", "y_gr_path4": "gravel",
    "y_gr_path5": "gravel",
    "brick_red": "brick", "parking_base": "parking",
    "default": "rail", "wooden": "rail", "concrete": "rail", "sf_tram": "rail",       # railway / tram templates
}
# plain (non-template) roads: road_material.sii index -> material file stem
MATERIALS = {0: "asphalt", 1: "asphalt_ca1a", 2: "asphalt2", 3: "asphalt2_plates", 4: "asphalt2_plates_full",
             5: "asphalt3", 6: "asphalt4", 7: "ground_path1", 8: "asphalt_old", 9: "asphalt_ground_curb",
             10: "asphalt_dusty", 11: "asphalt_dusty2", 12: "asphalt5", 13: "asphalt6", 14: "asphalt7",
             15: "asphalt8", 16: "asphalt9", 17: "asphalt_nl_1", 18: "asphalt10", 19: "asphalt11", 20: "asphalt12",
             21: "asphalt13", 28: "y_ground_path3", 29: "y_ground_path4", 30: "old_city_road", 31: "y_ground_path5",
             32: "ground_poland", 33: "asphalt_ca1", 34: "asphalt_ca2", 35: "asphalt_ca3"}
MATERIAL_WORDS = (("plates", "concrete"), ("old", "worn"), ("curb", "worn"), ("dusty", "dirty"),
                  ("ground", "gravel"), ("path", "gravel"), ("asphalt", "asphalt"))


def classify(look: str | None) -> str:
    """Class of a look name (template look, or "mat:<material>" for a plain road)."""
    if not look:
        return "unknown"
    if look.startswith("mat:"):
        for word, cls in MATERIAL_WORDS:
            if word in look:
                return cls
        return "unknown"
    return LOOKS.get(look, "unknown")


class Surfaces:
    def __init__(self, data: dict | None = None):
        data = data or {}
        self.cell = float(data.get("cell") or 250.0)
        self.looks = list(data.get("looks") or [])
        self.cells = data.get("cells") or {}

    @classmethod
    def load(cls, path: Path) -> "Surfaces":
        try:
            return cls(json.loads(Path(path).read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return cls()

    def __bool__(self) -> bool:
        return bool(self.cells)

    def road_m(self, x, z, limit: float = 60.0) -> float | None:
        """0.74.17: metres to the nearest road centre line (None: none within ``limit``, or no road data). Truck
        stops and other prefabs have no centre line, so a truck inside a lot reads far; on a ramp it reads close."""
        if not self.cells or x is None or z is None:
            return None
        cx, cy = int(x // self.cell), int(z // self.cell)
        bd = float(limit)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for x1, y1, x2, y2, *_ in self.cells.get(f"{cx + dx},{cy + dy}", ()):
                    vx, vy = x2 - x1, y2 - y1
                    ll = vx * vx + vy * vy
                    t = 0.0 if ll == 0 else max(0.0, min(1.0, ((x - x1) * vx + (z - y1) * vy) / ll))
                    bd = min(bd, math.hypot(x - (x1 + t * vx), z - (y1 + t * vy)))
        return None if bd >= limit else bd

    def at(self, x, z) -> tuple[str, str] | None:
        """(class, look) under the world position (x, z) - telemetry placement x and z (= map y)."""
        if not self.cells or x is None or z is None:
            return None
        cx, cy = int(x // self.cell), int(z // self.cell)
        best, bd = None, MAX_M
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for seg in self.cells.get(f"{cx + dx},{cy + dy}", ()):
                    x1, y1, x2, y2, right, left = seg
                    vx, vy = x2 - x1, y2 - y1
                    ll = vx * vx + vy * vy
                    t = 0.0 if ll == 0 else max(0.0, min(1.0, ((x - x1) * vx + (z - y1) * vy) / ll))
                    d = math.hypot(x - (x1 + t * vx), z - (y1 + t * vy))
                    if d < bd:
                        side_right = (vx * (z - y1) - vy * (x - x1)) > 0      # map y grows south: + = right
                        best, bd = (right if side_right else left), d
        if best is None:
            return None
        look = self.looks[best] if 0 <= best < len(self.looks) else None
        return classify(look), look or "?"
