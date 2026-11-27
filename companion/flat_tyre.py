"""0.74.25.22: flat tyres on the road (the maintainer 2026-10-31: "random, with a configurable chance; the driver repairs it -
changes the wheel - with a fade and a time skip; it should resist while you drive on it; the blowout and flat-rolling
sounds").
0.74.25.23 (the maintainer: "can we tell the wheel took a hard hit? then a flat - on the harder hits a pop, but not every
time"): impact - the hit's strength from the game's own wheel damage (its wear jumps on a collision) and from the
core's jolt detector (the vertical acceleration with the wheels' suspension), times the speed.

The model only: when a flat happens (by the distance driven), which unit, blowout or slow leak, and how flat the tyre
is at a given game minute. The app (flat_ui.py) does the rest through Trucker Life Core: the simulation's own wheel
radius (TYRE randflat / simflat - the corner really sinks and pulls), the pop and the rolling thump at that wheel
(SND playw / tyreloopw), a steady pull of the steering (FX bias), and the spare at that wheel (spare_tire.py).
"""
from __future__ import annotations

import math
import random
from dataclasses import asdict, dataclass


@dataclass
class FlatConfig:
    enabled: bool = False
    per_1000km: float = 1.5         # flats per 1000 km driven (game distance) - for gameplay, not real-life rare
    blowout_pct: int = 35           # the rest are slow leaks
    trailer_pct: int = 55           # with a trailer on: how many of the flats are the trailer's
    leak_min: int = 4               # game minutes from the first air loss to flat
    leak_max: int = 15
    flat_factor: float = 0.78       # the radius when flat, x the tyre's own
    pull_pct: int = 100             # the steering pull, % of the default
    sound: bool = True
    impact_on: bool = True          # 0.74.25.23: a hard hit can give a flat too (curbs, potholes, crashes)
    impact_pct: int = 35            # the chance of a flat at the strongest hit, %
    impact_blow_pct: int = 60       # of those, how many pop at once at the strongest hit, % (never all: max 90)
    drag_pct: int = 100             # 0.74.25.37: how hard a flat drags the truck (a light service brake), % of default
    blowout_mph: int = 45           # above this a blowout brakes harder (nobody drives a blowout at highway speed); 0 off

    def clean(self) -> "FlatConfig":
        lo, hi = sorted((max(1, int(self.leak_min)), max(1, int(self.leak_max))))
        return FlatConfig(bool(self.enabled), max(0.0, min(50.0, float(self.per_1000km))),
                          max(0, min(100, int(self.blowout_pct))), max(0, min(100, int(self.trailer_pct))),
                          min(lo, 120), min(hi, 120), max(0.6, min(0.95, float(self.flat_factor))),
                          max(0, min(300, int(self.pull_pct))), bool(self.sound), bool(self.impact_on),
                          max(0, min(100, int(self.impact_pct))), max(0, min(100, int(self.impact_blow_pct))),
                          max(0, min(300, int(self.drag_pct))), max(0, min(80, int(self.blowout_mph))))


@dataclass
class Flat:
    unit: str                       # "truck" / "trailer"
    kind: str = "leak"              # "leak" / "blowout"
    wheel: int = -1                 # the core picks it (randflat) and says which
    side: str = "?"                 # "l" / "r", from the wheel's place
    t0: float = 0.0                 # game minute it started
    leak_min: int = 10
    zone: str = ""                  # the pre-trip's point of that wheel, once a walk-around maps it
    noticed: bool = False

    def factor(self, cfg: FlatConfig, game_t) -> float:
        """The radius now, x the tyre's own: a blowout at once, a leak going down over its minutes."""
        if self.kind == "blowout":
            return cfg.flat_factor
        if not isinstance(game_t, (int, float)):
            return 1.0
        k = max(0.0, min(1.0, (game_t - self.t0) / max(1, self.leak_min)))
        return round(1.0 - (1.0 - cfg.flat_factor) * k, 3)

    def pull(self, cfg: FlatConfig) -> float:
        """The steady steering pull toward the flat side: a steer tyre most, a drive / trailer tyre less."""
        if self.side not in ("l", "r"):
            return 0.0
        base = 0.07 if (self.unit == "truck" and 0 <= self.wheel < 2) else 0.03
        return round((-1 if self.side == "l" else 1) * base * cfg.pull_pct / 100, 4)

    def drag(self, cfg: FlatConfig, fac: float) -> tuple[float, float]:
        """0.74.25.37: (service brake 0..0.3, speed cap m/s or 0) - the game's brakes work per axle group, never one
        wheel, so the drag is a light brake on the whole truck: a leak grows with the lost air, a blowout drags at once
        and brakes harder above blowout_mph; a trailer's flat drags a little less (the truck pulls it)."""
        k = max(0.0, min(1.0, (1.0 - fac) / max(0.01, 1.0 - cfg.flat_factor)))
        # 0.74.25.46 (the maintainer, the first time it reached the game: "it almost stops you - 50-60 mph to 30 very fast"):
        # a third of what it was
        brake = (0.03 if self.kind == "blowout" else 0.015) * k
        if self.unit == "trailer":
            brake *= 0.8
        cap = cfg.blowout_mph * 0.44704 if self.kind == "blowout" and cfg.blowout_mph > 0 else 0.0
        return round(min(0.3, brake * cfg.drag_pct / 100), 4), round(cap, 2)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Flat | None":
        try:
            return cls(**{k: d[k] for k in cls.__dataclass_fields__ if k in d})
        except (TypeError, KeyError):
            return None


def roll(rng: random.Random, cfg: FlatConfig, km: float, game_t, has_trailer: bool) -> Flat | None:
    """km driven since the last roll -> a flat or not (a Poisson chance by distance)."""
    if not cfg.enabled or km <= 0 or cfg.per_1000km <= 0:
        return None
    if rng.random() >= 1.0 - math.exp(-km * cfg.per_1000km / 1000.0):
        return None
    unit = "trailer" if has_trailer and rng.random() * 100 < cfg.trailer_pct else "truck"
    kind = "blowout" if rng.random() * 100 < cfg.blowout_pct else "leak"
    return Flat(unit, kind, t0=float(game_t) if isinstance(game_t, (int, float)) else 0.0,
                leak_min=rng.randint(cfg.leak_min, cfg.leak_max))


IMPACT_GAP_S = 3.0                  # one roll per hit (the wear and the jolt of one hit arrive a moment apart)
BLOW_CAP = 0.90                     # a hit never pops every time


def severity(wear_jump: float = 0.0, jolt: float = 0.0, speed_ms: float = 0.0) -> float:
    """0..1: how hard the wheel was hit. wear_jump: the game's wheel damage added (0..1; 1 % = a scrape, 10 % = a
    crash); jolt: the core's hard jolt in m/s2 (6 = its "hard" line, 18 and up = a curb at speed); the speed scales it."""
    sw = max(0.0, min(1.0, (float(wear_jump or 0) - 0.01) / 0.09))
    sj = max(0.0, min(1.0, (float(jolt or 0) - 6.0) / 12.0)) * 0.6       # a jolt alone is not proof of a tyre hit
    sv = max(0.0, min(1.0, abs(float(speed_ms or 0)) / 22.0))             # 80 km/h and up: full
    return round(max(sw, sj) * (0.5 + 0.5 * sv), 3)


def impact(rng: random.Random, cfg: FlatConfig, unit: str, sev: float, game_t) -> Flat | None:
    """A hard hit -> a flat or not; the harder, the likelier, and the likelier it pops at once (never always)."""
    if not cfg.enabled or not cfg.impact_on or sev <= 0 or cfg.impact_pct <= 0:
        return None
    if rng.random() >= cfg.impact_pct / 100.0 * sev:
        return None
    blow = min(BLOW_CAP, cfg.impact_blow_pct / 100.0 * (0.3 + 0.7 * sev))
    kind = "blowout" if rng.random() < blow else "leak"
    lo = max(1, cfg.leak_min // 2)                                        # a hit leaks faster than a nail
    return Flat(unit, kind, t0=float(game_t) if isinstance(game_t, (int, float)) else 0.0,
                leak_min=rng.randint(lo, max(lo, cfg.leak_max // 2)))
