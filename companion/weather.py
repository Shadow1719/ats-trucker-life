"""0.56: the Climate weather model - the weather of the game day from real climate normals.

Data: data/climate.json (142 zones x 12 months, built by tools/weather/build_climate_json.py from 's CSV:
NOAA / ECCC 1991-2020 normals plus marked estimates). Per zone and day:

1. Wet or dry from a two-state Markov chain ( patterns.md): P(wet | wet yesterday) = rho + (1-rho) p,
   P(wet | dry yesterday) = (1-rho) p, p = the month's wet-day share, rho = persistence (0.2-0.4).
2. A wet day is snow with snow/p, else a storm with thunder/(p-snow), else rain; heavy with heavy/p. The air decides
   too: no snow on a warm day, no rain on a deep-frozen one.
3. A dry day is clear / partly cloudy / cloudy from the month's clear and cloudy shares.
4. Fog is an overlay of its own (fog days %), mostly at night and in the morning.
5. When it happens: afternoon storms in the Rockies / Southwest monsoon / Florida summer, plains storms also at night,
   frontal rain 6-18 h, showers 0.5-3 h, snow 6-24 h, fog 2-6 h from the early hours (patterns.md).
6. Temperature: the month's mean high / low (blended between months), a day anomaly, a daily curve (low at 6, high at
   15).

What happened is the truth: the same seed, zone and day always give the same weather (a per-day random number, and
the chain remembers each day it has decided), so the CB, the phone forecast and the game all read the same weather.
A CB driver announcing rain ahead reads it from here - announced weather always comes (the maintainer's rule).

The forecast is the truth seen through an imperfect model: the icon is right ~98 / 95 / 90 / 75 % of the time today /
tomorrow / in 3 days / in 7 days, temperatures off by 1.5 / 2.5 / 4 C (marked E). The forecast for a day
changes from one issue day to the next, never the truth.

Zones: the state / province from the game's country token; in a state with several zones the city decides (a station
city, our small table, or data/city_zones.json when it exists), else the state's main zone.
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
I = {k: n for n, k in enumerate(("wet", "rain", "snow", "thunder", "fog", "heavy", "high_c", "low_c", "cloudy", "clear",
                                 "rho"))}

# game country token -> (country, state / province code)
US = {"alabama": "AL", "arizona": "AZ", "arkansas": "AR", "california": "CA", "colorado": "CO", "connecticut": "CT",
      "delaware": "DE", "florida": "FL", "georgia": "GA", "idaho": "ID", "illinois": "IL", "indiana": "IN", "iowa": "IA",
      "kansas": "KS", "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD", "massachusetts": "MA",
      "michigan": "MI", "minnesota": "MN", "mississippi": "MS", "missouri": "MO", "montana": "MT", "nebraska": "NE",
      "nevada": "NV", "new_hampshire": "NH", "new_jersey": "NJ", "new_mexico": "NM", "new_york": "NY", "newyork": "NY",
      "north_carolina": "NC", "ncarolina": "NC", "north_dakota": "ND", "ndakota": "ND", "ohio": "OH",
      "oklahoma": "OK", "oregon": "OR", "pennsylvania": "PA", "rhode_island": "RI", "south_carolina": "SC",
      "scarolina": "SC", "south_dakota": "SD", "sdakota": "SD", "tennessee": "TN", "texas": "TX", "utah": "UT",
      "vermont": "VT", "virginia": "VA", "washington": "WA", "west_virginia": "WV", "wvirginia": "WV",
      "wisconsin": "WI", "wyoming": "WY"}
CANADA = {"alberta": "AB", "britcolumb": "BC", "britishcolumbia": "BC", "british_columbia": "BC", "manitoba": "MB",
          "newbrunsw": "NB", "new_brunswick": "NB", "newfoundland": "NL", "newfound": "NL", "nova_scotia": "NS",
          "novascoti": "NS", "ontario": "ON", "pei": "PE", "quebec": "QC", "saskatchewan": "SK", "saskatche": "SK",
          "britcolum": "BC"}
# the main zone of a state with several (where most of its game roads are)
MAIN_ZONE = {"CA": "CA_central_valley", "TX": "TX_north", "CO": "CO_east_plains", "WA": "WA_west", "OR": "OR_willamette",
             "AZ": "AZ_low_desert", "NV": "NV_south", "NM": "NM_central_valleys", "MT": "MT_northcentral",
             "ID": "ID_south", "UT": "UT_wasatch_valleys", "WY": "WY_south_high_plains", "FL": "FL_central",
             "GA": "GA_inland", "IL": "IL_north", "KS": "KS_east", "LA": "LA_inland", "ME": "ME_coast",
             "MI": "MI_lower", "MN": "MN_south", "MO": "MO_north", "NC": "NC_coast_piedmont", "ND": "ND_east",
             "NE": "NE_east", "NY": "NY_southeast", "OK": "OK_east", "PA": "PA_east", "SD": "SD_east",
             "TN": "TN_west_central", "VA": "VA_coast_piedmont", "WI": "WI_south",
             "AB": "AB_south_prairie", "BC": "BC_south_coast", "MB": "MB_south", "NB": "NB_interior",
             "NL": "NL_newfoundland", "ON": "ON_golden_horseshoe", "QC": "QC_southwest", "SK": "SK_south"}
# cities the stations do not name, for the zones a driver crosses most (more in data/city_zones.json)
CITY_ZONE = {
    "los angeles": "CA_south_coast", "san diego": "CA_south_coast", "santa barbara": "CA_south_coast",
    "oxnard": "CA_south_coast", "long beach": "CA_south_coast", "san francisco": "CA_central_coast",
    "oakland": "CA_central_coast", "san jose": "CA_central_coast", "santa cruz": "CA_central_coast",
    "san rafael": "CA_central_coast", "salinas": "CA_central_coast", "san luis obispo": "CA_central_coast",
    "eureka": "CA_north_coast", "crescent city": "CA_north_coast", "sacramento": "CA_central_valley",
    "stockton": "CA_central_valley", "modesto": "CA_central_valley", "merced": "CA_central_valley",
    "fresno": "CA_central_valley", "bakersfield": "CA_central_valley", "redding": "CA_central_valley",
    "truckee": "CA_sierra", "barstow": "CA_desert", "el centro": "CA_desert", "palm springs": "CA_desert",
    "hilt": "CA_northeast", "alturas": "CA_northeast",
    "houston": "TX_gulf", "galveston": "TX_gulf", "beaumont": "TX_gulf", "port arthur": "TX_gulf",
    "corpus christi": "TX_south", "brownsville": "TX_south", "laredo": "TX_south", "mcallen": "TX_south",
    "san antonio": "TX_central", "austin": "TX_central", "waco": "TX_central", "dallas": "TX_north",
    "fort worth": "TX_north", "wichita falls": "TX_north", "amarillo": "TX_panhandle", "lubbock": "TX_panhandle",
    "dalhart": "TX_panhandle", "el paso": "TX_west", "odessa": "TX_west", "midland": "TX_west", "van horn": "TX_west",
    "longview": "TX_east", "tyler": "TX_east", "lufkin": "TX_east",
    "denver": "CO_east_plains", "colorado springs": "CO_east_plains", "pueblo": "CO_east_plains",
    "fort collins": "CO_east_plains", "lamar": "CO_east_plains", "grand junction": "CO_west_valleys",
    "montrose": "CO_west_valleys", "durango": "CO_west_valleys", "glenwood springs": "CO_mountains",
    "leadville": "CO_mountains", "steamboat springs": "CO_mountains",
    "seattle": "WA_west", "tacoma": "WA_west", "olympia": "WA_west", "bellingham": "WA_west", "everett": "WA_west",
    "aberdeen": "WA_west", "vancouver": "WA_west", "spokane": "WA_east", "yakima": "WA_east", "kennewick": "WA_east",
    "wenatchee": "WA_east", "pasco": "WA_east", "richland": "WA_east", "colville": "WA_east",
    "portland": "OR_willamette", "salem": "OR_willamette", "eugene": "OR_willamette", "medford": "OR_willamette",
    "coos bay": "OR_coast", "newport": "OR_coast", "astoria": "OR_coast", "bend": "OR_east", "klamath falls": "OR_east",
    "burns": "OR_east", "ontario": "OR_east", "pendleton": "OR_east", "the dalles": "OR_east", "lakeview": "OR_east",
    "phoenix": "AZ_low_desert", "yuma": "AZ_low_desert", "kingman": "AZ_low_desert", "tucson": "AZ_southeast",
    "sierra vista": "AZ_southeast", "nogales": "AZ_southeast", "flagstaff": "AZ_plateau", "page": "AZ_plateau",
    "show low": "AZ_plateau", "holbrook": "AZ_plateau",
    "las vegas": "NV_south", "pioche": "NV_south", "tonopah": "NV_south", "reno": "NV_west", "carson city": "NV_west",
    "winnemucca": "NV_northeast", "elko": "NV_northeast", "ely": "NV_northeast", "jackpot": "NV_northeast",
    "albuquerque": "NM_central_valleys", "socorro": "NM_central_valleys", "santa fe": "NM_north_highlands",
    "farmington": "NM_north_highlands", "gallup": "NM_north_highlands", "raton": "NM_north_highlands",
    "roswell": "NM_east_plains", "clovis": "NM_east_plains", "tucumcari": "NM_east_plains", "hobbs": "NM_east_plains",
    "carlsbad": "NM_east_plains", "las cruces": "NM_south_desert", "alamogordo": "NM_south_desert",
    "salt lake city": "UT_wasatch_valleys", "ogden": "UT_wasatch_valleys", "provo": "UT_wasatch_valleys",
    "logan": "UT_wasatch_valleys", "price": "UT_wasatch_valleys", "vernal": "UT_wasatch_valleys",
    "st. george": "UT_south_desert", "st george": "UT_south_desert", "cedar city": "UT_south_desert",
    "moab": "UT_south_desert", "boise": "ID_south", "twin falls": "ID_south", "pocatello": "ID_south",
    "idaho falls": "ID_south", "lewiston": "ID_north", "coeur d'alene": "ID_north", "sandpoint": "ID_north",
    "mccall": "ID_mountains", "salmon": "ID_mountains", "ketchum": "ID_mountains",
    "cheyenne": "WY_south_high_plains", "laramie": "WY_south_high_plains", "rawlins": "WY_south_high_plains",
    "rock springs": "WY_south_high_plains", "evanston": "WY_south_high_plains", "sheridan": "WY_north_basins",
    "casper": "WY_north_basins", "gillette": "WY_north_basins", "cody": "WY_north_basins", "worland": "WY_north_basins",
    "jackson": "WY_mountains", "great falls": "MT_northcentral", "havre": "MT_northcentral", "helena": "MT_northcentral",
    "missoula": "MT_west", "kalispell": "MT_west", "butte": "MT_mountains", "bozeman": "MT_mountains",
    "billings": "MT_east", "miles city": "MT_east", "glasgow": "MT_east", "glendive": "MT_east",
}


def _norm_city(name: str | None) -> str:
    return " ".join((name or "").lower().replace("-", " ").split())


@dataclass
class Event:
    kind: str          # rain / storm / snow / fog / drizzle / mist
    start: float       # hour of the day (0-24)
    end: float         # 0.73.15: may pass 24 - the event goes on after midnight (the next day reads it)
    heavy: bool = False
    level: str = ""    # rain / snow: light / moderate / heavy; fog: light / dense


@dataclass
class Day:
    zone: str
    day: date
    sky: str                      # clear / partly / cloudy / rain / storm / snow  (what the icon shows)
    wet: bool
    heavy: bool
    fog: bool
    high_c: float
    low_c: float
    events: list[Event] = field(default_factory=list)


def _u(*parts) -> float:
    """A stable random number in [0, 1) for these parts (the same every run, on every PC)."""
    h = hashlib.sha256("|".join(str(p) for p in parts).encode()).digest()
    return int.from_bytes(h[:8], "big") / 2 ** 64


def _uniform(lo, hi, *parts) -> float:
    return lo + (hi - lo) * _u(*parts)


def _normal(sd, *parts) -> float:
    a, b = max(1e-12, _u(*parts, "n1")), _u(*parts, "n2")
    return sd * math.sqrt(-2 * math.log(a)) * math.cos(2 * math.pi * b)


class Climate:
    def __init__(self, data: dict | None = None, path: Path = DATA / "climate.json"):
        self.data = data if data is not None else json.loads(Path(path).read_text(encoding="utf-8"))
        self.zones: dict = self.data["zones"]
        self.by_state: dict[tuple[str, str], list[str]] = {}
        for zid, z in self.zones.items():
            self.by_state.setdefault((z["country"], z["state"]), []).append(zid)
        self.city_zone = dict(CITY_ZONE)
        self.city_zone_state: dict[tuple[str, str, str], str] = {}   # (country, state, city) -> zone
        extra = DATA / "city_zones.json"
        if data is None and extra.is_file():
            try:
                self.load_city_zones(json.loads(extra.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                pass

    def load_city_zones(self, mapping: dict) -> int:
        """: {"US/OR/Portland": "OR_willamette", "CA/BC/Kamloops": "BC_south_interior", ...}. A zone that is
        not one of that state's zones is ignored (never a zone from another state). Returns how many were taken."""
        n = 0
        for key, zone in (mapping or {}).items():
            parts = str(key).split("/", 2)
            if len(parts) != 3 or zone not in self.zones:
                continue
            country, state, city = parts[0].upper(), parts[1].upper(), _norm_city(parts[2])
            z = self.zones[zone]
            if (z["country"], z["state"]) != (country, state):
                continue
            self.city_zone_state[(country, state, city)] = zone
            n += 1
        return n

    def zone_for(self, country_token: str | None, city: str | None = None) -> str | None:
        """The climate zone of the game's country token (+ the nearest city). None outside the data (e.g. Mexico)."""
        tok = (country_token or "").lower()
        key = None
        if tok in US:
            key = ("US", US[tok])
        elif tok in CANADA or (tok.startswith("k") and tok[1:] in CANADA):
            key = ("CA", CANADA.get(tok) or CANADA[tok[1:]])
        if key is None or key not in self.by_state:
            return None
        zones = self.by_state[key]
        if len(zones) == 1:
            return zones[0]
        c = _norm_city(city)
        if c:
            z = self.city_zone_state.get((key[0], key[1], c)) or self.city_zone.get(c)
            if z in zones:
                return z
            for zid in zones:                                  # the station's own city
                st = _norm_city(self.zones[zid].get("station"))
                if st.startswith(c + " ") or st == c:
                    return zid
        return MAIN_ZONE.get(key[1], zones[0])

    def month(self, zone: str, m: int) -> list[float]:
        return self.zones[zone]["months"][m - 1]

    def temps(self, zone: str, d: date) -> tuple[float, float]:
        """Mean high / low for the day, blended between the months' mid-points (no step on the 1st)."""
        mid = date(d.year, d.month, 15)
        other = (mid + timedelta(days=31 if d >= mid else -31))
        a, b = self.month(zone, d.month), self.month(zone, other.month)
        w = min(1.0, abs((d - mid).days) / 30.0) * 0.5
        return (a[I["high_c"]] * (1 - w) + b[I["high_c"]] * w, a[I["low_c"]] * (1 - w) + b[I["low_c"]] * w)


class Hourly:
    """0.73.15 (data/weather_hourly.json): how the weather of a day is laid over its hours, per region and
    month - when each kind starts (24 weights), how long it lasts, how strong / dense, the temperature curve. E data:
    an estimated timing model on the  normals (the daily truth stays 's)."""

    def __init__(self, path: Path = DATA / "weather_hourly.json"):
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        self.zone_region: dict = d["zone_to_region"]
        self.regions: dict = d["regions"]

    def row(self, zone: str, month: int) -> dict | None:
        rid = self.zone_region.get(zone)
        return self.regions[rid][month - 1] if rid in self.regions else None


def _pick(weights, u: float) -> int:
    tot = sum(weights) or 1.0
    acc = 0.0
    for i, w in enumerate(weights):
        acc += w / tot
        if u < acc:
            return i
    return len(weights) - 1


class WeatherModel:
    """The weather truth. ``seed``: per profile, so two players do not share a sky."""

    def __init__(self, climate: Climate | None = None, seed: str = "trucker-life", hourly=None):
        self.climate = climate or Climate()
        self.seed = seed
        self.hourly = None                                     # 0.73.15: the hours of the day
        if isinstance(hourly, Hourly):
            self.hourly = hourly
        elif hourly is None and climate is None and (DATA / "weather_hourly.json").is_file():
            try:
                self.hourly = Hourly()
            except (OSError, ValueError, KeyError):
                self.hourly = None
        self._wet: dict[tuple[str, int], bool] = {}            # (zone, ordinal day) -> wet, once decided

    # -- wet / dry chain -----------------------------------------------------------------------------------------
    def _p(self, zone: str, d: date) -> tuple[float, float]:
        row = self.climate.month(zone, d.month)
        return max(0.0, min(1.0, row[I["wet"]] / 100)), row[I["rho"]]

    def wet(self, zone: str, d: date) -> bool:
        key = (zone, d.toordinal())
        if key in self._wet:
            return self._wet[key]
        start = d - timedelta(days=30)                         # far enough back: coupled chains agree by then
        prev = None
        for k in range(31):
            day = start + timedelta(days=k)
            kk = (zone, day.toordinal())
            if kk in self._wet:
                prev = self._wet[kk]
                continue
            p, rho = self._p(zone, day)
            chance = (rho + (1 - rho) * p) if prev else ((1 - rho) * p if prev is not None else p)
            prev = _u(self.seed, zone, day.toordinal(), "wet") < chance
            if k >= 8 or day == d:                             # the first days only warm the chain up
                self._wet[kk] = prev
        return self._wet[key]

    # -- the day -------------------------------------------------------------------------------------------------
    def day(self, zone: str, d: date) -> Day:
        row = self.climate.month(zone, d.month)
        fam = self.climate.zones[zone].get("family", "continental")
        s, o = self.seed, d.toordinal()
        hi, lo = self.climate.temps(zone, d)
        anomaly = _normal(2.5, s, zone, o, "temp")
        wet = self.wet(zone, d)
        p = max(1e-6, row[I["wet"]] / 100)
        snow, thunder, heavy_p = row[I["snow"]] / 100, row[I["thunder"]] / 100, row[I["heavy"]] / 100
        sky, heavy = "clear", False
        high = hi + anomaly - (2.0 if wet else 0.0)
        low = lo + anomaly * 0.7
        if wet:
            heavy = _u(s, zone, o, "heavy") < min(1.0, heavy_p / p)
            if _u(s, zone, o, "snow") < min(1.0, snow / p):
                sky = "snow"
            elif _u(s, zone, o, "storm") < min(1.0, thunder / max(1e-6, p - snow)):
                sky = "storm"
            else:
                sky = "rain"
            if sky == "snow" and low > 2.0:                     # the air decides: too warm to snow
                sky = "rain"
            elif sky in ("rain", "storm") and high < -3.0:      # too cold to rain
                sky = "snow"
        else:
            clear = row[I["clear"]]
            cloudy = max(0.0, row[I["cloudy"]] - row[I["wet"]] * 0.6)   # overcast days are partly the wet ones
            partly = max(0.0, 100 - row[I["clear"]] - row[I["cloudy"]])
            r = _u(s, zone, o, "sky") * (clear + cloudy + partly or 1)
            sky = "clear" if r < clear else ("partly" if r < clear + partly else "cloudy")
        fog = _u(s, zone, o, "fog") < row[I["fog"]] / 100
        events = self._events(zone, fam, d, sky, heavy, fog)
        return Day(zone, d, sky, wet, heavy, fog, round(high, 1), round(min(low, high - 2), 1), events)

    def _events(self, zone, fam, d, sky, heavy, fog) -> list[Event]:
        row = self.hourly.row(zone, d.month) if self.hourly else None
        if row is not None:
            return self._events_hourly(zone, row, d, sky, heavy, fog)
        return self._events_old(zone, fam, d, sky, heavy, fog)

    def _when(self, ev: dict, *parts) -> tuple[float, float]:
        """(start hour, duration) from a kind's start weights and duration weights."""
        h = _pick(ev["on"], _u(*parts, "on"))
        start = h + _u(*parts, "min")
        k = _pick([w for _, w in ev["dur"]], _u(*parts, "dur"))
        base = ev["dur"][k][0]
        return start, max(0.5, base * _uniform(0.75, 1.25, *parts, "durj"))

    @staticmethod
    def _level(shares, u: float, heavy_day: bool) -> str:
        if heavy_day:                                          # a heavy-rain day: its main event is not light
            return "heavy" if u < 0.5 else "moderate"
        return ("light", "moderate", "heavy")[_pick(shares, u)]

    def _events_hourly(self, zone, row, d, sky, heavy, fog) -> list[Event]:
        """0.73.15: the daily truth (wet / sky / heavy / fog decided as before) laid over the hours by the region's
        pattern - fog at dawn burning off, afternoon mountain storms, night plains storms, drizzle in the PNW. Lightning
        exists only inside a storm event, and storm days come only as often as the region / month has thunder."""
        s, o = self.seed, d.toordinal()
        ev: list[Event] = []
        if sky == "storm":
            start, dur = self._when(row["thunder"], s, zone, o, "thunder")
            ev.append(Event("storm", start, start + dur, heavy, "heavy"))
            tail = _uniform(0.5, 2.5, s, zone, o, "tail")         # the rain that trails the storm
            ev.append(Event("rain", start + dur, start + dur + tail, False, "moderate"))
        elif sky == "rain":
            r = row["rain"]
            drizzle = not heavy and _u(s, zone, o, "drizzle") < row["drizzle"]["wet_share"]
            k = row["drizzle"] if drizzle else r
            start, dur = self._when(k, s, zone, o, "rain")
            lvl = "light" if drizzle else self._level(r["cls"], _u(s, zone, o, "lvl"), heavy)
            ev.append(Event("drizzle" if drizzle else "rain", start, start + dur, heavy, lvl))
        elif sky == "snow":
            sn = row["snow"]
            start, dur = self._when(sn, s, zone, o, "snow")
            ev.append(Event("snow", start, start + dur, heavy, self._level(sn["cls"], _u(s, zone, o, "lvl"), heavy)))
        if fog:
            f = row["fog"]
            start, dur = self._when(f, s, zone, o, "fog")
            end = start + dur
            radiation = str(f.get("type") or "").startswith(("radiation", "valley"))
            if radiation and _u(s, zone, o, "keep") >= f.get("keep", 0):   # burns off after sunrise
                lo, hi = (f.get("burn") or [1, 4])[:2]
                burn = f.get("sunrise", 6.5) + _uniform(lo, hi, s, zone, o, "burn")
                if start < burn < end:
                    end = burn
            if end > start:
                lvl = "dense" if _u(s, zone, o, "dense") < f.get("dense", 0.25) else "light"
                ev.append(Event("fog", start, end, False, lvl))
        elif _u(s, zone, o, "mist") < row["mist"]["p"]:
            start, dur = self._when(row["mist"], s, zone, o, "mist")
            ev.append(Event("mist", start, start + dur, False, "light"))
        return ev

    def _events_old(self, zone, fam, d, sky, heavy, fog) -> list[Event]:
        s, o, m = self.seed, d.toordinal(), d.month
        ev = []
        if sky == "storm":
            start = self._storm_start(fam, m, s, zone, o)
            ev.append(Event("storm", start, min(24.0, start + _uniform(0.5, 3.0, s, zone, o, "dur")), heavy))
        elif sky == "rain":
            frontal = _u(s, zone, o, "frontal") < (0.7 if fam in ("marine", "marine_cold", "mountain_wet", "coast_ca",
                                                                   "lake") else 0.45)
            dur = _uniform(6, 18, s, zone, o, "dur") if frontal else _uniform(0.5, 3.0, s, zone, o, "dur")
            start = _uniform(0, 24 - min(dur, 23.5), s, zone, o, "start")
            ev.append(Event("rain", start, min(24.0, start + dur), heavy))
        elif sky == "snow":
            dur = _uniform(12, 24, s, zone, o, "dur") if fam == "lake" and m in (11, 12, 1, 2, 3) \
                else _uniform(6, 24, s, zone, o, "dur")
            start = _uniform(0, 24 - min(dur, 23.5), s, zone, o, "start")
            ev.append(Event("snow", start, min(24.0, start + dur), heavy))
        if fog:
            if _u(s, zone, o, "fogwhen") < 0.8:
                start = _uniform(0, 8, s, zone, o, "fogstart")
            else:
                start = _uniform(8, 24, s, zone, o, "fogstart")
            dur = _uniform(2, 6, s, zone, o, "fogdur")
            if fam == "valley_ca" and m in (11, 12, 1, 2) and _u(s, zone, o, "tule") < 0.25:
                dur = 24 - start                             # a tule fog that lasts all day
            ev.append(Event("fog", start, min(24.0, start + dur)))
        return ev

    @staticmethod
    def _storm_start(fam, m, *parts) -> float:
        r = _u(*parts, "stormwhen")
        if (fam in ("mountain", "mountain_monsoon", "mountain_wet") and 5 <= m <= 9) or \
                (fam in ("monsoon", "desert") and 7 <= m <= 9):
            return _uniform(13, 20, *parts, "sh") if r < 0.7 else _uniform(0, 24, *parts, "sh")
        if fam in ("prairie", "continental") and 5 <= m <= 8:
            if r < 0.5:
                return _uniform(15, 21, *parts, "sh")
            if r < 0.85:
                return (21 + _uniform(0, 7, *parts, "sh")) % 24
            return _uniform(0, 24, *parts, "sh")
        if fam == "florida" and 6 <= m <= 9:
            return _uniform(13, 20, *parts, "sh") if r < 0.75 else _uniform(0, 24, *parts, "sh")
        return _uniform(0, 24, *parts, "sh")

    # -- what it is like now ---------------------------------------------------------------------------------------
    def at(self, zone: str, d: date, hour: float) -> dict:
        """The weather at an hour: what is falling, fog, temperature, and the game's bad-weather intensity (0-1)."""
        day = self.day(zone, d)
        now = [e for e in day.events if e.start <= hour < e.end]
        if self.hourly:                                        # 0.73.15: yesterday's events still going after midnight
            prev = self.day(zone, d - timedelta(days=1))
            now += [e for e in prev.events if e.start <= hour + 24 < e.end]
        order = {"storm": 0, "snow": 1, "rain": 2, "drizzle": 3}
        falling = min((e for e in now if e.kind in order), key=lambda e: order[e.kind], default=None)
        fog_ev = next((e for e in now if e.kind == "fog"), None)
        mist = any(e.kind == "mist" for e in now)
        h = hour % 24
        row = self.hourly.row(zone, d.month) if self.hourly else None
        if row is not None:                                    # the region's curve, flatter on a grey / wet day
            t = row["temp"]
            c0, c1 = t["curve"][int(h) % 24], t["curve"][(int(h) + 1) % 24]
            f = c0 + (c1 - c0) * (h - int(h))
            if falling and falling.kind == "snow":
                kind = "snow"
            elif falling:
                kind = "rain"
            elif fog_ev and fog_ev.end - fog_ev.start >= 10:
                kind = "fog_persistent"
            else:
                kind = {"clear": "clear", "partly": "partly"}.get(day.sky, "overcast")
            # : divide by the mean factor (~0.75) so the long-run range keeps the normals
            a = min(1.25, t["amp"].get(kind, 1.0) / 0.75)
            temp = (day.high_c + day.low_c) / 2 + (day.high_c - day.low_c) * a * (f - 0.5)
        else:                                                  # low at 6:00, high at 15:00, cosine in between
            if 6 <= h <= 15:
                f = (1 - math.cos(math.pi * (h - 6) / 9)) / 2
            else:
                f = (1 + math.cos(math.pi * ((h - 15) % 24) / 15)) / 2
            temp = day.low_c + (day.high_c - day.low_c) * f
        intensity = 0.0
        if falling:
            lvl = falling.level or ("heavy" if falling.heavy else "moderate")
            intensity = {"storm": 1.0, "snow": 0.75, "rain": 0.6, "drizzle": 0.15}[falling.kind] * \
                {"light": 0.6, "moderate": 0.85, "heavy": 1.0}.get(lvl, 0.85)
        return {"zone": zone, "sky": falling.kind if falling else day.sky if day.sky not in ("rain", "storm", "snow")
                else "cloudy", "falling": falling.kind if falling else None, "heavy": bool(falling and falling.heavy),
                "level": falling.level if falling else "", "thunder": bool(falling and falling.kind == "storm"),
                "fog": bool(fog_ev), "fog_level": fog_ev.level if fog_ev else "", "mist": mist and not fog_ev,
                "temp_c": round(temp, 1), "bad": bool(falling), "intensity": round(intensity, 2)}

    def ahead(self, zone: str, d: date, hour: float, hours: float = 6.0) -> list[tuple[date, Event]]:
        """Real weather events that start within ``hours`` from now (for the CB: only what will really come)."""
        out = []
        for k in (0, 1):
            day = d + timedelta(days=k)
            for e in self.day(zone, day).events:
                t = e.start + 24 * k
                if hour < t <= hour + hours:
                    out.append((day, e))
        return out

    # -- forecast ----------------------------------------------------------------------------------------------------
    @staticmethod
    def _skill(lead: int) -> tuple[float, float]:
        """(chance the icon is right, temperature error sd) for a lead time in days ( E: 95/90/75 %)."""
        right = {0: 0.98, 1: 0.95, 2: 0.925, 3: 0.90}.get(lead, max(0.6, 0.90 - (lead - 3) * 0.0375))
        sd = {0: 1.0, 1: 1.5, 2: 2.0, 3: 2.5}.get(lead, min(5.0, 2.5 + (lead - 3) * 0.375))
        return right, sd

    def forecast(self, zone: str, issued: date, days: int = 7) -> list[dict]:
        """What the phone shows on day ``issued``: one card per day (icon, high / low, chance of precipitation)."""
        out = []
        for lead in range(days):
            d = issued + timedelta(days=lead)
            truth = self.day(zone, d)
            right, sd = self._skill(lead)
            parts = (self.seed, zone, issued.toordinal(), lead)
            icon = truth.sky
            if _u(*parts, "right") >= right:                       # the forecast is wrong this time
                icon = self._other_icon(zone, d, truth.sky, parts)
            wet_icon = icon in ("rain", "storm", "snow")
            pop = int(round(_uniform(55, 90, *parts, "pop") if wet_icon else _uniform(0, 25, *parts, "pop")))
            if wet_icon and truth.heavy and icon == truth.sky:
                pop = max(pop, 80)
            out.append({"day": d.isoformat(), "icon": icon, "fog": truth.fog and _u(*parts, "fogf") < right,
                        "high_c": round(truth.high_c + _normal(sd, *parts, "hi")),
                        "low_c": round(truth.low_c + _normal(sd, *parts, "lo")), "pop": pop})
        return out

    def _other_icon(self, zone, d, truth_sky, parts) -> str:
        row = self.climate.month(zone, d.month)
        wet_truth = truth_sky in ("rain", "storm", "snow")
        if wet_truth:                                     # missed the rain: a cloudy day instead
            return "cloudy" if _u(*parts, "alt") < 0.7 else "partly"
        if _u(*parts, "alt") < 0.5:                       # rain that did not come
            return "snow" if row[I["low_c"]] < -1 and _u(*parts, "alt2") < 0.6 else "rain"
        return {"clear": "partly", "partly": "cloudy", "cloudy": "partly"}.get(truth_sky, "cloudy")

    # -- persistence -------------------------------------------------------------------------------------------------
    def to_dict(self) -> dict:
        return {"seed": self.seed, "wet": {f"{z}|{o}": int(v) for (z, o), v in self._wet.items()}}

    def load(self, data: dict | None) -> None:
        if not data or data.get("seed") != self.seed:
            return
        for k, v in (data.get("wet") or {}).items():
            z, _, o = k.rpartition("|")
            if z in self.climate.zones and o.isdigit():
                self._wet[(z, int(o))] = bool(v)
