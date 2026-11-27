"""0.49: heavy loads - the US weight limits (bridge formula), the shipper's paperwork lottery, scales and bonuses.

Real life (FHWA "Bridge Formula Weights"; the user's notes from drivers, 2026-10-12):
* 80,000 lb gross on the Interstates, and for any group of axles W = 500 * (L*N/(N-1) + 12*N + 36), rounded to the
  nearest 500 lb (L = feet between the outer axles of the group, N = axles). The app checks the whole combination.
* The bill of lading is not always the truth: product weight without pallets, glass and cases. The driver gets the
  ticket, never the shipper.
* Weighing on a truck-stop scale by choice is how a driver finds out - it costs a few dollars and never a ticket.
  A ticket comes from a scale the state sends you into (the game's weigh check) when you are actually heavy.
* An openly heavy load: the receiver pays the driver a bonus at delivery (the user's design: standard pay from the
  shipper in the game, plus the consignee's bonus from the app, as a CREDIT to the bank).

The truck and trailer weigh nothing in the telemetry, so their empty weight is estimated by trailer body type.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass

LB_PER_KG = 2.20462
FT_PER_M = 3.28084
GROSS_LIMIT = 80000
TRACTOR_LB = 19000
TRAILER_LB = {"dryvan": 15000, "refrigerated": 16500, "insulated": 16000, "curtainside": 14500, "flatbed": 10500,
              "dropdeck": 12000, "lowboy": 18000, "container": 7000, "fueltank": 13000, "chemtank": 13500,
              "gastank": 15000, "foodtank": 13000, "livestock": 15000, "log": 9000, "hopper": 10000, "silo": 11000,
              "bulkfeed": 12000, "dumper": 14000, "chipvan": 14000}
TRAILER_DEFAULT_LB = 14000
EXTRA_TRAILER_LB = 11000           # each trailer after the first (doubles / triples): an estimate
TOLERANCE_LB = 500                 # scales and officers allow a little


@dataclass
class OverweightConfig:
    enabled: bool = True
    misweigh: bool = True           # the shipper's paperwork lottery
    misweigh_chance: int = 20       # % of loads where the papers are light
    misweigh_min: int = 4           # % the real weight is above the papers
    misweigh_max: int = 12
    ticket_chance: int = 85         # % chance of a ticket at a state scale when really heavy
    scale_fee_cents: int = 1350     # a truck-stop scale weigh (by choice)
    bonus_min: int = 8              # consignee bonus, % of the job income, for an openly heavy load ...
    bonus_max: int = 30             # ... growing with how heavy it is
    # 0.56: the = key weighs within this distance of a truck stop's station point. A long / heavy combination parks
    # far out in a big lot; 300 m (the shop radius) said "No scale here" on heavy loads (playtest)
    scale_radius_m: int = 450

    @classmethod
    def from_dict(cls, d: dict | None) -> "OverweightConfig":
        c = cls()
        for k, v in (d or {}).items():
            if hasattr(c, k):
                setattr(c, k, type(getattr(c, k))(v))
        return c


def bridge_limit(axle_positions_m: list[float]) -> int | None:
    """Max gross for the whole combination by the bridge formula (lb), None when it cannot be told."""
    if not axle_positions_m or len(axle_positions_m) < 2:
        return None
    n = len(axle_positions_m)
    length_ft = (max(axle_positions_m) - min(axle_positions_m)) * FT_PER_M
    w = 500 * (length_ft * n / (n - 1) + 12 * n + 36)
    return int(round(w / 500) * 500)


def combination_axles(truck: list[float] | None, trailer: list[float] | None, truck_hook, trailer_hook) -> list[float]:
    """Truck axles plus the first trailer's axles in the truck's frame (the trailer hook sits on the truck hook)."""
    out = sorted(truck or [])
    if trailer and isinstance(truck_hook, (int, float)) and isinstance(trailer_hook, (int, float)):
        out += sorted(truck_hook + (z - trailer_hook) for z in trailer)
    return out


def ticket_cents(over_lb: float) -> int:
    """A typical overweight ticket: a base plus a rate per pound over that grows with the excess (estimate)."""
    if over_lb <= TOLERANCE_LB:
        return 0
    first = min(over_lb, 5000) * 8          # 8 cents a pound for the first 5,000 lb
    rest = max(0.0, over_lb - 5000) * 15    # 15 cents a pound after that
    return int(15000 + first + rest)


@dataclass
class Load:
    key: str
    paper_lb: int                   # what the papers say (the game's cargo mass + estimated truck and trailer)
    real_lb: int                    # what the scale would say
    limit_lb: int                   # 80,000 or less by the bridge formula
    axles: int
    misweighed: bool
    weighed: bool = False           # the driver weighed it by choice (knows the real weight)
    ticketed: bool = False

    @property
    def openly_heavy(self) -> bool:
        return self.paper_lb > self.limit_lb + TOLERANCE_LB

    @property
    def really_heavy(self) -> bool:
        return self.real_lb > self.limit_lb + TOLERANCE_LB

    @property
    def over_lb(self) -> int:
        return max(0, self.real_lb - self.limit_lb)


def _roll(key: str, salt: str) -> float:
    """0..1, the same for the same job (a reload does not reroll the shipper's honesty)."""
    return int(hashlib.md5(f"{key}:{salt}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


def assess(key: str, cargo_kg: float, body_type: str | None, axle_positions: list[float], trailers: int,
           cfg: OverweightConfig) -> Load:
    tare = TRACTOR_LB + TRAILER_LB.get((body_type or "").lower(), TRAILER_DEFAULT_LB) \
        + EXTRA_TRAILER_LB * max(0, int(trailers or 1) - 1)
    paper = int(round(cargo_kg * LB_PER_KG + tare))
    bridge = bridge_limit(axle_positions) if (trailers or 1) <= 1 else None   # doubles: only the 80,000 cap
    limit = min(GROSS_LIMIT, bridge) if bridge else GROSS_LIMIT
    misweighed = cfg.misweigh and _roll(key, "honest") * 100 < cfg.misweigh_chance
    extra = cfg.misweigh_min + (cfg.misweigh_max - cfg.misweigh_min) * _roll(key, "how much")
    real = int(round(tare + cargo_kg * LB_PER_KG * (1 + extra / 100))) if misweighed else paper
    return Load(key, paper, real, limit, len(axle_positions), misweighed)


def scale_check(speed_ms, pos, nearest, radius_m: float) -> tuple[str, float | None]:
    """The = key: ("ok" | "moving" | "no_position" | "too_far", distance to the nearest truck stop or None).
    ``nearest(x, z)`` returns (station, distance_m) or None. Stopped = under 1 m/s, like before."""
    if isinstance(speed_ms, (int, float)) and abs(speed_ms) > 1:
        return "moving", None
    if not pos or pos[0] is None or pos[2] is None:
        return "no_position", None
    hit = nearest(pos[0], pos[2])
    if hit is None:
        return "too_far", None
    dist = hit[1]
    return ("ok" if dist <= radius_m else "too_far"), dist


def ticket_at_state_scale(load: Load, cfg: OverweightConfig, roll: float) -> int:
    """Cents of the ticket when the game sends you over a scale (0 = no ticket). roll is 0..1."""
    if load.ticketed or not load.really_heavy or roll * 100 >= cfg.ticket_chance:
        return 0
    load.ticketed = True
    return ticket_cents(load.over_lb)


def bonus_cents(load: Load, income_dollars: float, cfg: OverweightConfig) -> int:
    """The receiver's bonus at delivery for an openly heavy load (not for a load the shipper made heavy)."""
    if not load.openly_heavy or not income_dollars or income_dollars <= 0:
        return 0
    over_share = (load.paper_lb - load.limit_lb) / load.limit_lb          # 0.1 = 10 % over
    pct = min(cfg.bonus_max, max(cfg.bonus_min, cfg.bonus_min + over_share * 100 * 1.5))
    return int(income_dollars * pct)                                       # dollars * % = cents
