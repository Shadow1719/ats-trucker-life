"""Fleet POC, phase 0: read-only view of the trucks, trailers and drivers in a save.

Findings on real ATS 1.60 saves (2026-10-03), shown in the FLEET tab:
* ``_nameless`` ids are stable between autosaves of one game session, but change
  after the save is loaded again (the same Peterbilt, same plate, odometer
  continuing 101434 -> 101484 km, had a new vehicle id; bank/economy ids changed too).
  A vehicle's identity therefore has to be its model + license plate, not its id.
* ``odometer`` (whole km) on vehicles and trailers keeps counting across
  sessions, so it works as an age / usage indicator.
* Hired drivers are ``driver_ai`` units with fixed ids (``driver.NNN``): skills,
  experience, state, assigned truck. No salary rate is stored; ``wage`` only
  appears in ``profit_log_entry`` units (wages already paid).
Nothing here writes to a save.
"""
from __future__ import annotations

import re
from pathlib import Path

from .save_editor_functional.parser import Document
from .save_editor_v2 import actuator

FINDINGS = [
    ("_nameless ids", "stable within one game session; change after reloading the save -> not usable as identity"),
    ("Vehicle identity", "model + license plate (stable across sessions)"),
    ("Age indicator", "odometer (km) on trucks and trailers, keeps counting across sessions"),
    ("Drivers", "hired drivers are driver_ai units with fixed ids driver.NNN (skills, XP, state, assigned truck); "
                "you are driver_player; all other driver_ai units (~350) are the hiring pool"),
    ("Driver salary", "not stored as a rate; 'wage' only in profit_log_entry (wages already paid)"),
]


def _ref(unit, name):
    f = unit.first(name) if unit else None
    v = f.value.strip() if f else ""
    return None if v in ("", "null", '""') else v


def _list(unit, name):
    return [fs[0].value.strip() for k, fs in unit.fields.items() if k.startswith(name + "[")] if unit else []


def _plate(raw):
    if not raw:
        return None
    text, _, region = raw.strip('"').partition("|")
    text = re.sub(r"<[^>]*>", "", text).strip()
    return f"{text} ({region})" if region else text


def _model(doc_by_id, unit):
    for acc_id in _list(unit, "accessories"):
        path = (_ref(doc_by_id.get(acc_id), "data_path") or "").strip('"')
        m = re.search(r"/def/vehicle/(truck|trailer_owned|trailer)/([^/]+)/", path)
        if m:
            return m.group(2)
    td = _ref(unit, "trailer_definition")
    return td.strip('"') if td else None


def _vehicle_row(by_id, unit_id, role):
    u = by_id.get(unit_id)
    if u is None:
        return None
    odo = _ref(u, "odometer")
    return {"role": role, "id": unit_id, "kind": u.unit_type, "model": _model(by_id, u),
            "plate": _plate(_ref(u, "license_plate")), "odometer_km": int(odo) if odo and odo.isdigit() else None}


def read_fleet(game_sii: Path) -> dict:
    plain, _ = actuator._open_save(Path(game_sii).read_bytes())  # noqa: SLF001
    doc = Document.parse(plain.decode("utf-8"))
    by_id = {u.unit_id: u for u in doc.units}
    player = doc.find("player")[0]
    vehicles = []
    for vid in _list(player, "trucks"):
        vehicles.append(_vehicle_row(by_id, vid, "own truck"))
    for tid in _list(player, "trailers"):
        vehicles.append(_vehicle_row(by_id, tid, "own trailer"))
    job = by_id.get(_ref(player, "current_job") or "")
    if job is not None:
        for field, role in (("company_truck", "quick-job truck"), ("company_trailer", "job trailer")):
            row = _vehicle_row(by_id, (_ref(job, field) or "").strip('"'), role)
            if row:
                vehicles.append(row)
    drivers = []
    for did in _list(player, "drivers"):
        d = by_id.get(did)
        if d is None or d.unit_type != "driver_ai":
            continue
        truck = _ref(d, "assigned_truck")
        drivers.append({"id": did, "xp": _ref(d, "experience_points"), "state": _ref(d, "state"),
                        "hometown": (_ref(d, "hometown") or "").strip('"') or None,
                        "truck": (_vehicle_row(by_id, truck, "") or {}).get("plate") if truck else None,
                        "skills": {k: _ref(d, k) for k in ("adr", "long_dist", "heavy", "fragile", "urgent", "mechanical")}})
    return {"vehicles": [v for v in vehicles if v], "drivers": drivers,
            "garages_owned": sum(1 for u in doc.find("garage") if (_ref(u, "status") or "0") != "0")}
