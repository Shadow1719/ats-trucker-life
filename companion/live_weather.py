"""0.59: the real weather now where the truck is - for the map and the "Live" mode. 0.74.25.26: from MET Norway
(met_norway.py: free for commercial use too; Open-Meteo's free API is non-commercial only).

The game only knows nice / bad weather (rain, with an intensity; snow only with a winter mod), so the real sky is reduced
to that: rain, drizzle, showers, thunderstorms and snow -> bad; clear, clouds and fog -> nice. Only the weather counts,
not the date or the hour: a 3-hour real rain lasts ~2-3 game days (the game clock runs ~19x faster) - accepted.

A change needs ``confirm`` readings in a row (no flip-flopping on one shower). Until the probe can set the game's
weather (a console command), the mode is "log": the app shows and logs what it WOULD set.
"""
from __future__ import annotations

import json
import time
import urllib.request
from dataclasses import dataclass, field

URL = "met:{lat},{lon}"            # 0.74.25.26: what a test's fetch gets; the app asks met_norway.client()
UA = "ATS-Trucker-Life (companion app)"

# WMO weather codes (MET Norway's symbols are mapped to these - met_norway.SYMBOL_WMO): code -> (kind, English)
WMO_TEXT = {
    0: ("clear", "Clear"), 1: ("clear", "Mostly clear"), 2: ("cloudy", "Partly cloudy"), 3: ("cloudy", "Overcast"),
    45: ("fog", "Fog"), 48: ("fog", "Freezing fog"), 51: ("rain", "Light drizzle"), 53: ("rain", "Drizzle"),
    55: ("rain", "Heavy drizzle"), 56: ("rain", "Freezing drizzle"), 57: ("rain", "Freezing drizzle"),
    61: ("rain", "Light rain"), 63: ("rain", "Rain"), 65: ("rain", "Heavy rain"), 66: ("rain", "Freezing rain"),
    67: ("rain", "Freezing rain"), 68: ("rain", "Sleet"), 69: ("rain", "Heavy sleet"), 71: ("snow", "Light snow"),
    73: ("snow", "Snow"), 75: ("snow", "Heavy snow"), 77: ("snow", "Snow grains"), 80: ("rain", "Showers"),
    81: ("rain", "Showers"), 82: ("rain", "Violent showers"), 83: ("rain", "Sleet showers"),
    84: ("rain", "Heavy sleet showers"), 85: ("snow", "Snow showers"), 86: ("snow", "Heavy snow showers"),
    95: ("storm", "Thunderstorm"), 96: ("storm", "Thunderstorm, hail"), 99: ("storm", "Thunderstorm, hail")}
# the app runs in English: the third field (once a second language) holds the English text too - callers unpack three
WMO = {code: (kind, en, en) for code, (kind, en) in WMO_TEXT.items()}
BAD = {"rain", "storm", "snow"}


@dataclass
class LiveConfig:
    mode: str = "log"               # off / log (show + log what it would set) / apply (when the probe supports it)
    interval_min: float = 15.0      # real minutes between readings (and at every new city)
    min_rain_mm: float = 0.0        # a rain code with less precipitation than this counts as nice
    confirm: int = 2                # readings in a row before the game weather would change

    def clean(self) -> "LiveConfig":
        self.mode = self.mode if self.mode in ("off", "log", "apply") else "log"
        self.interval_min = max(5.0, min(120.0, float(self.interval_min)))
        self.min_rain_mm = max(0.0, min(5.0, float(self.min_rain_mm)))
        self.confirm = max(1, min(6, int(self.confirm)))
        return self


def reading(data: dict, min_rain_mm: float = 0.0) -> dict | None:
    """{"current": {...}} (Open-Meteo's shape, which met_norway.current() gives) -> {"code", "kind", "en", "ro", "mm",
    "temp", "wind", "game"} (game = "bad" / "nice")."""
    cur = (data or {}).get("current") or {}
    code = cur.get("weather_code")
    if not isinstance(code, int) or code not in WMO:
        return None
    kind, en, ro = WMO[code]
    mm = cur.get("precipitation") if isinstance(cur.get("precipitation"), (int, float)) else 0.0
    bad = kind in BAD and not (kind == "rain" and mm < min_rain_mm)
    return {"code": code, "kind": kind, "en": en, "ro": ro, "mm": mm, "temp": cur.get("temperature_2m"),
            "wind": cur.get("wind_speed_10m"), "clouds": cur.get("cloud_cover"), "game": "bad" if bad else "nice",
            "gust": cur.get("wind_gusts_10m"), "wind_dir": cur.get("wind_direction_10m")}   # 0.74.0: the crosswind


@dataclass
class LiveWeather:
    config: LiveConfig = field(default_factory=LiveConfig)
    fetch: object = None
    last: dict | None = None
    place: str | None = None
    at: float = 0.0
    game: str | None = None          # what the game weather is / would be
    pending: list = field(default_factory=list)

    def _http(self, url: str) -> dict:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode("utf-8"))

    def due(self, place: str | None, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        return self.config.mode != "off" and bool(place) and (place != self.place or now - self.at >= self.config.interval_min * 60)

    def update(self, place: str, latlon, now: float | None = None) -> str | None:
        """Read the sky at latlon. Returns "bad" / "nice" when the game weather should change now, else None."""
        now = time.time() if now is None else now
        self.at, self.place = now, place
        try:
            if self.fetch is not None:
                data = self.fetch(URL.format(lat=latlon[0], lon=latlon[1]))
            else:
                from .met_norway import client
                data = {"current": client().current(latlon[0], latlon[1])}
            r = reading(data, self.config.min_rain_mm)
        except Exception:  # noqa: BLE001 - offline / blocked: try again next time
            return None
        if r is None:
            return None
        r["place"], r["at"] = place, now
        self.last = r
        self.pending = (self.pending + [r["game"]])[-self.config.confirm:]
        if len(self.pending) == self.config.confirm and len(set(self.pending)) == 1 and self.pending[0] != self.game:
            self.game = self.pending[0]
            return self.game
        return None
