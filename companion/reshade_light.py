"""0.74.25.33: the live light through ReShade (TL_LiveLight.fx; the maintainer: "the live light got stuck and it is not quite
right anyway - ReShade"). The picture follows the weather and the sun the way a camera would see it: an overcast day
flatter, cooler and a touch darker, rain greyer with the distance washed out, fog a haze that swallows the far road,
a storm dark and cold, the low sun warm - all small steps over the game's own light, never a filter look.

targets -> exposure (EV), contrast / saturation (offsets from 1), warmth (-1 cool .. 1 warm), haze (0..1), already
scaled by the player's strength. The add-on eases them over ~10 s, so the weather changes the light slowly.
"""
from __future__ import annotations

import math
from datetime import date

NEUTRAL = {"exposure": 0.0, "contrast": 0.0, "sat": 0.0, "warmth": 0.0, "haze": 0.0}


def sun_elevation(lat: float, minute_of_day: float, day_of_year: int) -> float:
    """Degrees above the horizon at local solar time (minute 0..1440) - the plain textbook formula, close enough for
    the light's colour."""
    decl = math.radians(23.44) * math.sin(math.radians(360.0 / 365.0 * (day_of_year - 81)))
    h = math.radians(15.0 * (minute_of_day / 60.0 - 12.0))
    phi = math.radians(lat)
    s = math.sin(phi) * math.sin(decl) + math.cos(phi) * math.cos(decl) * math.cos(h)
    return math.degrees(math.asin(max(-1.0, min(1.0, s))))


def _smooth(x: float, a: float, b: float) -> float:
    t = max(0.0, min(1.0, (x - a) / (b - a))) if b != a else float(x >= b)
    return t * t * (3 - 2 * t)


def targets(kind: str | None, clouds, rain: float, sun: float | None, strength: float = 0.7) -> dict:
    """kind: live_weather's ("clear", "cloudy", "fog", "drizzle", "rain", "snow", "thunder", ...); clouds 0..100 or
    None; rain 0..1 (the game's own wetness, else the reading's); sun = elevation in degrees or None."""
    out = dict(NEUTRAL)
    c = max(0.0, min(1.0, float(clouds) / 100.0)) if isinstance(clouds, (int, float)) else (
        0.9 if kind in ("cloudy", "fog", "drizzle", "rain", "snow", "thunder") else 0.2)
    r = max(0.0, min(1.0, float(rain or 0.0)))
    k = kind or ""
    # overcast: flatter, a little darker, cooler, less colour
    out["contrast"] -= 0.06 * c                       # 2026-11-01: halved - it read as washed out (the maintainer)
    out["sat"] -= 0.08 * c
    out["warmth"] -= 0.12 * c
    out["exposure"] -= 0.10 * c
    # wet: greyer, and the distance goes milky
    out["sat"] -= 0.08 * r
    out["contrast"] -= 0.04 * r
    out["haze"] += 0.25 * r
    if k == "fog":
        out["haze"] += 0.6
        out["contrast"] -= 0.08
    elif k == "thunder":
        out["exposure"] -= 0.35
        out["warmth"] -= 0.15
        out["sat"] -= 0.1
        out["contrast"] += 0.05                       # the storm's light is hard under the dark base
    elif k == "snow":
        out["warmth"] -= 0.2
        out["exposure"] += 0.1
        out["haze"] += 0.25
    if sun is not None:
        # the low sun is warm and a little richer (less so behind clouds); after sunset the light cools
        low = _smooth(sun, -2.0, 3.0) * (1.0 - _smooth(sun, 6.0, 16.0))
        out["warmth"] += 0.45 * low * (1.0 - 0.7 * c)
        out["sat"] += 0.08 * low * (1.0 - c)
        dusk = 1.0 - _smooth(sun, -6.0, 0.0)
        out["warmth"] -= 0.15 * dusk
    s = max(0.0, min(1.0, float(strength)))
    lim = {"exposure": (-1.0, 0.5), "contrast": (-0.3, 0.2), "sat": (-0.4, 0.2), "warmth": (-0.6, 0.6), "haze": (0.0, 0.8)}
    return {key: round(max(lim[key][0], min(lim[key][1], v)) * s, 4) for key, v in out.items()}


def from_app(app) -> dict:
    """targets() from what the app knows now: the live weather reading, the game's rain, the game clock + the truck's
    latitude for the sun."""
    from . import probe_dashboard
    with probe_dashboard.lock:
        d = dict((probe_dashboard.state.get("data") or {}))
    live = getattr(getattr(app, "live", None), "last", None) or {}
    rain = d.get("world.rain")
    if not isinstance(rain, (int, float)):
        rain = min(1.0, float(live.get("mm") or 0.0) / 4.0)
    sun = None
    gt = d.get("game.time")
    try:
        ll = app.truck_ll(d.get("truck.world.placement")) if d.get("truck.world.placement") is not None else None
    except Exception:  # noqa: BLE001 - no position yet
        ll = None
    if isinstance(gt, (int, float)) and ll:
        sun = sun_elevation(float(ll[0]), float(gt) % 1440, date.today().timetuple().tm_yday)
    strength = float(app.settings.get("reshade_light_strength") or 0) / 100.0
    return targets(live.get("kind"), live.get("clouds"), rain, sun, strength)
