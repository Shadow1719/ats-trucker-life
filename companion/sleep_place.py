"""0.74.17: where the driver sleeps - legal or not, in a bunk, a seat or a motel room (the maintainer 2026-10-27: "we sleep
LEGALLY only at dedicated parking with a sleeper, at a motel for money without one; the rest risks a fine and a knock").

US practice behind it (hours of service do not need a bunk: the 10-hour break can be taken in the seat; only the split
sleeper-berth rule needs one):
* truck stop, rest area, plain truck lot: legal overnight parking (rest areas: some states limit the stay, REST_LIMIT_H);
* motel: a room, paid (charged at check-in) - a bed, whatever the cab;
* a day cab anywhere else legal: sleeping in the seat - legal, but poor rest (condition.py's day-cab quality);
* the job's shipper / receiver lot: up to the guard (knock.py company_lot / closed_dock);
* a ramp, a shoulder, a city street: no parking - the knock module's road chance (police, often a ticket);
* anywhere else off the road (a dirt pull-out, a store lot): off_road, a smaller chance.

Full lots: the app cannot see the game's parked trucks (SPF lists traffic only: logged 2026-10-24, 0-11 "standing" at
full truck stops at night), so it never says a lot is full. The game shows it full, the player parks where he can, and
the app judges the spot he really took: inside the lot = legal, on a ramp / shoulder = road. That keeps "in-game full =
app full" true by construction (memory parking-full-paused).
"""
from __future__ import annotations

import hashlib

LOT_M = 150.0         # this close to a sleep spot's icon = on its lot (unless on a road)
ON_ROAD_M = 12.0      # a road centre line this close = on the road itself (a lane, a ramp)
SHOULDER_M = 25.0     # ... this close and not on a lot = a shoulder of a wide road
LEGAL = ("truck_stop", "rest_area", "parking", "motel")
SLEEPERS = ("small_sleeper", "big_sleeper")
# rest areas with a posted stay limit (hours in 24). Only the ones known for sure; the rest:  to complete.
# the stay a TRUCK may take at a state rest area, hours (official rules only; a state without a verified
# rule is left out = no claim). California 10 = the commercial-vehicle removal threshold (cars 8 in 24), Washington
# 11 = the 10 h break + 1 (RCW 47.38.020), Idaho 10 = interstates (16 elsewhere), Nevada 18 = per two weeks,
# Minnesota / South Dakota 10 = the HOS-truck allowance (cars 4 / 3), Nebraska 10 (its rules also say no overnight)
REST_LIMIT_H = {"california": 10, "washington": 11, "oregon": 12, "texas": 24, "idaho": 10, "kansas": 24,
                "kentucky": 4, "montana": 12, "nebraska": 10, "nevada": 18, "illinois": 3, "minnesota": 10,
                "wisconsin": 24, "south_dakota": 10}
# 0.74.23.41 (an audit): what one number loses - the window, the road scope, the overnight rule. Shown, never
# fined: the rules are 's reading (2026-10-27), not legal advice, and the posted signs decide
REST_NOTE = {"nebraska": "its rules also say no overnight stay", "nevada": "18 h in any two weeks",
             "idaho": "10 h at interstate rest areas, 16 h at the others", "minnesota": "the trucks' HOS allowance",
             "south_dakota": "the trucks' HOS allowance", "washington": "the 10 h break + 1 h"}
NO_OVERNIGHT = {"nebraska"}
# a budget motel room with truck parking, one night, $ before tax (2026 chain rates near freight
# corridors; an audit: simulation estimates from 's price samples, not measured regional medians); each motel keeps its own price within +-15 % (prices differ from motel to
# motel, not from night to night)
MOTEL_USD = {"california": 90, "pacific_northwest": 95, "northeast": 100, "rockies": 90, "southwest": 80,
             "texas": 75, "plains": 75, "midwest": 80, "south": 70, "canada": 85, "alaska": 150}
MOTEL_DEFAULT = 85
NAMES = {"truck_stop": "Truck stop", "rest_area": "Rest area", "parking": "Truck parking", "motel": "Motel",
         "company_lot": "Customer's lot", "closed_dock": "Customer's lot (closed)", "road": "Ramp / shoulder",
         "off_road": "Off the road"}


def classify(spot_kind: str | None, spot_m: float | None, road_m: float | None, at_company: bool = False,
             dock_closed: bool = False) -> str:
    """The place: one of NAMES. ``spot_m``: metres to the nearest sleep spot (None = none known); ``road_m``: metres
    to the nearest road centre line (None = no road near, or no road data)."""
    on_road = road_m is not None and road_m <= ON_ROAD_M
    if spot_kind in LEGAL and spot_m is not None and spot_m <= LOT_M and not on_road:
        return spot_kind
    if at_company:
        return "closed_dock" if dock_closed else "company_lot"
    if road_m is not None and road_m <= SHOULDER_M:
        return "road"
    return "off_road"


def bed(place: str, cab: str | None, motel_room: bool = True) -> str:
    """'room' (a motel bed, paid), 'bunk' (a sleeper) or 'seat' (a day cab)."""
    if place == "motel" and motel_room:
        return "room"
    return "seat" if cab == "daycab" else "bunk"


def motel_price(spot: dict | None, region: str | None, base: int | None = None) -> int:
    """$ for one night at this motel: the region's price (or ``base`` scaled the same way), +-15 % per motel."""
    usd = MOTEL_USD.get(region or "", MOTEL_DEFAULT)
    if base:
        usd = usd * int(base) / MOTEL_DEFAULT
    if spot:
        h = hashlib.md5(f"{float(spot.get('x', 0)):.0f}:{float(spot.get('y', 0)):.0f}".encode()).digest()
        usd *= 1 + (h[0] / 255 - 0.5) * 0.3
    return int(round(usd))


def rest_limit(place: str, state: str | None) -> int | None:
    return REST_LIMIT_H.get((state or "").lower()) if place == "rest_area" else None


def summary(place: str, cab: str | None, state: str | None = None, room_usd: int | None = None,
            motel_room: bool = True) -> dict:
    """What the sleep dial shows about the place: {place, legal, bed, line, level, limit_h, room_usd}.
    level 0 fine, 1 a catch (poor rest, a stay limit, a guard), 2 likely trouble (no parking)."""
    b = bed(place, cab, motel_room)
    limit = rest_limit(place, state)
    legal = place in LEGAL
    if place == "motel":
        line = f"Motel - a room for ${room_usd}" if b == "room" and room_usd else "Motel lot - legal"
    elif legal:
        line = f"{NAMES[place]} - legal parking" + (f", {limit} h limit here" if limit else "")
        note = REST_NOTE.get((state or "").lower()) if place == "rest_area" else None
        if note:
            line += f" ({note}; the posted signs decide)"
    elif place == "road":
        line = "Ramp / shoulder - no parking: police likely, a ticket possible"
    elif place == "off_road":
        line = "Off the road - not a parking spot: somebody may knock"
    else:
        line = NAMES[place] + " - up to the guard"
    if b == "seat":
        line += " - in the seat (day cab): poor rest"
    # X02: a stay limit is a catch (the docstring always said so; it showed as fine)
    level = 2 if place == "road" else 1 if (not legal or b == "seat" or limit) else 0
    overnight = None if place != "rest_area" else (state or "").lower() not in NO_OVERNIGHT
    return {"place": place, "legal": legal, "bed": b, "line": line, "level": level, "limit_h": limit,
            "room_usd": room_usd if b == "room" else None, "overnight": overnight}


def night_where(place: str, bed_kind: str) -> str | None:
    """condition.on_sleep's ``where``: 'motel' (a paid bed), 'illegal' (traffic noise on a ramp / shoulder), else
    None (the cab decides: a bunk rests, a seat does not)."""
    if bed_kind == "room":
        return "motel"
    return "illegal" if place == "road" else None
