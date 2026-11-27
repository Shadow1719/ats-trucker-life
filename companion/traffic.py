"""Rush-hour traffic: the AI traffic density follows the game clock (needs core 0.4.8+).

The probe runs the console command ``g_traffic <x>`` for us (only that one). 1.0 is the game's
own density. Weekdays have morning and afternoon rush hours, nights are quiet, weekends have
no rush hour but a busier midday; a small random swing every game hour keeps it from feeling
scripted. ``strength`` scales how far from 1.0 it goes. Note: ATS caps the AI at
max_vehicle_count (50 in def/traffic_data.sii); a traffic mod can raise that cap.
"""
from __future__ import annotations

import random

# by game hour, weekday / weekend (1 = the game's normal density)
WEEKDAY = [0.45, 0.35, 0.3, 0.3, 0.4, 0.7, 1.2, 1.9, 1.8, 1.3, 1.1, 1.1,
           1.2, 1.1, 1.1, 1.3, 1.8, 2.0, 1.7, 1.3, 1.1, 0.9, 0.7, 0.55]
WEEKEND = [0.6, 0.5, 0.4, 0.35, 0.35, 0.45, 0.6, 0.8, 1.0, 1.2, 1.3, 1.4,
           1.4, 1.4, 1.3, 1.3, 1.3, 1.2, 1.1, 1.0, 0.9, 0.8, 0.7, 0.65]
STRENGTH = {"mild": 0.5, "normal": 1.0, "strong": 1.5}


def density(game_minutes: float, strength: str = "normal", swing: float = 1.0) -> float:
    """g_traffic value for this moment. Game day 0 is a Monday (days 5 and 6: the weekend)."""
    day = int(game_minutes // 1440) % 7
    hour = int(game_minutes % 1440 // 60)
    base = (WEEKEND if day >= 5 else WEEKDAY)[hour]
    k = STRENGTH.get(strength, 1.0)
    value = 1.0 + (base * swing - 1.0) * k
    return round(max(0.2, min(4.0, value)), 2)


# 0.64: with the shaped traffic mod the hours are in the mod, per road type; the app keeps only the day of the week
WEEKDAY_FLAT = [1.0, 1.0, 1.0, 1.0, 1.05, 0.85, 0.8]      # Mon..Fri (a busier Friday), Sat, Sun


def weekday_flat(game_minutes: float, swing: float = 1.0) -> float:
    day = int(game_minutes // 1440) % 7
    return round(max(0.2, min(4.0, WEEKDAY_FLAT[day] * swing)), 2)


class TrafficSchedule:
    def __init__(self, rng: random.Random | None = None):
        self.rng = rng or random.Random()
        self.hour_key = None
        self.swing = 1.0
        self.sent: float | None = None

    def due(self, game_minutes, strength: str, flat: bool = False) -> float | None:
        """The value to send now, or None when nothing changed."""
        if not isinstance(game_minutes, (int, float)) or game_minutes <= 0:
            return None
        key = int(game_minutes // 60)
        if key != self.hour_key:
            self.hour_key = key
            self.swing = self.rng.uniform(0.85, 1.15)
        value = weekday_flat(game_minutes, 1 + (self.swing - 1) * 0.6) if flat else density(game_minutes, strength, self.swing)
        if self.sent is not None and abs(value - self.sent) < 0.05:
            return None
        self.sent = value
        return value

    def reset(self) -> None:
        self.sent = None


# -- 0.73.17: real traffic shapes ---------------------------------------------------------------------
# FHWA 2023 national hourly shares (urban / rural interstate weekday, M); weekend shapes, other roads, day factors and
# weather demand ratios E (data/traffic_curves.json, tools/traffic/build_traffic_curves.py). One owner of the shape:
# 2026-11-10 ('s "runtime curve mode"): the app. The traffic mod's car rules are flat; g_traffic is the smooth
# real curve x the day factor x the weather - never the same hours twice. (0.73.17-0.82: the mod held a coarse
# weekday step shape and g_traffic only the rest; such a bundle is still read until it is rebuilt.)
import json as _json
import time as _time
from pathlib import Path as _Path

CURVES = _Path(__file__).resolve().parent / "data" / "traffic_curves.json"
SEGMENTS = ((0, 5), (5, 7), (7, 10), (10, 15), (15, 19), (19, 24))
# the game's own day shape (vanilla s_car_u / s_car_h spawn frequencies, a step from each knot) - divided out
# when there is no traffic mod, so the night is not made quieter twice
VANILLA = {"urban": [(0, 0.2), (6, 1.0), (12, 0.6), (17, 1.0)], "road": [(0, 0.2), (7, 0.4)]}
WEATHER_KIND = {("rain", "light"): "light_rain", ("rain", "moderate"): "light_rain", ("rain", "heavy"): "heavy_rain",
                ("rain", "exceptional"): "heavy_rain", ("drizzle", ""): "light_rain", ("storm", ""): "heavy_rain",
                ("snow", "light"): "light_snow", ("snow", "moderate"): "light_snow", ("snow", "heavy"): "heavy_snow",
                ("mix", ""): "light_snow"}
_DATA: dict | None = None


def curves() -> dict:
    global _DATA
    if _DATA is None:
        _DATA = _json.loads(CURVES.read_text(encoding="utf-8"))
    return _DATA


def day_kind(game_minutes: float) -> str:
    d = int(game_minutes // 1440) % 7                     # game day 0 = Monday
    return "saturday" if d == 5 else "sunday" if d == 6 else "weekday"


def index_at(kind: str, day: str, hour: float) -> float:
    """The real mean-one demand index at a fractional hour (linear between hour centres, wrapping midnight)."""
    idx = curves()["roads"][kind][day]["index"]
    x = (hour - 0.5) % 24
    i = int(x)
    f = x - i
    return idx[i] * (1 - f) + idx[(i + 1) % 24] * f


def mod_profile(kind: str) -> list[tuple[int, float]]:
    """The OLD traffic mod's weekday step shape for a road kind (the mean real index of each segment) - still the base
    for a bundle built before the flat runtime mode, until the app rebuilds it with ATS closed."""
    idx = curves()["roads"]["urban" if kind == "urban" else "road"]["weekday"]["index"]
    return [(a, round(sum(idx[a:b]) / (b - a), 3)) for a, b in SEGMENTS]


# 2026-11-10 ( runtime curve mode): the car rules in the traffic mod are flat and g_traffic carries the car
# curve - and reaches the truck rules too. So a truck rule holds the research truck COUNT over the car index the app
# sends there, per segment the ratio of the sums (the segment's truck count stays the research one): trucks x
# g_traffic = the truck curve, fewest at night (only their SHARE is higher then), most from 8 to 14.
TRUCK_SEGMENTS = ((0, 5), (5, 9), (9, 18), (18, 22), (22, 24))


def truck_profile(kind: str) -> list[tuple[int, float]]:
    """The flat traffic mod's truck step shape: on the road (rural interstate) about 2.26 / 1.15 / 0.84 / 0.88 / 1.46,
    in town (the urban index) about 2.90 / 0.96 / 0.88 / 0.86 / 1.50."""
    t = curves()["trucks"]["weekday"]["index"]
    g = curves()["roads"]["urban" if kind == "urban" else "road"]["weekday"]["index"]
    return [(a, round(sum(t[a:b]) / sum(g[a:b]), 3)) for a, b in TRUCK_SEGMENTS]


def step(knots, hour: float) -> float:
    """A step shape (hour, value) - the value of the last knot at or before the hour (wrapping)."""
    knots = sorted(knots)
    val = knots[-1][1]
    for h, v in knots:
        if hour >= h:
            val = v
    return val


def _vanilla(kind: str, hour: float) -> float:
    k = VANILLA[kind]
    mean = sum(step(k, h + 0.5) for h in range(24)) / 24
    return step(k, hour) / mean


def weather_kind(kind: str, level: str = "", fog: str = "") -> str:
    """The  weather condition of what the game shows (dense fog when nothing falls)."""
    if kind:
        return WEATHER_KIND.get((kind, level), WEATHER_KIND.get((kind, ""), "light_rain"))
    return "fog_low_visibility" if fog == "dense" else "dry"


def target(game_minutes: float, kind: str = "road", weather: str = "dry", shaped: str | bool = "flat") -> float:
    """g_traffic for now: the real demand (road kind, day, hour, weather) over the shape the game already has.

    shaped: "flat" = our flat traffic mod (the app owns the hours: base 1, ~0.22 at night, ~1.73 at the peak);
    "stepped" / True = a bundle built before it (its step shape is divided out); False = the game's own shape."""
    day = day_kind(game_minutes)
    hour = game_minutes % 1440 / 60
    d = curves()["roads"]["urban" if kind == "urban" else "road"][day]
    desired = d["day"] * index_at("urban" if kind == "urban" else "road", day, hour)
    desired *= curves()["weather"].get(weather, {"demand": 1.0})["demand"]
    if shaped == "flat":
        base = 1.0
    elif shaped:
        base = step(mod_profile(kind), hour)
    else:
        base = _vanilla("urban" if kind == "urban" else "road", hour)
    return round(max(0.1, min(4.0, desired / max(0.1, base))), 2)


class RealTraffic:
    """Sends the target smoothly: at most one change every 30 s (real), at most 0.1 a time, only when it moved."""

    def __init__(self):
        self.sent: float | None = None
        self.at = -1e9

    def due(self, want: float, now: float | None = None) -> float | None:
        now = _time.monotonic() if now is None else now
        if self.sent is None:
            self.sent, self.at = want, now
            return want
        if abs(want - self.sent) < 0.05 or now - self.at < 30:
            return None
        step_ = max(-0.1, min(0.1, want - self.sent))
        self.sent, self.at = round(self.sent + step_, 2), now
        return self.sent

    def reset(self) -> None:
        self.sent = None
