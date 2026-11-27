"""0.74.25.26: the wind MEASURED near the truck, in the US (the maintainer: "can't we get the live wind somewhere?").

MET Norway (met_norway.py) gives the mean wind and its direction everywhere, but no gusts outside the Nordic area. The
US National Weather Service publishes what its stations (mostly airports) measure - "free to use for any purpose" - the same service the app already asks for the weather alerts:
  /points/{lat},{lon}                -> the stations near that point (kept for a day)
  /stations/{id}/observations/latest -> wind speed, gust, direction (km/h, degrees), kept 10 minutes
A gust left out of an observation means none was reported: the wind itself is then the strongest it blew. An
observation older than 2 hours, or none (Canada, Mexico, offline): None - the caller keeps MET's forecast (and its
estimated gust).
"""
from __future__ import annotations

import calendar
import json
import threading
import time
import urllib.request

API = "https://api.weather.gov"
UA = "ATS-Trucker-Life/0.74 github.com/Shadow1719/ats-trucker-life"
STATIONS_S = 24 * 3600
OBS_S = 600
MAX_AGE_S = 2 * 3600


def _num(block):
    v = (block or {}).get("value") if isinstance(block, dict) else None
    return float(v) if isinstance(v, (int, float)) else None


def _unix(iso: str | None) -> float | None:
    if not iso:
        return None
    try:
        return float(calendar.timegm(time.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S")))
    except ValueError:
        return None


def observed(doc: dict, now: float) -> dict | None:
    """An observation -> {"wind", "gust", "dir", "at", "station"} (km/h, degrees) or None (no wind / too old)."""
    p = (doc or {}).get("properties") or {}
    wind, gust, d = _num(p.get("windSpeed")), _num(p.get("windGust")), _num(p.get("windDirection"))
    at = _unix(p.get("timestamp"))
    if wind is None or at is None or now - at > MAX_AGE_S:
        return None
    return {"wind": round(wind, 1), "gust": round(gust if gust is not None else wind, 1), "dir": d, "at": at,
            "station": p.get("stationId") or ""}


class NwsWind:
    def __init__(self, fetch=None):
        self._fetch = fetch                       # tests: fetch(url) -> parsed JSON
        self._stations: dict = {}                 # (lat1, lon1) -> (at, [ids])
        self._obs: dict = {}                      # station -> (at, observation | None)
        self._lock = threading.Lock()

    def _http(self, url: str) -> dict:
        from .met_norway import _ssl_context
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/geo+json"})
        with urllib.request.urlopen(req, timeout=10, context=_ssl_context()) as r:
            return json.loads(r.read().decode("utf-8"))

    def _get(self, url: str) -> dict:
        return (self._fetch or self._http)(url)

    def stations(self, lat: float, lon: float, now: float) -> list[str]:
        key = (round(lat, 1), round(lon, 1))
        with self._lock:
            hit = self._stations.get(key)
        if hit and now - hit[0] < STATIONS_S:
            return hit[1]
        try:
            url = ((self._get(f"{API}/points/{lat:.4f},{lon:.4f}") or {}).get("properties") or {}).get("observationStations")
            feats = (self._get(url) or {}).get("features") or [] if url else []
            ids = [((f or {}).get("properties") or {}).get("stationIdentifier") for f in feats[:3]]
            ids = [i for i in ids if i]
        except Exception:  # noqa: BLE001 - outside the US (a 404), offline: none
            ids = []
        with self._lock:
            self._stations[key] = (now, ids)
        return ids

    def at(self, lat: float, lon: float, now: float | None = None) -> dict | None:
        """The nearest station's fresh wind (call off the UI thread), or None."""
        now = time.time() if now is None else now
        for sid in self.stations(lat, lon, now):
            with self._lock:
                hit = self._obs.get(sid)
            if hit and now - hit[0] < OBS_S:
                ob = hit[1]
            else:
                try:
                    ob = observed(self._get(f"{API}/stations/{sid}/observations/latest"), now)
                except Exception:  # noqa: BLE001
                    ob = None
                with self._lock:
                    self._obs[sid] = (now, ob)
            if ob is not None:
                return ob
        return None
