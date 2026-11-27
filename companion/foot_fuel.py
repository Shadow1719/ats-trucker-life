"""2026-11-09: refuel on foot, what does not need the game: where the pumps are, where each truck's filler is, which nozzle a station has, what it costs.
pumps.json (tools/map/pumps.py), truck_fillers.json (tools/map/truck_fillers.py). The core (foot_fuel.hpp) does the walking part; foot_fuel_ui.py joins them."""
from __future__ import annotations

import json
import math
import zlib
from pathlib import Path

from . import res

PUMP_RADIUS_M = 150.0      # sent when the truck stands within this of a pump
MAX_SENT = 48
GALLON_L = 3.785411784
DEFAULT_ZONE_M = 1.6

# "le putem folosi la diferite benzinarii? mana arata la fel, doar pistolul e diferit": one picture + one rubber colour per chain, always the same; no logos
CHAIN_NOZZLE = {"Hearts": ("c", (190, 62, 56)), "Gallon Oil": ("b", (70, 112, 190)), "Chemron": ("a", (112, 190, 128)), "GP": ("c", (112, 190, 128)),
                "Vortex": ("b", (222, 128, 54)), "Green Petrol": ("a", (96, 176, 90)), "WP": ("b", (205, 190, 90)), "Aron": ("c", (222, 128, 54)),
                "Fusion": ("a", (160, 90, 170)), "Buc-ee's": ("b", (205, 190, 90)), "NAF": ("a", (190, 62, 56))}
INDEPENDENT = (("a", (112, 190, 128)), ("b", (60, 62, 66)), ("c", (70, 112, 190)), ("a", (60, 62, 66)), ("c", (112, 190, 128)), ("b", (190, 62, 56)))


def nozzle_for(chain: str | None, x: float, z: float) -> tuple:
    """(variant, rgb). A chain always the same; an independent station by its place, so one station never changes."""
    if chain in CHAIN_NOZZLE:
        return CHAIN_NOZZLE[chain]
    return INDEPENDENT[zlib.crc32(f"{round(x / 40)}:{round(z / 40)}".encode()) % len(INDEPENDENT)]


def cost_cents(litres: float, price_per_litre: float) -> int:
    return int(round(max(0.0, litres) * max(0.0, price_per_litre) * 100))


class Pumps:
    def __init__(self, path: Path | None = None):
        try:
            p = path or res.find("data", "pumps.json")
            self.rows = [tuple(float(v) for v in r[:3]) for r in json.loads(Path(p).read_text(encoding="utf-8"))["pumps"]]
        except (OSError, ValueError, KeyError, TypeError):
            self.rows = []
        self.cell = 400.0
        self.grid: dict = {}
        for r in self.rows:
            self.grid.setdefault((int(r[0] // self.cell), int(r[2] // self.cell)), []).append(r)

    def near(self, x, z, radius: float = PUMP_RADIUS_M, limit: int = MAX_SENT) -> list:
        if not self.rows or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in (x, z)):
            return []
        cx, cz, k = int(x // self.cell), int(z // self.cell), int(radius // self.cell) + 1
        out = []
        for i in range(cx - k, cx + k + 1):
            for j in range(cz - k, cz + k + 1):
                for r in self.grid.get((i, j), ()):
                    d = math.hypot(r[0] - x, r[2] - z)
                    if d <= radius:
                        out.append((d, r))
        out.sort()
        return [r for _d, r in out[:limit]]


class Fillers:
    def __init__(self, path: Path | None = None):
        try:
            p = path or res.find("data", "truck_fillers.json")
            self.trucks = json.loads(Path(p).read_text(encoding="utf-8"))["trucks"]
        except (OSError, ValueError, KeyError, TypeError):
            self.trucks = {}

    def filler(self, truck_id: str | None, accessories=None) -> tuple | None:
        """(x, y, z, zone metres) in the truck's space. The accessory's own place when the save says which is mounted (a tank before a sideskirt), else the truck's.
        None = not known here (a mod truck, a DLC not scanned): the core takes the zone between the wheels."""
        t = self.trucks.get(str(truck_id or "").replace("vehicle.", "", 1))
        if not t:
            return None
        acc = t.get("acc") or {}
        names = list(accessories or [])
        for group in ("tank/", "sideskirt/"):
            for n in names:
                if n.startswith(group) and n in acc:
                    a = acc[n]
                    return a[0], a[1], a[2], DEFAULT_ZONE_M
        if not t.get("d"):
            return None
        d = t["d"]
        return d[0], d[1], d[2], float(t.get("r") or DEFAULT_ZONE_M)


def pumps_command(rows: list) -> str:
    return "FOOT pumps " + ";".join(f"{r[0]:.2f},{r[1]:.2f},{r[2]:.2f}" for r in rows)
