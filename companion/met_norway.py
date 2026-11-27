"""0.74.25.26: the live weather from MET Norway (the maintainer 2026-10-31: "move the weather to MET Norway - if we don't do it
now, we pile up again"). : Open-Meteo's free API is non-commercial only, and a project that also sells paid
addons counts as commercial even for its free buttons; MET Norway's Locationforecast allows commercial and paid apps
(NLOD 2.0 / CC BY 4.0: "Based on data from MET Norway", the licence linked, our changes said).

One fetch of Locationforecast 2.0 "complete" per place, kept until its own Expires (their terms: identify the app with a
contact in the User-Agent, coordinates at most 4 decimals, honour Expires / If-Modified-Since, no hammering - at most
20 requests a second across ALL installations together). The answer is turned into the shapes the app already reads,
so the rest of the weather code is unchanged:
  current(lat, lon)  -> Open-Meteo's "current" block: weather_code (WMO, from MET's symbol), precipitation (mm the next
                        hour), temperature_2m, dew_point_2m, relative_humidity_2m, cloud_cover, wind_speed_10m (km/h),
                        wind_gusts_10m (km/h), wind_direction_10m, time (unix), interval (s); cape / visibility: None
  hourly(lat, lon)   -> Open-Meteo's "hourly" columns (time unix, weather_code, temperature_2m, precipitation,
                        precipitation_probability, wind_speed_10m, wind_gusts_10m, wind_direction_10m,
                        relative_humidity_2m): hourly for ~2.5 days, then 6-hourly up to ~9 days
Outside the Nordic area (America): no gusts (estimated: GUST_FACTOR) and no rain probability (None - shown as unknown).
  daily_range(...)   -> (low, high) of the next 24 hours
"""
from __future__ import annotations

import calendar
import json
import threading
import time
import urllib.error
import urllib.request
from email.utils import parsedate_to_datetime

API = "https://api.met.no/weatherapi/locationforecast/2.0/complete?lat={lat:.4f}&lon={lon:.4f}"
UA = "ATS-Trucker-Life/0.74 github.com/Shadow1719/ats-trucker-life"
CREDIT = "Based on data from MET Norway (api.met.no, CC BY 4.0), turned into game weather by Trucker Life"
MIN_GAP_S = 60.0                  # never ask for one place more than once a minute, whatever Expires says
# outside the Nordic area MET gives no gusts (ECMWF-based) - the usual gust factor over land (the 10-minute mean wind x
# 1.4-1.6, WMO guidance): without it the crosswind (road_grip) would be nil everywhere in America
GUST_FACTOR = 1.5

# MET's symbol (without _day / _night / _polartwilight) -> the WMO code the app's tables use (live_weather.WMO)
SYMBOL_WMO = {
    "clearsky": 0, "fair": 1, "partlycloudy": 2, "cloudy": 3, "fog": 45,
    "lightrain": 61, "rain": 63, "heavyrain": 65,
    "lightrainshowers": 80, "rainshowers": 81, "heavyrainshowers": 82,
    "lightsleet": 68, "sleet": 68, "heavysleet": 69,
    "lightsleetshowers": 83, "sleetshowers": 83, "heavysleetshowers": 84,
    "lightsnow": 71, "snow": 73, "heavysnow": 75,
    "lightsnowshowers": 85, "snowshowers": 85, "heavysnowshowers": 86,
}


def wmo(symbol: str | None) -> int | None:
    """MET's symbol_code -> a WMO weather code; any "...thunder" -> 95; unknown -> None."""
    if not symbol:
        return None
    s = str(symbol).split("_", 1)[0].lower()
    if "thunder" in s:
        return 95
    return SYMBOL_WMO.get(s)


def _unix(iso: str) -> float | None:
    try:
        return float(calendar.timegm(time.strptime(iso, "%Y-%m-%dT%H:%M:%SZ")))
    except (TypeError, ValueError):
        return None


def _kmh(ms):
    return round(ms * 3.6, 1) if isinstance(ms, (int, float)) else None


def _step(entry: dict) -> tuple[dict, int]:
    """(the next period's block, its length in hours): next_1_hours, else next_6_hours, else next_12_hours."""
    data = entry.get("data") or {}
    for key, h in (("next_1_hours", 1), ("next_6_hours", 6), ("next_12_hours", 12)):
        if isinstance(data.get(key), dict):
            return data[key], h
    return {}, 1


def rows(doc: dict) -> list[dict]:
    """MET's timeseries -> [{t, code, temp, dew, hum, cloud, wind, gust, dir, mm, pprob, hours}] (wind in km/h)."""
    out = []
    for e in ((doc or {}).get("properties") or {}).get("timeseries") or []:
        t = _unix(e.get("time"))
        inst = (((e.get("data") or {}).get("instant") or {}).get("details")) or {}
        nxt, hours = _step(e)
        det = nxt.get("details") or {}
        if t is None:
            continue
        out.append({"t": t, "code": wmo((nxt.get("summary") or {}).get("symbol_code")),
                    "temp": inst.get("air_temperature"), "dew": inst.get("dew_point_temperature"),
                    "hum": inst.get("relative_humidity"), "cloud": inst.get("cloud_area_fraction"),
                    "fog": inst.get("fog_area_fraction"), "wind": _kmh(inst.get("wind_speed")),
                    "gust": _kmh(inst.get("wind_speed_of_gust") if isinstance(inst.get("wind_speed_of_gust"), (int, float))
                                 else inst["wind_speed"] * GUST_FACTOR if isinstance(inst.get("wind_speed"), (int, float))
                                 else None),
                    "dir": inst.get("wind_from_direction"),
                    "mm": det.get("precipitation_amount"), "pprob": det.get("probability_of_precipitation"),
                    "hours": hours})
    return out


_ctx = None


def _ssl_context():
    """api.met.no's certificate (GEANT, HARICA root) is often not in Python's view of the Windows store - Windows' own
    check (truststore: what the browser does, roots fetched on demand) knows it. truststore, else the copy pip carries,
    else Python's default."""
    global _ctx
    if _ctx is None:
        import ssl
        try:
            import truststore
        except ImportError:
            try:
                from pip._vendor import truststore
            except ImportError:
                truststore = None
        _ctx = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT) if truststore else ssl.create_default_context()
    return _ctx


class MetNorway:
    """One client for the whole app (thread-safe): fetches, keeps each place's answer until it expires."""

    def __init__(self, fetch=None):
        self._fetch = fetch                       # tests: fetch(url, headers) -> (status, body_text, headers)
        self._cache: dict = {}                    # (lat4, lon4) -> {"rows", "expires", "modified", "at"}
        self._lock = threading.Lock()

    def _http(self, url: str, headers: dict):
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=10, context=_ssl_context()) as r:
                return r.status, r.read().decode("utf-8"), dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, "", dict(e.headers or {})

    def _rows(self, lat: float, lon: float, now: float | None = None) -> list[dict]:
        now = time.time() if now is None else now
        key = (round(float(lat), 4), round(float(lon), 4))
        with self._lock:
            hit = self._cache.get(key)
        if hit and (now < hit["expires"] or now - hit["at"] < MIN_GAP_S):
            return hit["rows"]
        headers = {"User-Agent": UA, "Accept": "application/json"}
        if hit and hit.get("modified"):
            headers["If-Modified-Since"] = hit["modified"]
        try:
            status, body, h = (self._fetch or self._http)(API.format(lat=key[0], lon=key[1]), headers)
        except Exception:  # noqa: BLE001 - offline / blocked: the last answer, if any
            return hit["rows"] if hit else []
        h = {str(k).lower(): v for k, v in (h or {}).items()}
        expires = now + 1800
        try:
            if h.get("expires"):
                expires = parsedate_to_datetime(h["expires"]).timestamp()
        except (TypeError, ValueError):
            pass
        if status == 304 and hit:
            new = dict(hit, expires=expires, at=now)
        elif status == 200:
            try:
                new = {"rows": rows(json.loads(body)), "expires": expires, "modified": h.get("last-modified"), "at": now}
            except ValueError:
                return hit["rows"] if hit else []
        else:                                     # 403 (a bad User-Agent), 429 (too many), 5xx: try later
            if hit:
                hit["at"] = now
            return hit["rows"] if hit else []
        with self._lock:
            self._cache[key] = new
            if len(self._cache) > 64:             # a long trip: the oldest places go
                for k in sorted(self._cache, key=lambda k: self._cache[k]["at"])[:16]:
                    self._cache.pop(k, None)
        return new["rows"]

    # -- the shapes the app reads (Open-Meteo's) ----------------------------------------------------------------------
    def current(self, lat: float, lon: float, now: float | None = None) -> dict | None:
        now = time.time() if now is None else now
        rs = self._rows(lat, lon, now)
        past = [r for r in rs if r["t"] <= now + 1800]
        r = (past[-1] if past else (rs[0] if rs else None))
        if r is None:
            return None
        mm = r["mm"] if isinstance(r["mm"], (int, float)) else 0.0
        # "now" for a reader that checks the observation's age (cloud_weather: -5 min .. +30 min) - a forecast hour
        # within the hour IS the current state; an older one keeps its own time (and is then refused as stale)
        return {"time": now if abs(r["t"] - now) <= 3600 else r["t"], "interval": 3600 * r["hours"], "weather_code": r["code"],
                "precipitation": round(mm / r["hours"], 2), "temperature_2m": r["temp"], "dew_point_2m": r["dew"],
                "relative_humidity_2m": r["hum"], "cloud_cover": r["cloud"], "wind_speed_10m": r["wind"],
                "wind_gusts_10m": r["gust"], "wind_direction_10m": r["dir"], "fog": r["fog"],
                "cape": None, "visibility": None}

    def hourly(self, lat: float, lon: float, now: float | None = None) -> dict:
        rs = self._rows(lat, lon, now)
        return {"time": [r["t"] for r in rs], "weather_code": [r["code"] for r in rs],
                "temperature_2m": [r["temp"] for r in rs], "precipitation": [r["mm"] for r in rs],
                "precipitation_probability": [r["pprob"] for r in rs], "wind_speed_10m": [r["wind"] for r in rs],
                "wind_gusts_10m": [r["gust"] for r in rs], "wind_direction_10m": [r["dir"] for r in rs],
                "relative_humidity_2m": [r["hum"] for r in rs]}

    def daily_range(self, lat: float, lon: float, now: float | None = None) -> tuple[float, float] | None:
        now = time.time() if now is None else now
        temps = [r["temp"] for r in self._rows(lat, lon, now)
                 if now - 3600 <= r["t"] <= now + 24 * 3600 and isinstance(r["temp"], (int, float))]
        return (min(temps), max(temps)) if temps else None


_client: MetNorway | None = None
_client_lock = threading.Lock()


def client() -> MetNorway:
    """The app's one client (one cache, one rate for the whole app)."""
    global _client
    with _client_lock:
        if _client is None:
            _client = MetNorway()
        return _client
