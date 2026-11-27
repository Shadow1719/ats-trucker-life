"""0.74.0: the calendar's weather ahead = the REAL forecast where the truck is (the maintainer: "take the estimate from the same
source as the live weather: 3-5 game days are a few hours in real life").

The hourly forecast at the truck's place - 0.74.25.26: MET Norway's (met_norway.py, the source the live weather uses):
hourly for ~2.5 days, then 6-hourly up to ~9 days.
The game clock runs ~19x faster than real time, so a game day ahead is ~76 real minutes ahead: game day +k is the real
weather of the hour(s) about k x 76 min from now. The rate is measured from the game clock when it can be (paused
time and sleep skew it; it is clamped), else 19. Past the last forecast hour: None - the climate normal takes over.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.request

URL = "met:{lat:.2f},{lon:.2f}"     # what a test's fetch gets; the app asks met_norway.client()
UA = "ATS-Trucker-Life (companion app)"
DEFAULT_RATE = 19.0                 # game minutes per real minute (ATS's default time compression)
CACHE_S = 30 * 60
# severity of a weather kind, for "the worst of the hours in that game day"
RANK = {"clear": 0, "cloudy": 1, "fog": 2, "rain": 3, "snow": 4, "storm": 5}


class Forecast:
    def __init__(self, fetch=None):
        self.fetch = fetch
        self._cache: dict = {}          # (lat, lon) rounded -> (at, hours)
        self._lock = threading.Lock()

    def _http(self, url: str) -> dict:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode("utf-8"))

    def hours(self, latlon, now: float | None = None) -> list[dict]:
        """[{t, code, temp, pprob, mm, wind, gust, dir}] for the place (cached 30 min). [] offline."""
        now = time.time() if now is None else now
        key = (round(latlon[0], 1), round(latlon[1], 1))
        with self._lock:
            hit = self._cache.get(key)
            if hit and now - hit[0] < CACHE_S:
                return hit[1]
        try:
            if self.fetch is not None:
                h = (self.fetch(URL.format(lat=latlon[0], lon=latlon[1])) or {}).get("hourly") or {}
            else:
                from .met_norway import client
                h = client().hourly(latlon[0], latlon[1], now)
            cols = ("time", "weather_code", "temperature_2m", "precipitation_probability", "precipitation",
                    "wind_speed_10m", "wind_gusts_10m", "wind_direction_10m", "relative_humidity_2m")
            n = len(h.get("time") or [])
            rows = list(zip(*((list(h.get(c) or []) + [None] * n)[:n] for c in cols)))   # a missing column: None
            out = [{"t": r[0], "code": r[1], "temp": r[2], "pprob": r[3], "mm": r[4], "wind": r[5], "gust": r[6], "dir": r[7],
                    "hum": r[8]}
                   for r in rows if isinstance(r[0], (int, float))]
        except Exception:  # noqa: BLE001 - offline / blocked: no forecast, the climate normal stays
            out = []
        with self._lock:
            self._cache[key] = (now, out)
        return out


def game_day(hours: list[dict], game_now: float, day_start: float, real_now: float, rate: float = DEFAULT_RATE) -> dict | None:
    """The real hours that fall into the game day starting at day_start (game minutes), summed up; None = beyond."""
    if not hours:
        return None
    rate = max(5.0, min(60.0, float(rate or DEFAULT_RATE)))
    t0 = real_now + (day_start - game_now) * 60 / rate
    t1 = t0 + 1440 * 60 / rate
    if t0 > hours[-1]["t"] + 3600:
        return None
    sel = [h for h in hours if h["t"] + 3600 > t0 and h["t"] < t1] or [min(hours, key=lambda h: abs(h["t"] - t0))]
    from .live_weather import WMO
    worst = max(sel, key=lambda h: (RANK.get(WMO.get(h["code"], ("clear",))[0], 0), h.get("mm") or 0))
    kind, en, ro = WMO.get(worst["code"], ("clear", "Clear", "Senin"))
    temps = [h["temp"] for h in sel if isinstance(h.get("temp"), (int, float))]
    num = lambda k: [h[k] for h in sel if isinstance(h.get(k), (int, float))]
    return {"kind": "forecast", "sky": kind, "en": en, "ro": ro, "code": worst["code"],
            "high_c": round(max(temps)) if temps else None, "low_c": round(min(temps)) if temps else None,
            "pprob": max(num("pprob"), default=None), "mm": round(sum(num("mm")), 1),
            "wind_kmh": round(max(num("wind"), default=0)), "gust_kmh": round(max(num("gust"), default=0)),
            "real_from": int(t0), "real_to": int(t1), "freezing": bool(temps and min(temps) <= 1 and kind in ("rain", "snow"))}


def series(hours: list[dict], game_now: float, real_now: float, rate: float = DEFAULT_RATE, step: int = 360,
           n: int = 32) -> list[dict]:
    """0.74.10: the calendar's weather chart - every `step` game minutes from now, the real hour it maps to
    ({gt, temp, pprob, mm, wind, code}); stops past the last forecast hour."""
    if not hours:
        return []
    rate = max(5.0, min(60.0, float(rate or DEFAULT_RATE)))
    out = []
    for k in range(n):
        gt = game_now + k * step
        t = real_now + k * step * 60 / rate
        if t > hours[-1]["t"] + 3600:
            break
        h = min(hours, key=lambda x: abs(x["t"] - t))
        out.append({"gt": gt, "temp": h.get("temp"), "pprob": h.get("pprob"), "mm": h.get("mm"), "wind": h.get("wind"),
                    "code": h.get("code")})
    return out


def now(hours: list[dict], real_now: float) -> dict | None:
    """The forecast hour closest to now (the 'current' block): temp, rain chance, humidity, wind, the sky."""
    if not hours:
        return None
    h = min(hours, key=lambda x: abs(x["t"] - real_now))
    if abs(h["t"] - real_now) > 3 * 3600:
        return None
    from .live_weather import WMO
    kind, en, ro = WMO.get(h.get("code"), ("clear", "Clear", "Senin"))
    return {"temp": h.get("temp"), "pprob": h.get("pprob"), "hum": h.get("hum"), "wind": h.get("wind"),
            "gust": h.get("gust"), "code": h.get("code"), "sky": kind, "en": en, "ro": ro}


class RateMeter:
    """Game minutes per real minute, from the game clock while it runs (two samples >= 2 real min apart)."""

    def __init__(self):
        self.last: tuple[float, float] | None = None
        self.rate = DEFAULT_RATE

    def feed(self, game_time, real_now: float | None = None) -> float:
        real_now = time.time() if real_now is None else real_now
        if not isinstance(game_time, (int, float)):
            return self.rate
        if self.last is None:
            self.last = (real_now, float(game_time))
            return self.rate
        dr, dg = (real_now - self.last[0]) / 60, float(game_time) - self.last[1]
        if dr >= 2:
            if 5 <= dg / dr <= 60:                  # a sleep / skip / pause gives nonsense: ignored
                self.rate = round(0.7 * self.rate + 0.3 * dg / dr, 2)
            self.last = (real_now, float(game_time))
        return self.rate
