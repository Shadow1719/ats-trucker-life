"""0.59: where a game city is in the real world (for the live weather and the radar map).

1. data/city_coords.json - 1,013 game cities with GeoNames coordinates (checked rows);
2. a cache in the app's data folder of what was looked up before;
3. 0.74.25.26: no web geocoder any more (Open-Meteo's is non-commercial only - ). A city not in the list
   (a map mod's) stays unknown here; the live weather then uses the truck's place from the map calibration
   (live_ui: truck_ll). A game city with no real twin stays unknown (None) - the app never invents a place.
"""
from __future__ import annotations

import json
import threading
import unicodedata
import urllib.request
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
UA = "ATS-Trucker-Life (companion app)"

US = {"AL": "Alabama", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado", "CT": "Connecticut",
      "DE": "Delaware", "FL": "Florida", "GA": "Georgia", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa",
      "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts",
      "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska",
      "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
      "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
      "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
      "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
      "AK": "Alaska"}
CA = {"AB": "Alberta", "BC": "British Columbia", "MB": "Manitoba", "NB": "New Brunswick", "NL": "Newfoundland and Labrador",
      "NS": "Nova Scotia", "ON": "Ontario", "PE": "Prince Edward Island", "QC": "Quebec", "SK": "Saskatchewan",
      "YT": "Yukon", "NT": "Northwest Territories"}


def norm(s: str | None) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(s.replace("-", " ").replace(".", " ").replace("'", "").split())


def state_code(token: str | None) -> tuple[str, str] | None:
    """A game state token ("wyoming", "kbritish_columbia") or a code ("WY") -> (country, code)."""
    if not token:
        return None
    t = str(token).strip()
    if t.upper() in US:
        return "US", t.upper()
    if t.upper() in CA:
        return "CA", t.upper()
    from .weather import CANADA
    from .weather import US as WUS
    low = t.lower()
    if low in WUS:
        return "US", WUS[low]
    if low in CANADA or (low.startswith("k") and low[1:] in CANADA):
        return "CA", CANADA.get(low) or CANADA[low[1:]]
    return None


def split_place(text: str | None) -> tuple[str, str | None]:
    """'Rock Springs, WY' -> ('Rock Springs', 'WY'); 'Cheyenne' -> ('Cheyenne', None)."""
    t = str(text or "").strip()
    if "," in t:
        city, st = t.rsplit(",", 1)
        return city.strip(), st.strip() or None
    return t, None


class Places:
    def __init__(self, cache_path: Path | None = None, fetch=None):
        self.cache_path = Path(cache_path) if cache_path else None
        self.fetch = fetch or self._http
        self.lock = threading.Lock()
        self.known: dict[str, list] = {}
        try:
            for k, v in json.loads((DATA / "city_coords.json").read_text(encoding="utf-8")).items():
                c, s, name = k.split("/", 2)
                self.known[f"{c}/{s}/{norm(name)}"] = v
        except (OSError, ValueError):
            pass
        self.cache: dict[str, list | None] = {}
        if self.cache_path and self.cache_path.is_file():
            try:
                self.cache = json.loads(self.cache_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self.cache = {}

    @staticmethod
    def _http(url: str) -> dict:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode("utf-8"))

    def lookup(self, city: str | None, state: str | None, online: bool = True) -> list | None:
        """[lat, lon] of a game city in a state, or None. Never raises; a failed web lookup is retried later."""
        sc = state_code(state)
        if not city or sc is None:
            return None
        country, code = sc
        key = f"{country}/{code}/{norm(city)}"
        if key in self.known:
            return self.known[key]
        with self.lock:
            if key in self.cache:
                return self.cache[key]
        return None
