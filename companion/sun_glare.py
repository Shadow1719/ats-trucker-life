"""0.78.0 (the maintainer 2026-11-06): the low sun ahead - from the game's clock, where the truck is and where it heads: a
banner on the phone with the shade advice (the game's window shades: core CABCTL winlshadedwn / winrshadedwn).
Pure maths here; LiveMixin._glare_tick (live_ui.py) reads the game and says it."""
from __future__ import annotations

import math

LOW_DEG = 15.0          # a sun higher than this is over the windscreen's top edge
AHEAD_DEG = 35.0        # within this angle of the heading = in your eyes
GAME_DAY = 172          # ATS's light is 21 June unless a date is written (radar_weather.GAME_DAY)


def summer_time(day_of_year: int) -> bool:
    return 70 <= day_of_year < 308


def sun(game_minutes: float, lat: float, day_of_year: int = GAME_DAY) -> tuple[float, float]:
    """(elevation, azimuth) in degrees; azimuth 0 = north, clockwise. The clock is local with summer time, as in
    radar_weather.sun_height."""
    decl = math.radians(23.44) * math.sin(math.radians(360.0 / 365.0 * (day_of_year - 81)))
    solar = game_minutes - (60 if summer_time(day_of_year) else 0)
    h = math.radians(15.0 * ((solar % 1440) / 60.0 - 12.0))
    phi = math.radians(float(lat))
    s = math.sin(phi) * math.sin(decl) + math.cos(phi) * math.cos(decl) * math.cos(h)
    elev = math.degrees(math.asin(max(-1.0, min(1.0, s))))
    az = math.degrees(math.atan2(math.sin(h), math.cos(h) * math.sin(phi) - math.tan(decl) * math.cos(phi))) + 180.0
    return elev, az % 360.0


def glare(game_minutes, lat, bearing, day_of_year: int = GAME_DAY) -> float:
    """0..1: how much the sun is in the driver's eyes (0 = not at all). Clouds and rain are the caller's."""
    if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in (game_minutes, lat, bearing)):
        return 0.0
    elev, az = sun(game_minutes, lat, day_of_year)
    if not 0.0 < elev < LOW_DEG:
        return 0.0
    off = abs((az - bearing + 180.0) % 360.0 - 180.0)
    if off > AHEAD_DEG:
        return 0.0
    return round((1.0 - off / AHEAD_DEG) * (1.0 - elev / LOW_DEG), 3)


def side(game_minutes, lat, bearing, day_of_year: int = GAME_DAY) -> str:
    """Which shade: the sun left or right of the heading (straight ahead = the driver's, left)."""
    _, az = sun(game_minutes, lat, day_of_year)
    return "right" if (az - bearing) % 360.0 < 180.0 and (az - bearing) % 360.0 > 5.0 else "left"
