"""0.56: waiting like a real driver - loading / unloading time, dock hours, days without loads, long fuel stops.

Numbers:  (docs/gpt/responses/_waits_dock_hours_response.md). The dwell bins and opening hours are
marked E there (estimates anchored on ATRI 2024: 39.3 % of stops over 2 h); HOS and detention conventions are real.
Pure logic: the app turns the answers into SKIP commands (game clock forward, single player only) and log lines.

* dwell     time at the shipper / receiver from the gate to leaving, one bin per visit (<1, 1-2, 2-4, 4-8, >8 h)
* hours     the receiving gate's hours per facility type (24 h DCs, day-shift plants, port shifts, closed weekends)
* deadline  a wait at pickup never makes the load late: wait <= time left - GPS time - breaks - 30 min buffer
* no load   a day without a load worth taking: Mon-Thu 5 %, Fri 10 %, Sat-Sun 25 %, then 12-24 h
* fuel      30 % of fuel stops become 0.5-1.5 h (meal, shower); otherwise 10-20 min
* detention after 2 h free at an on-time live visit: $28/h company driver, $50/h owner-operator (contract, not random)

Presets: Real = the table; Medium = dwell x0.65, chances x0.7; Easy = dwell x0.35, chances x0.4. Opening
hours, legal rest and pay thresholds never scale (the maintainer's rule: what is fixed in real life stays fixed).
Every draw is stable per job and stop (a reload does not reroll the dock).
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass

BINS_H = ((0.25, 1.0), (1.0, 2.0), (2.0, 4.0), (4.0, 8.0), (8.0, 12.0))
DROP_FIRST_BIN = (0.17, 1.0)
DWELL = {   # % per bin: <1, 1-2, 2-4, 4-8, >8 h
    "grocery_dc": (10, 34, 35, 17, 4), "retail_dc": (20, 40, 28, 10, 2), "manufacturing": (25, 40, 25, 8, 2),
    "port": (25, 35, 27, 11, 2), "rail_yard": (40, 35, 18, 6, 1), "farm": (35, 35, 20, 8, 2),
    "construction": (40, 35, 18, 6, 1), "lumber": (25, 40, 25, 8, 2), "fuel_terminal": (20, 45, 25, 8, 2),
    "chemical": (20, 45, 25, 8, 2), "drop_hook": (75, 20, 4, 1, 0),
}
H24 = ((0, 1440),)
# receiving gate hours, minutes of the day; an end past 1440 runs into the next day. (weekday, saturday, sunday)
HOURS = {
    "grocery_dc": (H24, H24, H24), "retail_dc": (((360, 1320),), ((360, 840),), ()),
    "manufacturing": (((420, 1020),), (), ()), "port": (((480, 1020), (1080, 1560)), (), ()),
    "rail_yard": (H24, H24, H24), "farm": (((420, 1020),), ((420, 720),), ()),
    "construction": (((420, 960),), (), ()), "lumber": (((360, 960),), (), ()),
    "fuel_terminal": (H24, H24, H24), "chemical": (((420, 1020),), (), ()), "drop_hook": (H24, H24, H24),
}
PRESETS = {"real": (1.0, 1.0), "medium": (0.65, 0.7), "easy": (0.35, 0.4)}     # (dwell x, chances x)
NO_LOAD = (5, 5, 5, 5, 10, 25, 25)            # % by game weekday, Monday first
NO_LOAD_H = (12.0, 24.0)
FUEL_LONG = 30                                 # % of fuel stops that turn into a meal / shower
FUEL_LONG_H, FUEL_SHORT_H = (0.5, 1.5), (0.17, 0.33)
BUFFER_MIN = 30
DETENTION_FREE_H = 2.0
DETENTION_RATE = {"company": 28.0, "owner": 50.0}

# cargo / company words -> facility (the probe gives cargo ids today; company ids when it exports them)
FACILITY_WORDS = (
    ("port", ("port", "container", "harbor", "harbour", "dock_")),
    ("rail_yard", ("rail", "intermodal")),
    ("fuel_terminal", ("fuel", "diesel", "gasoline", "petrol", "oil", "propane", "lpg", "kerosene")),
    ("chemical", ("chem", "acid", "chlorine", "ammonia", "fertil", "hazard", "explosive")),
    ("farm", ("grain", "corn", "wheat", "soy", "seed", "farm", "agri", "cattle", "livestock", "hay", "cotton",
              "elevator", "potato")),
    ("lumber", ("lumber", "log", "wood", "plank", "sawmill", "timber", "pallet")),
    ("construction", ("construct", "concrete", "cement", "gravel", "sand", "brick", "pipe", "steel_beam", "beam",
                      "rebar", "asphalt", "quarry", "aggregate")),
    ("grocery_dc", ("food", "frozen", "fruit", "vegetable", "meat", "dairy", "milk", "beverage", "drink", "grocer",
                    "bakery", "egg", "fish", "chicken", "reefer", "ice_cream")),
    ("retail_dc", ("retail", "store", "goods", "furniture", "electronic", "appliance", "clothes", "toys", "paper",
                   "boxes", "consumer")),
)


# 0.79.1 (the maintainer: "a big time skip for no reason" - 8 h 52 min, "loading at a port", a waste paper quick job FROM
# PORTLAND): "port" was found INSIDE the city's name. Now an id is cut into words and a word must BE the key word (or
# its plural); only these stems match the start of a word (chemicals, fertilizer, construction, groceries, agriculture).
STEMS = ("chem", "fertil", "construct", "grocer", "agri", "electronic", "vegetable", "appliance", "hazard", "wood")


def _word_hit(token: str, w: str) -> bool:
    return token in (w, w + "s", w + "es") or (w in STEMS and token.startswith(w))


def facility_of(*names: str | None) -> str:
    """The facility type from company / cargo ids (first match wins; never a city's name - the callers pass none); a
    plant when nothing says otherwise."""
    import re as _re
    for name in names:
        n = (name or "").lower()
        if not n:
            continue
        tokens = [t for t in _re.split(r"[^a-z]+", n) if t]
        joined = "_".join(tokens)
        for fac, words in FACILITY_WORDS:
            for w in words:
                if "_" in w.strip("_"):                        # two words ("steel_beam", "ice_cream")
                    if w.strip("_") in joined:
                        return fac
                elif any(_word_hit(t, w.strip("_")) for t in tokens):
                    return fac
    return "manufacturing"


def _u(*parts) -> float:
    h = hashlib.sha256("|".join(str(p) for p in parts).encode()).digest()
    return int.from_bytes(h[:8], "big") / 2 ** 64


def _preset(preset: str) -> tuple[float, float]:
    return PRESETS.get(preset, PRESETS["real"])


@dataclass
class Visit:
    facility: str
    wait_open_h: float        # until the gate opens (0 = open now)
    dwell_h: float            # loading / unloading, once in
    capped: bool              # cut short by the deadline (pickup)
    detention_h: float        # hours past the free time (pay, if the contract pays it)

    @property
    def total_h(self) -> float:
        return self.wait_open_h + self.dwell_h


def dwell_hours(facility: str, key: str, preset: str = "real") -> float:
    """One visit's loading / unloading time (h), stable for ``key`` (job + stop)."""
    bins = DWELL.get(facility, DWELL["manufacturing"])
    r, acc, idx = _u(key, "bin") * 100, 0.0, len(bins) - 1
    for i, pct in enumerate(bins):
        acc += pct
        if r < acc:
            idx = i
            break
    lo, hi = DROP_FIRST_BIN if facility == "drop_hook" and idx == 0 else BINS_H[idx]
    return round((lo + (hi - lo) * _u(key, "in")) * _preset(preset)[0], 2)


def _windows(facility: str, weekday: int):
    wd, sat, sun = HOURS.get(facility, HOURS["manufacturing"])
    return wd if weekday < 5 else sat if weekday == 5 else sun


def minutes_until_open(facility: str, game_time: float) -> float:
    """0 when the gate is open at ``game_time`` (game minutes, day 0 = Monday), else minutes until it opens."""
    day, minute = int(game_time // 1440), game_time % 1440
    # a window of yesterday that runs past midnight
    for s, e in _windows(facility, (day - 1) % 7):
        if e > 1440 and minute < e - 1440:
            return 0.0
    for ahead in range(0, 8):
        wins = _windows(facility, (day + ahead) % 7)
        for s, e in sorted(wins):
            if ahead == 0 and s <= minute < e:
                return 0.0
            start = ahead * 1440 + s
            if start >= minute:
                return start - minute
    return 0.0                                     # never opens in a week: do not wait forever


def latest_wait_h(job_left_min: float | None, gps_min: float | None, breaks_min: float = 0.0) -> float | None:
    """How long a pickup may take before the load would be late (h); None = unknown (no deadline data)."""
    if not isinstance(job_left_min, (int, float)) or not isinstance(gps_min, (int, float)):
        return None
    return max(0.0, (job_left_min - gps_min - breaks_min - BUFFER_MIN) / 60)


def visit(facility: str, key: str, game_time: float, preset: str = "real", pickup: bool = False,
          job_left_min: float | None = None, gps_min: float | None = None, breaks_min: float = 0.0) -> Visit:
    """Arriving at a shipper (pickup) or receiver: wait for the gate, then the dwell. A pickup never waits past the
    deadline (deadline >= wait + GPS + breaks + 30 min); at delivery the clock no longer matters."""
    wait_h = minutes_until_open(facility, game_time) / 60
    dwell = dwell_hours(facility, key, preset)
    capped = False
    if pickup:
        room = latest_wait_h(job_left_min, gps_min, breaks_min)
        if room is not None and wait_h + dwell > room:
            dwell, capped = max(0.0, room - wait_h), True
            wait_h = min(wait_h, room)
    det = max(0.0, dwell - DETENTION_FREE_H) if facility != "drop_hook" else 0.0
    return Visit(facility, round(wait_h, 2), round(dwell, 2), capped, round(det, 2))


def detention_pay(v: Visit, driver: str = "owner", rate: float | None = None) -> float:
    """Dollars for the hours past the free 2 h (only if the contract pays it: the caller decides)."""
    r = float(rate) if isinstance(rate, (int, float)) and rate > 0 else DETENTION_RATE.get(driver, DETENTION_RATE["owner"])
    return round(v.detention_h * r, 2)


def no_load_today(game_day: int, key: str, preset: str = "real", market_x: float = 1.0) -> float:
    """Hours without a load worth taking today (0 = loads are there). One draw per game day. ``market_x``: x0.5 at a
    freight hub, x2 where backhauls are scarce; capped at 60 %."""
    chance = min(60.0, NO_LOAD[game_day % 7] * market_x * _preset(preset)[1])
    if _u(key, game_day, "noload") * 100 >= chance:
        return 0.0
    lo, hi = NO_LOAD_H
    return round(lo + (hi - lo) * _u(key, game_day, "noload_h"), 2)


def fuel_stop_hours(key: str, preset: str = "real") -> tuple[bool, float]:
    """(long stop?, hours): 30 % of fuel stops turn into a meal / shower (0.5-1.5 h), else 10-20 min."""
    long_ = _u(key, "fuel") * 100 < FUEL_LONG * _preset(preset)[1]
    lo, hi = FUEL_LONG_H if long_ else FUEL_SHORT_H
    return long_, round(lo + (hi - lo) * _u(key, "fuel_h"), 2)
