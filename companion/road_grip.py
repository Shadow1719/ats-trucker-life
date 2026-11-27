"""0.74.0: grip on cold days and the crosswind (the maintainer: "how are we with grip below zero? rain/snow mix up north" - then:
"build the warning and the ice, add the crosswind too, and the driver reacting - 'whoa, slippery road' - because you
do not always understand what just happened; an audio cue makes it immersive").

The game cannot be told that a road is icy (the SDK has no surface grip, physics.sii is global and read at start), so:
* WET ROADS: below ~2 C with precipitation the game simply gets its own rain (the live / model weather already does) -
  the game's wet-road grip.
* THE WARNING: the road state from the game's temperature and its rain (and how long ago it rained): "frost" (<= 2 C
  and wet: patchy black ice possible) and "ice" (<= 0 C and wet). Going up a level -> a phone note + the driver says it.
* THE FEEL: through the probe's virtual steering axis (FX steer): on ice / frost a slide now and then - always on hard
  braking at speed, rarely by itself - and gusts of a crosswind (the live wind's gusts across the truck's heading).
  Short pulses only (never a held pull: how the game mixes our axis with the player's keys is the first thing the
  test shows). The driver reacts (react_slip / react_wind), so you know what happened.
Everything is switchable and scaled; never in multiplayer (the probe refuses there).
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass


@dataclass
class GripConfig:
    enabled: bool = True
    warn: bool = True               # phone note when the road gets colder / icier
    voice: bool = True              # the driver says it (ice warning, a slide, a gust)
    effects: bool = True            # the steering pulses (ice slides, gusts)
    strength: int = 60              # % of the pulses' size
    wind: bool = True
    wind_min: int = 35              # km/h of gust ACROSS the truck before it pushes
    invert: bool = False            # the steering axis the other way round (if the first test shows it backwards)
    wear: bool = False              # 2026-11-07 (LAB): worn tyres slide on a wet road (hard braking, a quick turn)

    def clean(self) -> "GripConfig":
        self.strength = max(0, min(200, int(self.strength)))
        self.wind_min = max(10, min(120, int(self.wind_min)))
        return self


def lean(wind_kmh, gust_kmh, wind_from_deg, heading, max_pct: float, gusting: bool = False) -> dict | None:
    """0.74.25.27 (the maintainer: "the wheels on the wind's side a little bigger, the other side smaller - the truck leans; at
    a gust even more"): {"truck": (left, right), "trailer": (left, right)} radius factors, or None (no wind known).
    The mean wind across the truck leans it steadily, a gust (when the grip fired one) for its moment; the trailer's
    box catches more (x1.6). 60 km/h across = max_pct / 2 on the truck; capped at max_pct (the trailer at x1.5 of it).
    + across = from the right: the right side rises (bigger), the left sinks - the truck leans away from the wind."""
    mean = crosswind(wind_kmh, wind_from_deg, heading)
    if not isinstance(wind_kmh, (int, float)) or not isinstance(wind_from_deg, (int, float)) or \
            not isinstance(heading, (int, float)):
        return None
    lat = crosswind(gust_kmh, wind_from_deg, heading) if gusting and isinstance(gust_kmh, (int, float)) else mean
    cap = max(0.0, min(15.0, float(max_pct))) / 100.0
    a = min(cap, abs(lat) / 60.0 * cap / 2)
    t = min(cap * 1.5, a * 1.6)
    if abs(lat) < 10 or a < 0.002:                       # a breeze leans no truck
        return {"truck": (1.0, 1.0), "trailer": (1.0, 1.0)}
    up = 1.0 if lat > 0 else -1.0                       # from the right: the right side up
    return {"truck": (round(1 - up * a, 4), round(1 + up * a, 4)), "trailer": (round(1 - up * t, 4), round(1 + up * t, 4))}


def crosswind(gust_kmh, wind_from_deg, heading) -> float:
    """The gust's part across the truck, km/h: + = from the right (pushes the truck left). heading: the game's 0..1,
    counter-clockwise from north; the wind direction: meteorological, degrees clockwise FROM which it blows."""
    if not all(isinstance(v, (int, float)) for v in (gust_kmh, wind_from_deg, heading)):
        return 0.0
    compass = (360.0 - heading * 360.0) % 360.0
    rel = math.radians((wind_from_deg - compass) % 360.0)
    return float(gust_kmh) * math.sin(rel)


WEAR_SLIDE = 0.50                   # 2026-11-07 (LAB): from this tyre wear a wet road can make the truck slide


class RoadGrip:
    WET_MIN = 240                   # game minutes a road stays wet after the rain stops

    def __init__(self, rng=None):
        self.rng = rng or random.Random()
        self.wet_until = -1e9
        self.level: str | None = None
        self.warned: dict = {}      # level -> game time of its last warning
        self.last_speed: float | None = None
        self.last_t: float | None = None
        self.next_fx = 0.0          # real time: no new pulse before this
        self.slides = 0
        self.said_wind = -1e9
        self.last_heading: float | None = None

    def road(self, gt: float, temp, rain) -> str | None:
        """None / 'frost' / 'ice' for now."""
        wet_now = isinstance(rain, (int, float)) and rain > 0.05
        if wet_now:
            self.wet_until = gt + self.WET_MIN
        wet = wet_now or gt < self.wet_until
        if not isinstance(temp, (int, float)) or not wet:
            return None
        if temp <= 0:
            return "ice"
        if temp <= 2:
            return "frost"
        return None

    def wet(self, gt) -> bool:
        """The road is still wet (it rained less than WET_MIN game minutes ago) - after road() saw the rain."""
        return isinstance(gt, (int, float)) and gt < self.wet_until

    def tick(self, now: float, gt, temp, rain, speed, cfg: GripConfig, wind=None, heading=None,
             tyre_wear=None) -> list:
        """One second of driving -> actions: ("warn", level) / ("fx", peak, secs) / ("say", line key)."""
        out = []
        if not cfg.enabled or not isinstance(gt, (int, float)):
            return out
        lvl = self.road(gt, temp, rain)
        rank = {None: 0, "frost": 1, "ice": 2}
        if rank[lvl] > rank[self.level] and gt - self.warned.get(lvl, -1e9) > 180:
            self.warned[lvl] = gt
            if cfg.warn:
                out.append(("warn", lvl))
            if cfg.voice:
                out.append(("say", "react_ice" if lvl == "ice" else "react_frost"))
        self.level = lvl
        v = abs(speed) if isinstance(speed, (int, float)) else 0.0
        decel = 0.0
        if self.last_speed is not None and self.last_t is not None and 0 < now - self.last_t <= 3.0:   # a gap = no read
            decel = (self.last_speed - v) / (now - self.last_t)
        turn = 0.0                                                  # degrees per second (heading 0..1 = one turn)
        if isinstance(heading, (int, float)) and self.last_heading is not None and self.last_t is not None \
                and 0 < now - self.last_t <= 3.0:
            dh = (heading - self.last_heading + 0.5) % 1.0 - 0.5
            turn = abs(dh) * 360.0 / (now - self.last_t)
        self.last_heading = heading if isinstance(heading, (int, float)) else None
        self.last_speed, self.last_t = v, now
        if not cfg.effects or now < self.next_fx or v < 3:
            return out
        k = cfg.strength / 100.0
        sign = -1.0 if cfg.invert else 1.0
        # a slide: hard braking at speed on a cold wet road, or now and then by itself (a patch)
        if lvl and v > 8:
            hard = decel > 2.0
            per_s = (1 / 240 if lvl == "ice" else 1 / 720) * min(1.0, v / 25)
            if hard or self.rng.random() < per_s:
                peak = self.rng.uniform(0.05, 0.14) * k * min(1.0, v / 25) * (1.4 if hard else 1.0)
                out.append(("fx", self.rng.choice((-1, 1)) * peak * sign, self.rng.uniform(0.35, 0.8)))
                self.next_fx = now + 25
                self.slides += 1
                if cfg.voice and (self.slides == 1 or self.rng.random() < 0.6):
                    out.append(("say", "react_slip"))
                return out
        # 2026-11-07 (LAB): worn tyres on a wet road - a slide on hard braking or a quick turn at speed
        if cfg.wear and isinstance(tyre_wear, (int, float)) and tyre_wear >= WEAR_SLIDE and v > 10 and self.wet(gt):
            w = min(1.0, (tyre_wear - WEAR_SLIDE) / (1.0 - WEAR_SLIDE))
            hard, quick = decel > 2.5, turn > 6.0 and v > 15
            if (hard or quick) and self.rng.random() < 0.15 + 0.6 * w:
                peak = self.rng.uniform(0.04, 0.10) * k * (0.5 + w) * min(1.0, v / 25)
                out.append(("fx", self.rng.choice((-1, 1)) * peak * sign, self.rng.uniform(0.3, 0.7)))
                self.next_fx = now + 20
                self.slides += 1
                if cfg.voice and (self.slides == 1 or self.rng.random() < 0.6):
                    out.append(("say", "react_slip"))
                return out
        # a gust from the side
        if cfg.wind and wind and v > 12:
            lat = crosswind(wind.get("gust"), wind.get("dir"), heading)
            over = abs(lat) - cfg.wind_min
            if over > 0 and self.rng.random() < min(0.25, over / 200):
                peak = min(0.12, 0.03 + over / 400) * k
                out.append(("fx", (-1.0 if lat > 0 else 1.0) * peak * sign, self.rng.uniform(0.6, 1.4)))
                self.next_fx = now + 6
                if cfg.voice and gt - self.said_wind > 30 and self.rng.random() < 0.5:
                    self.said_wind = gt
                    out.append(("say", "react_wind"))
        return out
