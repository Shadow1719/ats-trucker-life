"""Our truck washes (the model; wash_ui.py does the rest). The clean itself is done by our fork of Truck dirt (Rhaiderr, MIT;
C:/ade/forks/truck-dirt, branch trucker-life): the app writes Documents\\<game>\\TruckDirt\\tl_wash_request.txt, the plugin
cleans and saves exactly as its own wash, and writes tl_wash_done.txt. Its own F8 wash and Ctrl+F8 menu are off in our build.

2026-11-10 (the maintainer: "scoate tastele lui, folosim promptul nostru de wash (dar vreau 2 tipuri de spalat) 1. la spalatorie
spala pana la 0 murdarie dar costa bani ... 2. on foot (free dar dureaza si nici nu speli la fel de bine 15-20%) cu pressure
washer"):
  1. the WASH BAY - the game's own truck washes (prefab/truck_wash, "Chrome Spa"): in the cab, stopped with the parking brake
     inside a hall -> paid, the waiting screen, the clock moves, clean to 0;
  2. the PRESSURE WASHER - on foot, free, slow: hold F looking at the truck or the trailer; it gets cleaner every second until
     15-20 % of its dirt is left (a pressure washer never gets it all).
(Before, 2026-11-07: a paid wash on foot at a fuel station - replaced by these two.)

Bay prices / times proposed, NOT confirmed by the maintainer (editable in the card): truck $45-65 / 20 min, truck + trailer
$90-140 / 35 min, a fixed price per wash place."""
from __future__ import annotations

import json
import math
import random
import zlib
from dataclasses import dataclass
from pathlib import Path

DIRT_INI = "ets2_truck_dirt.ini"
OUR_WASH = {("wash", "enabled"): "0"}           # its own F8 wash off (our build ignores it anyway)
THEIR_WASH = {("wash", "enabled"): "1"}
UNITS = {1: "truck", 2: "trailer"}               # the core's wash_aim units -> the fork's request words


@dataclass
class WashConfig:
    enabled: bool = False
    truck_min: int = 45
    truck_max: int = 65
    rig_min: int = 90
    rig_max: int = 140
    truck_minutes: int = 20
    rig_minutes: int = 35
    pw_on: bool = True              # the pressure washer on foot
    pw_secs: int = 120              # seconds of spraying one unit to get it as clean as it gets
    pw_floor_min: int = 15          # % of the dirt a pressure washer leaves (a new figure each wash, in this range)
    pw_floor_max: int = 20

    def clean(self) -> "WashConfig":
        def pair(a, b, lo, hi):
            a, b = sorted((max(lo, min(hi, int(a))), max(lo, min(hi, int(b)))))
            return a, b
        self.truck_min, self.truck_max = pair(self.truck_min, self.truck_max, 0, 1000)
        self.rig_min, self.rig_max = pair(self.rig_min, self.rig_max, 0, 2000)
        self.truck_minutes = max(5, min(120, int(self.truck_minutes)))
        self.rig_minutes = max(5, min(180, int(self.rig_minutes)))
        self.pw_secs = max(20, min(900, int(self.pw_secs)))
        self.pw_floor_min, self.pw_floor_max = pair(self.pw_floor_min, self.pw_floor_max, 0, 90)
        self.enabled = bool(self.enabled)
        self.pw_on = bool(self.pw_on)
        return self


# -- 1. the wash bay ---------------------------------------------------------------------------------------------------
def load_bays(path: Path | None) -> list[dict]:
    """companion/data/truck_washes.json: {"bays": [{"x", "z", "heading", "len", "w", ...}]} - world x / z, the hall's
    centre; heading = the direction of travel through it, radians, the vector (cos h, sin h) in (x, z)."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8")) if path else {}
    except (OSError, ValueError):
        return []
    bays = data.get("bays") if isinstance(data, dict) else None
    return [b for b in bays or [] if isinstance(b, dict) and all(isinstance(b.get(k), (int, float)) for k in ("x", "z", "heading", "len", "w"))]


def bay_at(bays: list[dict], x, z, margin: float = 0.5) -> dict | None:
    """The hall the point (the truck's position) stands in, or None."""
    if not isinstance(x, (int, float)) or not isinstance(z, (int, float)):
        return None
    for b in bays:
        dx, dz = x - b["x"], z - b["z"]
        c, s = math.cos(b["heading"]), math.sin(b["heading"])
        along, across = dx * c + dz * s, -dx * s + dz * c
        if abs(along) <= b["len"] / 2 + margin and abs(across) <= b["w"] / 2 + margin:
            return b
    return None


def bay_id(b: dict) -> str:
    return str(b.get("id") or f"bay@{round(float(b['x']))},{round(float(b['z']))}")


def price(cfg: WashConfig, place: str, rig: bool) -> int:
    """Dollars: a fixed price per wash place within the card's range (the same place always asks the same)."""
    lo, hi = (cfg.rig_min, cfg.rig_max) if rig else (cfg.truck_min, cfg.truck_max)
    if hi <= lo:
        return lo
    return lo + zlib.crc32(place.encode("utf-8")) % (hi - lo + 1)


def bay_offer(cfg: WashConfig, in_cab: bool, parked: bool, bay: dict | None, rig: bool) -> dict | None:
    """What the wash bay offers now, or None: in the cab, stopped with the parking brake, inside a hall."""
    if not cfg.enabled or not in_cab or not parked or not bay:
        return None
    pid = bay_id(bay)
    return {"station": pid, "rig": bool(rig), "price": price(cfg, pid, rig),
            "minutes": cfg.rig_minutes if rig else cfg.truck_minutes}


# -- 2. the pressure washer ------------------------------------------------------------------------------------------
class PressureWash:
    """How much of one unit's dirt is left while it is sprayed (1 = as it was when this wash began). Each second of
    spraying takes the same share off, so the whole unit takes cfg.pw_secs to reach its floor; the floor is a new figure
    in the card's range each wash (a person with a lance never gets the same result twice)."""

    def __init__(self, cfg: WashConfig, rng: random.Random | None = None):
        self.cfg = cfg
        self.rng = rng or random.Random()
        self.left: dict[int, float] = {}
        self.floor: dict[int, float] = {}

    def step(self, unit: int, secs: float) -> float | None:
        """Spray `unit` for `secs`: the keep factor to send now (the share of its CURRENT dirt to leave), or None when
        it is already as clean as it gets."""
        if unit not in UNITS or secs <= 0:
            return None
        if unit not in self.floor:
            self.floor[unit] = self.rng.uniform(self.cfg.pw_floor_min, self.cfg.pw_floor_max) / 100.0
            self.left[unit] = 1.0
        left, floor = self.left[unit], self.floor[unit]
        if left <= floor + 1e-6:
            return None
        rate = math.log(max(floor, 1e-3)) / self.cfg.pw_secs          # per second, < 0
        target = max(floor, left * math.exp(rate * secs))
        self.left[unit] = target
        return target / left

    def done(self, unit: int) -> bool:
        return unit in self.floor and self.left.get(unit, 1.0) <= self.floor[unit] + 1e-6

    def percent_clean(self, unit: int) -> int:
        """How far this wash got: 0 at the start, 100 at the floor (shown on the prompt)."""
        if unit not in self.floor:
            return 0
        left, floor = self.left[unit], self.floor[unit]
        return int(round(100 * (1 - left) / max(1e-6, 1 - floor)))


def request(folder: Path, what: str | bool, keep: float | None = None) -> bool:
    """Ask the Truck dirt fork for a clean: what = "rig" / "truck" / "trailer" (True / False = rig / truck, the older
    form); keep = the share of the current dirt to leave (None = clean to 0)."""
    word = ("rig" if what else "truck") if isinstance(what, bool) else str(what)
    line = word + (f" {max(0.0, min(1.0, float(keep))):.4f}" if keep is not None else "")
    try:
        Path(folder).mkdir(parents=True, exist_ok=True)
        (Path(folder) / "tl_wash_request.txt").write_text(line + "\n", encoding="utf-8")
        return True
    except OSError:
        return False
