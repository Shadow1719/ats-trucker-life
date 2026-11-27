"""Detect the cabin of the truck in use from the save that matches the game moment.

Telemetry has no cabin information, so the cabin comes from game.sii:

* own / assigned truck: ``player.my_truck`` or ``player.assigned_truck`` -> ``vehicle``
  -> ``accessories[]`` -> the ``vehicle_accessory`` whose ``data_path`` contains
  ``/cabin/`` -> key ``"<model>:<cabin file stem>"`` (e.g. ``volvo.vnl:standard``);
* quick job without a truck of your own: ``player.current_job`` -> the job unit's
  ``company_truck`` preset -> key ``"preset:<name>"`` (e.g. ``preset:volvo_vnl_b``).

Which save: ATS autosaves every few minutes while driving, and info.sii records
the game time of each save. The newest save whose time is within a few game
hours before "now" describes the current truck. The cabin is classified from the
game's own definitions (``cabin_catalog``: every cabin of every ATS truck, read from
the game archives); only keys the catalog does not know (modded trucks, quick-job
presets) fall back to name patterns. Anything still unclear stays "unknown" so the
user maps that key once in the price editor (``cabs.by_cabin_key``).
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .cabin_catalog import catalog
from .paint_check import paint_from_unit
from .save_editor_functional.parser import Document, SaveEditorError
from .save_editor_v2 import actuator
from .save_slot_tools import read_info

_DAY = re.compile(r"(^|[_/:.])(day|dc|daycab|day_sb|300)($|[_./])")
_SMALL = re.compile(r"(^|[_/:.])(s48|48s?|sleeper_48|s51|s52|s54|440|730|780)($|[_./])")
_BIG = re.compile(r"(^|[_/:.])(s70|70s|sleeper_70|s72|s72f|72xt|72rr|sleeper_72_xt|s76|s82|740|760|840|860|hirise)($|[_./])")


def classify_cabin(key: str | None) -> str:
    if not key:
        return "unknown"
    cat = catalog()
    cab = cat.by_key(key) if cat else None
    if cab and cab["profile"] != "unknown":
        return cab["profile"]
    return _classify_by_name(key)


def _classify_by_name(key: str) -> str:
    k = key.lower()
    if _DAY.search(k):
        return "daycab"
    if _SMALL.search(k):
        return "small_sleeper"
    if _BIG.search(k):
        return "big_sleeper"
    return "unknown"


def _unit_by_id(doc: Document, unit_id: str):
    for unit in doc.units:
        if unit.unit_id == unit_id:
            return unit
    return None


def _ref(unit, name: str) -> str | None:
    field = unit.first(name) if unit else None
    value = field.value.strip() if field else ""
    return None if value in ("", "null", '""') else value


def resolve_truck(doc: Document) -> dict[str, Any]:
    players = doc.find("player")
    if len(players) != 1:
        return {"source": "none", "key": None, "cab": "unknown", "detail": "no player unit"}
    player = players[0]
    for field_name in ("my_truck", "assigned_truck"):
        vid = _ref(player, field_name)
        vehicle = _unit_by_id(doc, vid) if vid else None
        if vehicle is not None:
            return _from_vehicle(doc, vehicle, field_name)
    # 1.60 saves: my_truck / assigned_truck are null; the truck in use is player.assigned_vehicles ->
    # player_vehicles.vehicle (found by the gaming-PC test 2026-10-12), then my_vehicles[i], then trucks[0]
    pv_ids = [_ref(player, "assigned_vehicles")] + [fields[0].value.strip() for name, fields in player.fields.items()
                                                     if name.startswith("my_vehicles[")]
    for pv_id in pv_ids:
        pv = _unit_by_id(doc, pv_id) if pv_id else None
        vid = _ref(pv, "vehicle") if pv is not None else None
        vehicle = _unit_by_id(doc, vid) if vid else None
        if vehicle is not None and vehicle.unit_type == "vehicle":
            return _from_vehicle(doc, vehicle, "assigned_vehicles")
    trucks = [fields[0].value.strip() for name, fields in player.fields.items() if name.startswith("trucks[")]
    vehicle = _unit_by_id(doc, trucks[0]) if trucks else None
    if vehicle is not None and vehicle.unit_type == "vehicle":
        return _from_vehicle(doc, vehicle, "trucks")
    job_id = _ref(player, "current_job")
    job = _unit_by_id(doc, job_id) if job_id else None
    preset = (_ref(job, "company_truck") or "").strip('"') if job else ""
    vehicle = _unit_by_id(doc, preset) if preset else None
    if vehicle is not None and vehicle.unit_type == "vehicle":   # active quick job: a full vehicle unit
        result = _from_vehicle(doc, vehicle, "quick_job")
        result.update(_job_identity(doc, job))
        return result
    if preset:
        key = f"preset:{preset}"
        return {"source": "quick_job", "key": key, "cab": classify_cabin(key), "model": None,
                "parts": {"preset": preset}, "detail": job.unit_type}
    return {"source": "none", "key": None, "cab": "unknown", "detail": "no truck and no active job in this save"}


_JOB_KEYS = ("source_company", "target_company", "cargo", "start_time", "planned_distance_km")


def _job_identity(doc: Document, job) -> dict[str, Any]:
    """A fingerprint of the active job (same job after a reload = same key) and its start time."""
    found: dict[str, str] = {}
    units = [job]
    for name, fields in job.fields.items():          # the job may point to a job_info-like unit
        target = _unit_by_id(doc, fields[0].value.strip())
        if target is not None and target.unit_type != "vehicle":
            units.append(target)
    for unit in units:
        for key in _JOB_KEYS:
            value = _ref(unit, key)
            if value and key not in found:
                found[key] = value.strip('"')
    start = found.get("start_time")
    return {"job_key": "|".join(f"{k}={found[k]}" for k in _JOB_KEYS if k in found) or None,
            "job_start": int(start) if start and start.lstrip("-").isdigit() else None}


def _from_vehicle(doc: Document, vehicle, field_name: str) -> dict[str, Any]:
    if True:
        parts: dict[str, str] = {}
        accessories: list[str] = []
        paths: list[str] = []
        model = None
        paint = None
        for name, fields in vehicle.fields.items():
            if not name.startswith("accessories["):
                continue
            acc = _unit_by_id(doc, fields[0].value.strip())
            paint = paint or paint_from_unit(acc)
            path = (_ref(acc, "data_path") or "").strip('"')
            paths.append(path)
            # 0.74.23.22: the interior too (the cab kitchen: which interior model, so where its fridge / microwave are)
            m = re.search(r"/def/vehicle/truck/([^/]+)/(cabin|engine|transmission|chassis|interior)/([^/]+?)\.sii$", path)
            acc_m = re.search(r"/def/vehicle/truck/[^/]+/accessory/([^/]+)/([^/]+?)\.sii$", path)
            if acc_m:
                accessories.append(f"{acc_m.group(1)}/{acc_m.group(2)}")
            if m:
                model, parts[m.group(2)] = m.group(1), m.group(3)
            elif re.search(r"/def/vehicle/truck/([^/]+)/data\.sii$", path):
                model = re.search(r"/def/vehicle/truck/([^/]+)/data\.sii$", path).group(1)
        key = f"{model}:{parts['cabin']}" if model and "cabin" in parts else None
        cat = catalog()
        cab = cat.by_key(key) if cat and key else None
        how = "game_cabin" if cab else None
        if cab is None and cat is not None:              # no/unknown cabin: interior & co. only fit some cabins
            cab = cat.from_accessory_paths(paths)
            how = "game_accessories" if cab else None
        cab_type = cab["profile"] if cab and cab["profile"] != "unknown" else classify_cabin(key)
        return {"source": field_name, "key": key, "cab": cab_type, "model": model, "parts": parts,
                "accessories": sorted(accessories), "paint": paint,
                "cab_name": cab.get("display_name") if cab else None,
                "sleeper_inches": cab.get("sleeper_inches") if cab else None,
                "cab_basis": how or ("name" if cab_type != "unknown" else None),
                "detail": "cabin accessory found" if key else "truck has no cabin accessory"}


def find_matching_save(ats_dir: Path, game_time: int | float, window_minutes: int = 360) -> Path | None:
    """Newest game.sii whose info.sii time is in [now - window, now]."""
    best = None
    for folder in ("profiles", "steam_profiles"):
        for info in Path(ats_dir).glob(f"{folder}/*/save/*/info.sii"):
            game = info.with_name("game.sii")
            try:
                t = read_info(info).get("time")
                mtime = game.stat().st_mtime
            except (OSError, SaveEditorError):
                continue
            if isinstance(t, int) and game_time - window_minutes <= t <= game_time:
                if best is None or mtime > best[0]:
                    best = (mtime, game)
    return best[1] if best else None


def log_truck(csv_path: Path, result: dict, truck_id: str | None) -> bool:
    """Append the truck/cabin combination to a reference CSV once (deduplicated)."""
    import csv
    from datetime import datetime
    if not result.get("key"):
        return False
    row_key = f"{truck_id}|{result['key']}"
    csv_path = Path(csv_path)
    seen = set()
    if csv_path.is_file():
        with open(csv_path, newline="", encoding="utf-8") as f:
            header = next(csv.reader(f), [])
        if "accessories" not in header:  # older file without the accessories column: keep it aside
            csv_path.replace(csv_path.with_name(csv_path.stem + ".old.csv"))
    if csv_path.is_file():
        with open(csv_path, newline="", encoding="utf-8") as f:
            seen = {f"{r.get('truck_id')}|{r.get('cabin_key')}" for r in csv.DictReader(f)}
    if row_key in seen:
        return False
    new = not csv_path.is_file()
    parts = result.get("parts") or {}
    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["first_seen", "truck_id", "model", "cabin_key", "cab_type", "engine", "transmission", "chassis", "source",
                        "accessories"])
        w.writerow([datetime.now().isoformat(timespec="seconds"), truck_id or "", result.get("model") or "", result["key"],
                    result.get("cab"), parts.get("engine", ""), parts.get("transmission", ""), parts.get("chassis", ""),
                    result.get("source"), ";".join(result.get("accessories") or [])])
    return True


def detect_from_save(game_sii: Path) -> dict[str, Any]:
    plain, _ = actuator._open_save(Path(game_sii).read_bytes())  # noqa: SLF001
    result = resolve_truck(Document.parse(plain.decode("utf-8")))
    result["save"] = str(game_sii)
    return result
