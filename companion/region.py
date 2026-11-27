"""Where the player is: nearest city (core 0.5.2+) -> state/province -> region, for the CB.

Tags it gives: the region (canada, texas, california, pacific_northwest, rockies, southwest, plains, midwest,
south, northeast, alaska), in_city / remote (distance to the nearest city), border_crossing / country_crossing
for a few minutes after the state / country changes, weekday / weekend (game day 0 is a Monday).
City -> state comes from the game's own city definitions (cabin_catalog.json "cities", mods included).
"""
from __future__ import annotations

import time
import unicodedata

# state / province tokens of ATS and the big map mods -> region
REGION_OF = {
    "texas": "texas", "california": "california",
    "washington": "pacific_northwest", "oregon": "pacific_northwest", "idaho": "pacific_northwest",
    "montana": "rockies", "wyoming": "rockies", "colorado": "rockies", "utah": "rockies",
    "arizona": "southwest", "new_mexico": "southwest", "nevada": "southwest",
    "kansas": "plains", "nebraska": "plains", "oklahoma": "plains", "south_dakota": "plains", "north_dakota": "plains",
    "sdakota": "plains", "ndakota": "plains",
    "iowa": "midwest", "missouri": "midwest", "illinois": "midwest", "minnesota": "midwest", "wisconsin": "midwest",
    "michigan": "midwest", "indiana": "midwest", "ohio": "midwest",
    "louisiana": "south", "arkansas": "south", "mississippi": "south", "alabama": "south", "tennessee": "south",
    "georgia": "south", "florida": "south", "ncarolina": "south", "scarolina": "south", "north_carolina": "south",
    "south_carolina": "south", "virginia": "south", "kentucky": "south", "west_virginia": "south", "wvirginia": "south",
    "pennsylvania": "northeast", "new_york": "northeast", "newyork": "northeast", "new_jersey": "northeast",
    "maryland": "northeast", "delaware": "northeast", "connecticut": "northeast", "massachusetts": "northeast",
    "vermont": "northeast", "new_hampshire": "northeast", "maine": "northeast", "rhode_island": "northeast",
    "alaska": "alaska", "kalaska": "alaska",
}
CANADA = {"quebec", "ontario", "alberta", "manitoba", "saskatchewan", "britcolumb", "britishcolumbia", "nova_scotia",
          "newbrunsw", "new_brunswick", "novascoti", "pei", "newfoundland", "yukon", "nwt", "nunavut",
          "kquebec", "kontario", "kalberta", "kmanitoba", "ksaskatche", "kbritcolum", "knovascoti", "knewbrunsw",
          "kpei", "knewfound", "kyukon"}
IN_CITY_M = 1500        # game metres to the nearest city centre
REMOTE_M = 20000
CROSSING_SECONDS = 180


def _norm(name: str) -> str:
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    return "".join(ch for ch in s if ch.isalnum())


def region_of(state: str | None) -> str | None:
    if not state:
        return None
    s = state.lower()
    if s in CANADA or (s.startswith("k") and s[1:] in CANADA):
        return "canada"
    return REGION_OF.get(s) or REGION_OF.get(s.lstrip("k"))


class Whereabouts:
    def __init__(self, cities: dict | None = None):
        self.by_name: dict[str, str] = {}
        for token, c in (cities or {}).items():
            country = (c or {}).get("country")
            if country:
                self.by_name.setdefault(_norm(c.get("name") or token), country)
                self.by_name.setdefault(_norm(token), country)
        self.state: str | None = None
        self.region: str | None = None
        self.crossed_at: float | None = None
        self.country_crossed_at: float | None = None

    def update(self, city: str | None, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        state = self.by_name.get(_norm(city)) if city else None
        if not state:
            return
        region = region_of(state)
        if self.state is not None and state != self.state:
            self.crossed_at = now
            if (self.region == "canada") != (region == "canada"):
                self.country_crossed_at = now
        self.state, self.region = state, region

    def tags(self, d: dict, now: float | None = None) -> set[str]:
        now = time.monotonic() if now is None else now
        out = set()
        if self.region:
            out.add(self.region)
        dist = d.get("world.city_dist")
        if isinstance(dist, (int, float)) and dist >= 0:
            out.add("in_city" if dist < IN_CITY_M else "remote" if dist > REMOTE_M else "")
        if self.crossed_at is not None and now - self.crossed_at < CROSSING_SECONDS:
            out.add("border_crossing")
        if self.country_crossed_at is not None and now - self.country_crossed_at < CROSSING_SECONDS:
            out.add("country_crossing")
        gt = d.get("game.time")
        if isinstance(gt, (int, float)) and gt > 0:
            out.add("weekend" if int(gt) // 1440 % 7 >= 5 else "weekday")
        out.discard("")
        return out
