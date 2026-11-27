"""0.73: one temperature for the game (a note "weather_temperature_alerts", agreed with the player).

Live mode keeps the real rain, clouds, radar and official alerts. The temperature cannot be the real one right now:
the game's day runs ~19x faster, so at 15:00 in the game it may be 03:00 where the truck really is (a "freeze
warning" on the map while the driver says it is hot). So: the real day's low / high at the truck's real position
(0.74.25.26: MET Norway, the next 24 hours - met_norway.py), laid on the game's own clock - low at 06:00, high at 15:00 (the same curve as the app's
climate model). The map, the phone and the driver's lines all use this one value; the real one now is shown beside
it on the map. Official alerts keep their real times.
"""
from __future__ import annotations

import math
import time

UA = "ATS-Trucker-Life (companion app)"


def curve(low: float, high: float, hour: float) -> float:
    """Low at 06:00, high at 15:00, cosine in between (weather.py's day)."""
    h = hour % 24
    if 6 <= h <= 15:
        f = (1 - math.cos(math.pi * (h - 6) / 9)) / 2
    else:
        f = (1 + math.cos(math.pi * ((h - 15) % 24) / 15)) / 2
    return low + (high - low) * f


def _km(a, b) -> float:
    return math.hypot((a[0] - b[0]) * 111.0, (a[1] - b[1]) * 111.0 * math.cos(math.radians((a[0] + b[0]) / 2)))


class TempProfile:
    def __init__(self, every_s: float = 1800.0, move_km: float = 80.0, fetch=None):
        self.every_s, self.move_km = every_s, move_km
        self.low = self.high = None
        self.at = 0.0
        self.where = None
        self._fetch = fetch or self._met

    @staticmethod
    def _met(lat: float, lon: float) -> dict:
        """MET Norway's next 24 hours as {"daily": {...}} (the shape tests and the old source give)."""
        from .met_norway import client
        rng = client().daily_range(lat, lon)
        return {"daily": {"temperature_2m_min": [rng[0]], "temperature_2m_max": [rng[1]]}} if rng else {}

    def due(self, ll, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        return bool(ll) and (self.where is None or now - self.at >= self.every_s or _km(ll, self.where) >= self.move_km)

    def refresh(self, ll, now: float | None = None) -> bool:
        """Fetch the day's low / high here (call off the UI thread). True when it has a profile."""
        self.at = time.time() if now is None else now
        self.where = tuple(ll)
        try:
            daily = (self._fetch(ll[0], ll[1]) or {}).get("daily") or {}
            lo, hi = (daily.get("temperature_2m_min") or [None])[0], (daily.get("temperature_2m_max") or [None])[0]
        except Exception:  # noqa: BLE001 - offline: keep the last profile
            return self.low is not None
        if isinstance(lo, (int, float)) and isinstance(hi, (int, float)):
            self.low, self.high = float(min(lo, hi)), float(max(lo, hi))
        return self.low is not None

    def value(self, game_minutes) -> float | None:
        """The temperature at this game time, or None (no profile / no game time)."""
        if self.low is None or not isinstance(game_minutes, (int, float)):
            return None
        return round(curve(self.low, self.high, (game_minutes % 1440) / 60.0), 1)
