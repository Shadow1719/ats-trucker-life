"""0.41: full truck stops (brief section 2 + docs/research  from GPT, FHWA Jason's Law / ATRI).

0.74.17: the game decides, the app watches. Up to 0.55.12 the app rolled "this lot is full" from an occupancy curve -
and could call a lot full that the screen showed empty, so it was paused. Now:
* how full the lots are is the game's own parked trucks (parking_mod.py: the same curve and slider set the game's
  parked-vehicle odds); SPF's vehicle list does not hold them (2026-10-24 log), so the app never claims fullness;
* the app sees what the player DID: he drove into a truck stop / rest area / lot at night (slow, inside it), left
  without setting the parking brake there, and soon stopped on a ramp / shoulder / pull-out (sleep_place.classify)
  -> "lot_full": the driver says the lot was full, the phone names the nearest other legal place; the night on the
  ramp counts as an illegal spot (condition: worse rest; knock.py: the police may come);
* parked on a lot at night -> found_spot (the driver may say he got a spot).
The occupancy curve stays: parking_mod uses it, and the "Parking check" log compares it with the screen.
Map coordinates: x = game x, y = game z (truckermudgeon parser).
"""
from __future__ import annotations

import hashlib
import json
import math
import time
from dataclasses import asdict, dataclass
from pathlib import Path

# occupancy % at 0, 3, 6 ... 21 h (estimates shaped on Jason's Law): private truck stops / rest areas
CURVE = {
    ("truck_stop", False): [92, 96, 83, 48, 42, 60, 82, 94], ("rest_area", False): [88, 91, 77, 42, 35, 52, 69, 85],
    ("truck_stop", True): [86, 89, 75, 43, 40, 55, 75, 87], ("rest_area", True): [82, 84, 70, 38, 34, 47, 63, 78],
}
LOTS = {"truck_stop", "rest_area", "parking"}          # lots that fill up (a motel room is booked, not looked for)
BUSY_REGIONS = {"northeast": 5, "midwest": 3, "texas": 3, "california": 5}   # estimates (I-95, I-80, I-10, I-5 ...)
MI = 1609.344


@dataclass
class ParkingConfig:
    enabled: bool = True
    busy: int = 50                  # slider 0-100: 50 = the research curve, 0 = half of it, 100 = 1.5x
    night_from: int = 18            # game hours when a lot can be full
    night_to: int = 7
    arrive_m: int = 120             # the truck is "at" a spot within this many metres (the Parking check log)
    illegal_quality: int = 60       # rest quality when sleeping on a ramp / shoulder (%)
    ticket_chance: int = 30         # (up to 0.74.16; knock.py writes the tickets now)
    visit_s: int = 20               # 0.74.17: real seconds rolling inside a lot that count as looking for a spot
    after_s: int = 1200             # ... and how long after leaving it a stop off the lot still means "it was full"
    after_m: int = 8000             # ... within this many metres of the lot

    @classmethod
    def from_dict(cls, d: dict | None) -> "ParkingConfig":
        c = cls()
        for k, v in (d or {}).items():
            if hasattr(c, k):
                setattr(c, k, v)
        return c


def curve_value(kind: str, hour: float, weekend: bool) -> float:
    pts = CURVE[("truck_stop" if kind == "truck_stop" else "rest_area", weekend)]
    h = hour % 24
    i = int(h // 3)
    a, b = pts[i], pts[(i + 1) % 8]
    v = a + (b - a) * (h - 3 * i) / 3
    return v - 8 if kind == "parking" else v              # plain lots: a bit less sought after (estimate)


def noise(spot: dict, day: int, salt: str = "") -> float:
    """-1 .. 1, fixed for a spot on a given game day (so one lot is busier than the next one, consistently)."""
    h = hashlib.md5(f"{spot['x']:.0f}:{spot['y']:.0f}:{day}:{salt}".encode()).digest()
    return h[0] / 127.5 - 1


class Parking:
    def __init__(self, spots: list[dict] | None = None, config: ParkingConfig | None = None):
        self.spots = spots or []
        self.config = config or ParkingConfig()
        self.decided: dict[tuple, str] = {}      # (spot x, y, game day) -> "parked": found a spot there tonight
        self.illegal = False                     # parked off the lot after a full one (until the truck moves on)
        self.found_spot = False                  # a free lot tonight, not yet commented
        self.at: dict | None = None
        self.visit: dict | None = None           # 0.74.17: rolling inside a lot now {spot, since, parked}
        self.left: dict | None = None            # ... left one without parking {spot, at, x, z}

    @classmethod
    def load(cls, path: Path, config: ParkingConfig | None = None) -> "Parking":
        try:
            spots = json.loads(Path(path).read_text(encoding="utf-8")).get("spots") or []
        except (OSError, ValueError):
            spots = []
        return cls(spots, config)

    def occupancy(self, spot: dict, game_time: float, region: str | None = None) -> float:
        hour = (game_time % 1440) / 60
        day = int(game_time // 1440)
        weekend = day % 7 >= 5
        base = curve_value(spot["type"], hour, weekend) + BUSY_REGIONS.get(region or "", 0)
        scale = 0.5 + max(0, min(100, int(self.config.busy))) / 100
        return base * scale + 10 * noise(spot, day)

    def nearest(self, x: float, y: float, types=None, exclude: dict | None = None) -> tuple[dict | None, float]:
        best, bd = None, float("inf")
        for s in self.spots:
            if s is exclude or (types and s["type"] not in types):
                continue
            d = math.hypot(s["x"] - x, s["y"] - y)
            if d < bd:
                best, bd = s, d
        return best, bd

    def night(self, game_time: float) -> bool:
        h = int(game_time % 1440 // 60)
        a, b = self.config.night_from, self.config.night_to
        return (h >= a or h < b) if a > b else (a <= h < b)

    def tick(self, game_time, x, z, speed, parking_brake: bool, place: str | None = None,
             now: float | None = None) -> dict | None:
        """0.74.17: ``place`` = sleep_place.classify of where the truck is now (knock_ui.where_parked). Returns
        {"event": "lot_full", "spot", "next", "dist_mi", "place"} when the player left a lot at night without parking
        and stopped off it soon after; otherwise None (found_spot / illegal / visit / left are kept here)."""
        c = self.config
        if not c.enabled or not self.spots or not isinstance(game_time, (int, float)) or x is None or z is None:
            return None
        now = time.monotonic() if now is None else now
        sp = abs(speed or 0)
        spot, d = self.nearest(x, z, LOTS)
        in_lot = spot is not None and place == spot["type"]
        if sp > 0.5:
            self.illegal, self.at = False, None              # moving on: whatever the spot was, we left it
            v = self.visit
            if in_lot and sp < 9:                            # rolling slowly through a lot: looking for a spot
                if v is None or v["spot"] is not spot:
                    self.visit = {"spot": spot, "since": now, "parked": False}
            elif v is not None and not (spot is v["spot"] and in_lot):
                if not v["parked"] and now - v["since"] >= c.visit_s and self.night(game_time):
                    self.left = {"spot": v["spot"], "at": now, "x": x, "z": z}
                self.visit = None
            return None
        if not parking_brake:
            return None
        if in_lot:                                           # got a spot
            if self.visit is not None:
                self.visit["parked"] = True
            self.left = None
            key = (spot["x"], spot["y"], int(game_time // 1440))
            if self.night(game_time) and key not in self.decided:
                self.decided[key] = "parked"
                self.found_spot = True                       # the driver may say so (react_lot_spot_found)
            self.at = spot
            return None
        lf = self.left
        if place not in ("road", "off_road") or lf is None:
            return None
        self.left = None
        if now - lf["at"] > c.after_s or math.hypot(x - lf["spot"]["x"], z - lf["spot"]["y"]) > c.after_m:
            return None
        self.illegal, self.at = True, {"type": place}
        nxt, nd = self.nearest(x, z, {"truck_stop", "rest_area", "motel"}, exclude=lf["spot"])
        return {"event": "lot_full", "spot": lf["spot"], "next": nxt, "dist_mi": round(nd / MI, 1) if nxt else None,
                "place": place}

    def config_dict(self) -> dict:
        return asdict(self.config)
