"""Fleet F1 (docs/plan/FLEET_ROADMAP.md): the game's own fleet, read from its newest save - read-only.

the maintainer 2026-10-27: Fleet works TOGETHER with the vanilla Company menu ("My Drivers"), never as a second roster. So
everything here comes from the game: the garages, trucks, trailers, hired drivers (the same names as the vanilla
table: locale driver_names.sii, driver.NNN = name[NNN]) and the game's own per-day profit log of every driver and
truck (revenue, wage, maintenance, fuel, distance). The app page and the in-game overlay draw this one snapshot.

Save facts (ATS 1.60 / 1.61, g_save_format 2):
* player.drivers[] = the hired drivers + the player (a driver_player unit, driver.NNN as well);
* garage.<city>: vehicles[] / drivers[] / trailers[], status = its size (0 = not owned), productivity (a float);
* driver_ai: skills, experience_points, state, current_city, hometown, assigned_truck, training_policy, profit_log;
* profit_log.stats_data[] -> profit_log_entry: revenue, wage, maintenance, fuel, distance (km), timestamp_day;
* floats are written as &XXXXXXXX (IEEE-754 hex).
"""
from __future__ import annotations

import re
import struct
from pathlib import Path

SKILLS = ("adr", "long_dist", "heavy", "fragile", "urgent", "mechanical")
POLICY = {"0": "balanced", "1": "adr", "2": "long_dist", "3": "heavy", "4": "fragile", "5": "urgent", "6": "mechanical"}


def num(v):
    """A save value -> int / float / None (&hex floats too)."""
    if v is None:
        return None
    v = str(v).strip()
    if v.startswith("&") and len(v) == 9:
        try:
            return struct.unpack(">f", bytes.fromhex(v[1:]))[0]
        except ValueError:
            return None
    try:
        return int(v)
    except ValueError:
        try:
            return float(v)
        except ValueError:
            return None


def _ref(unit, name):
    f = unit.first(name) if unit else None
    v = f.value.strip() if f else ""
    return None if v in ("", "null", '""', "nil") else v


def _list(unit, name):
    if unit is None:
        return []
    return [fs[0].value.strip() for k, fs in unit.fields.items() if re.fullmatch(re.escape(name) + r"\[\d+\]", k)]


def _plate(raw):
    if not raw:
        return None
    text, _, region = raw.strip('"').partition("|")
    text = re.sub(r"<[^>]*>", "", text).strip()
    return f"{text} ({region.replace('_', ' ').title()})" if region else text


def _parts(by_id, unit) -> list[str]:
    """The def paths of a vehicle's accessories (chassis, cabin, engine ... paint): their prices = its dealer price."""
    out = []
    for acc_id in _list(unit, "accessories"):
        p = (_ref(by_id.get(acc_id), "data_path") or "").strip('"')
        if p.startswith("/def/"):
            out.append(p.lstrip("/"))
    return out


def _model(by_id, unit):
    for acc_id in _list(unit, "accessories"):
        path = (_ref(by_id.get(acc_id), "data_path") or "").strip('"')
        m = re.search(r"/def/vehicle/(?:truck|trailer_owned|trailer)/([^/]+)/", path)
        if m:
            return m.group(1)
    td = _ref(unit, "trailer_definition")
    return td.strip('"') if td else None


def _city(v):
    return (v or "").strip('"').replace("_", " ").title() or None


def _log(by_id, log_id) -> list[dict]:
    """The game's profit log: one row per entry, oldest first."""
    log = by_id.get(log_id or "")
    rows = []
    for eid in _list(log, "stats_data"):
        e = by_id.get(eid)
        if e is None:
            continue
        rows.append({"day": num(_ref(e, "timestamp_day")), "revenue": num(_ref(e, "revenue")) or 0,
                     "wage": num(_ref(e, "wage")) or 0, "maintenance": num(_ref(e, "maintenance")) or 0,
                     "fuel": num(_ref(e, "fuel")) or 0, "distance_km": num(_ref(e, "distance")) or 0,
                     "cargo": (_ref(e, "cargo") or "").strip('"') or None,
                     "from": _city(_ref(e, "source_city")), "to": _city(_ref(e, "destination_city"))})
    return rows


def _totals(rows) -> dict:
    t = {k: sum(r[k] for r in rows) for k in ("revenue", "wage", "maintenance", "fuel", "distance_km")}
    t["profit"] = t["revenue"] - t["wage"] - t["maintenance"] - t["fuel"]
    days = {r["day"] for r in rows if r["day"] is not None}
    t["days"] = len(days)
    t["per_mile"] = round(t["profit"] / (t["distance_km"] / 1.609344), 2) if t["distance_km"] else None
    t["per_day"] = round(t["profit"] / len(days)) if days else None
    return t


def names_from_locale(text: str) -> dict[int, tuple[str, bool]]:
    """driver_names.sii -> {index: (name, female)} ("+" marks a female name)."""
    out = {}
    for m in re.finditer(r'name\[(\d+)\]\s*:\s*"([^"]*)"', text or ""):
        n = m.group(2)
        out[int(m.group(1))] = (n.lstrip("+"), n.startswith("+"))
    return out


def snapshot(doc, names: dict | None = None) -> dict:
    """A parsed save Document -> the fleet as the vanilla menu shows it (+ the game's logs)."""
    names = names or {}
    by_id = {u.unit_id: u for u in doc.units}
    eco = doc.find("economy")[0] if doc.find("economy") else None
    player = doc.find("player")[0]
    bank = by_id.get(_ref(eco, "bank") or "")
    garage_of, garages = {}, []
    for g in doc.find("garage"):
        size = num(_ref(g, "status")) or 0
        if not size:
            continue
        city = g.unit_id.split(".", 1)[1] if "." in g.unit_id else g.unit_id
        ids = {k: _list(g, k) for k in ("vehicles", "drivers", "trailers")}
        for k, xs in ids.items():
            for x in xs:
                garage_of[x] = _city(city)
        garages.append({"city": _city(city), "size": size, "trucks": len(ids["vehicles"]),
                        "drivers": len([d for d in ids["drivers"] if d not in ("null", "")]), "trailers": len(ids["trailers"]),
                        "productivity": round(num(_ref(g, "productivity")) or 0, 3),
                        "log": _totals(_log(by_id, _ref(g, "profit_log")))})
    trucks, plate_of = [], {}
    for i, vid in enumerate(_list(player, "trucks")):
        v = by_id.get(vid)
        if v is None:
            continue
        plate = _plate(_ref(v, "license_plate"))
        plate_of[vid] = plate
        wear = {k: round((num(_ref(v, k + "_wear")) or 0) * 100, 1) for k in ("engine", "transmission", "cabin", "chassis")}
        logs = _list(player, "truck_profit_logs")
        trucks.append({"id": vid, "model": _model(by_id, v), "plate": plate, "garage": garage_of.get(vid), "parts": _parts(by_id, v),
                       "odometer_km": num(_ref(v, "odometer")), "wear": wear,
                       "fuel_pct": round((num(_ref(v, "fuel_relative")) or 0) * 100),
                       "log": _totals(trows := _log(by_id, logs[i] if i < len(logs) else None)), "days": trows[-30:]})
    trailers = []
    for tid in _list(player, "trailers"):
        t = by_id.get(tid)
        if t is not None:
            trailers.append({"id": tid, "model": _model(by_id, t), "plate": _plate(_ref(t, "license_plate")), "parts": _parts(by_id, t),
                             "garage": garage_of.get(tid), "odometer_km": num(_ref(t, "odometer"))})
    drivers = []
    for did in _list(player, "drivers"):
        d = by_id.get(did)
        if d is None:
            continue
        idx = int(did.split(".")[1]) if re.fullmatch(r"driver\.\d+", did) else None
        name, female = names.get(idx, (None, False)) if idx is not None else (None, False)
        is_player = d.unit_type == "driver_player"
        rows = _log(by_id, _ref(d, "profit_log"))
        truck = _ref(d, "assigned_truck")
        drivers.append({"id": did, "index": idx, "name": "Player" if is_player else (name or did), "female": female,
                        "player": is_player, "garage": garage_of.get(did),
                        "state": num(_ref(d, "state")), "city": _city(_ref(d, "current_city")),
                        "hometown": _city(_ref(d, "hometown")),
                        "xp": num(_ref(eco if is_player else d, "experience_points")),
                        "skills": {k: num(_ref(d, k)) or 0 for k in SKILLS} if not is_player else
                                  {k: num(_ref(eco, k)) or 0 for k in SKILLS},
                        "policy": POLICY.get(_ref(d, "training_policy") or "", _ref(d, "training_policy")),
                        "truck": plate_of.get(truck) if truck else None, "log": _totals(rows),
                        "days": rows[-30:]})
    return {"game_time": num(_ref(eco, "game_time")), "money": num(_ref(bank, "money_account")),
            "loans": num(_ref(bank, "loans")), "hq": _city(_ref(player, "hq_city")),
            # 0.74.23.41 (an audit): what the bank holds against you - the overdraft flag and each loan's numbers
            "overdraft": _ref(bank, "overdraft") == "true",
            "loan_units": [{k: num(fs[0].value) for k, fs in by_id[lid].fields.items() if "[" not in k}
                           for lid in _list(bank, "loans") if lid in by_id],
            "quit_warned": num(_ref(player, "driver_quit_warned")) or 0,
            "player_truck": _plate(_ref(by_id.get(_ref(player, "assigned_truck") or _ref(player, "my_truck") or ""),
                                        "license_plate")) if (_ref(player, "assigned_truck") or _ref(player, "my_truck")) else None,
            "player_trailer": _plate(_ref(by_id.get(_ref(player, "assigned_trailer") or _ref(player, "my_trailer") or ""),
                                          "license_plate")) if (_ref(player, "assigned_trailer") or _ref(player, "my_trailer")) else None,
            "garages": garages, "trucks": trucks, "trailers": trailers, "drivers": drivers}


class BinarySave(ValueError):
    """The save is the game's binary SII (no g_save_format 2 when it was written)."""


def newest_save(profile_dir: Path) -> Path | None:
    """The game.sii the game wrote last in this profile (autosave, quicksave or a named save)."""
    best = None
    for p in (Path(profile_dir) / "save").glob("*/game.sii"):
        try:
            if best is None or p.stat().st_mtime > best.stat().st_mtime:
                best = p
        except OSError:
            continue
    return best


def read(game_sii: Path, names: dict | None = None) -> dict:
    from .save_editor_functional.parser import Document
    from .save_editor_v2 import actuator
    from .scs_container import is_scsc, payload_head
    raw = Path(game_sii).read_bytes()
    if is_scsc(raw) and not payload_head(raw).lstrip().startswith(b"SiiNunit"):   # the first blocks only: cheap
        raise BinarySave("binary save")
    plain, _ = actuator._open_save(raw)  # noqa: SLF001
    if not plain.lstrip().startswith(b"SiiNunit"):
        raise BinarySave("binary save")
    out = snapshot(Document.parse(plain.decode("utf-8")), names)
    out["save"] = Path(game_sii).parent.name
    out["save_mtime"] = Path(game_sii).stat().st_mtime
    return out
