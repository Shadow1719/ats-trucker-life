"""Model cloud cover at the truck; independent of the satellite display's colours. 0.74.25.26: MET Norway's
(met_norway.py), in the shape Open-Meteo's "current" had."""
import json
import math
import time


KEEP_KM = 80     # a cloud reading holds this far from where it was taken


def distance(a, b):
    return math.hypot((a[0]-b[0])*111, (a[1]-b[1])*111*math.cos(math.radians(a[0])))


class CloudWeather:
    def __init__(self, fetch=None):
        self.fetch = fetch                       # tests: fetch(url) -> Open-Meteo-shaped JSON text
        self.last = None
        self.checked = -1e20

    def read(self, ll, now=None):
        now = time.time() if now is None else now
        if not ll:
            return None
        # 0.69: the ATS map is ~1:20 - at highway speed the truck covers ~20 real km in half a minute. The old 20 km
        # validity dropped the reading between two fetches, the sky fell back to "nice" and came back "bad" at the
        # next fetch (nice / bad every ~40 s, a new random game sky each time). Now a reading stays valid for 80 km /
        # 20 min (cloud decks are that large) and a moving truck asks again every 30 s.
        valid = bool(self.last and distance(ll, self.last["ll"]) <= KEEP_KM and
                     0 <= now-self.last["at"] <= 1200 and -300 <= now-self.last["observed_at"] <= 1800)
        moved = bool(self.last and distance(ll, self.last["ll"]) > 15)
        if now-self.checked >= (30 if moved else 300):
            self.checked = now
            try:
                if self.fetch is not None:
                    current = json.loads(self.fetch(f"met:{ll[0]:.4f},{ll[1]:.4f}"))["current"]
                else:
                    from .met_norway import client
                    current = dict(client().current(ll[0], ll[1], now) or {})
                    if isinstance(current.get("wind_speed_10m"), (int, float)):
                        current["wind_speed_10m"] = round(current["wind_speed_10m"] / 3.6, 2)   # m/s, as asked before
                cover, observed = current.get("cloud_cover"), current.get("time")
                if (type(cover) not in (int, float) or not math.isfinite(cover) or not 0 <= cover <= 100 or
                        type(observed) not in (int, float) or not math.isfinite(observed) or
                        not -300 <= now-observed <= 1800):
                    raise ValueError("invalid/stale cloud observation")
                # Hysteresis prevents the sky changing repeatedly around a single threshold.
                was_overcast = valid and self.last["overcast"]
                self.last = {"cover": cover, "observed_at": observed, "at": now, "ll": list(ll),
                             "overcast": cover >= (60 if was_overcast else 80)}
                # 0.73.16: what the fusion needs - a modelled current, not a station (None = unknown)
                num = lambda k: current.get(k) if type(current.get(k)) in (int, float) and math.isfinite(current.get(k)) else None  # noqa: E731
                interval = num("interval") or 900
                mm = num("precipitation")
                self.last.update(code=current.get("weather_code") if type(current.get("weather_code")) is int else None,
                                 rate=None if mm is None else mm / (interval / 3600.0), temp=num("temperature_2m"),
                                 dew=num("dew_point_2m"), cape=num("cape"), wind=num("wind_speed_10m"),
                                 visibility=num("visibility"))
                valid = True
            except Exception:
                pass  # Keep only a nearby, still-fresh previous observation.
        return dict(self.last) if valid else None
