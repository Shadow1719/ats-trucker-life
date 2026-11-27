"""0.74.25: the inspection book (the maintainer 2026-10-30: "look at the wheel, or any pre-check point, [F] to thump / check -
remember it is checked for x hours. If 10 km on I stop and go on with the next wheel, that one is noted too. Every
check has its own TTL, not reset by the next one checked. The diagram only shows what is OK and what is not").

A record is what the driver SAW and WHEN - never "the part is fine now". The truck's real state is the defect list
(pretrip_findings): a road event (a flat, a hit) goes there. What it does to the record depends on whether the driver
would notice it (a blowout: yes - the point turns red; a slow leak: no) and on the level: on Real a record stays what
it was until its TTL runs out, on Easy a hidden change voids it at once ("check it again").

Zones are the core's (inspect.hpp): steer_l, drive_r2, trailer_tires_l1, front, engine, coupling, trailer_l, rear...
One book per truck (maintenance.vehicle_id); what belongs to the trailer also keeps the trailer it was checked on -
another trailer, and those records do not count."""
from __future__ import annotations

import json
from pathlib import Path

# the core's step of a zone -> its group (each group has its own TTL)
GROUP = {"steer": "tires", "drive": "tires", "trailer_tires": "tires", "front": "lights", "rear": "lights",
         "engine": "engine", "coupling": "coupling", "trailer": "trailer"}
# TTL in game hours, the defaults (the maintainer 2026-10-30: tires and lights 12 h, the engine / coupling / trailer a day)
TTL_H = {"tires": 12.0, "lights": 12.0, "engine": 24.0, "coupling": 24.0, "trailer": 24.0}
TRAILER_STEPS = ("coupling", "trailer", "trailer_tires", "rear")
TIRE_PREFIX = ("steer_", "drive_", "trailer_tires_")


def step_of(zone: str) -> str:
    """The core's step from a zone id: drive_l2 -> drive, trailer_tires_r -> trailer_tires, front -> front."""
    for s in ("trailer_tires", "steer", "drive", "trailer"):
        if zone.startswith(s + "_"):
            return s
    return zone


def ttl_minutes(step: str, ttl_h: dict | None = None) -> float:
    g = GROUP.get(step, "trailer")
    h = (ttl_h or {}).get(g, TTL_H[g])
    try:
        h = float(h)
    except (TypeError, ValueError):
        h = TTL_H[g]
    return max(0.5, min(240.0, h)) * 60.0


class Book:
    """{vehicle id: {zone: {"t": game minutes, "res": "ok"|"found", "note": str, "how": "real"|"easy", "trl": key}}}"""

    def __init__(self, data: dict | None = None):
        self.trucks: dict = {}
        for vid, zones in (data or {}).get("trucks", {}).items():
            if isinstance(zones, dict):
                self.trucks[str(vid)] = {str(z): dict(r) for z, r in zones.items() if isinstance(r, dict)
                                         and isinstance(r.get("t"), (int, float))}

    # -- writing --------------------------------------------------------------------------------------------------
    def mark(self, vid: str, zone: str, game_t: float, found: bool, note: str = "", how: str = "real",
             trailer: str = "") -> dict:
        rec = {"t": float(game_t), "res": "found" if found else "ok", "note": str(note or "")[:80], "how": how}
        if step_of(zone) in TRAILER_STEPS:
            rec["trl"] = trailer or ""
        self.trucks.setdefault(vid, {})[zone] = rec
        return rec

    def void(self, vid: str, zones=None, prefix: tuple = (), why: str = "") -> list:
        """A change since the check: those records no longer count (they are kept as 'void' so the diagram can say
        why). zones = exact ids, prefix = every zone starting with one of them. Returns the zones voided."""
        out = []
        for z, r in (self.trucks.get(vid) or {}).items():
            if (zones and z in zones) or (prefix and z.startswith(prefix)):
                if r.get("res") != "void":
                    r["res"], r["why"] = "void", str(why)[:60]
                    out.append(z)
        return out

    def found(self, vid: str, zone: str, game_t: float, note: str, trailer: str = "") -> dict:
        """A change the driver noticed (a blowout): that point is red at once, as if he had seen it."""
        return self.mark(vid, zone, game_t, True, note, "noticed", trailer)

    # -- reading --------------------------------------------------------------------------------------------------
    def state(self, vid: str, zone: str, now: float, trailer: str = "", ttl_h: dict | None = None):
        """(state, minutes left, record): state = "ok" | "found" | "expired" | "void" | "never"."""
        r = (self.trucks.get(vid) or {}).get(zone)
        if not r:
            return "never", 0.0, None
        if step_of(zone) in TRAILER_STEPS and (r.get("trl") or "") != (trailer or ""):
            return "never", 0.0, r                         # checked on another trailer
        if r.get("res") == "void":
            return "void", 0.0, r
        left = float(r["t"]) + ttl_minutes(step_of(zone), ttl_h) - float(now)
        if r.get("res") == "found":
            return "found", max(0.0, left), r              # red until it is repaired (then checked again)
        if left <= 0:
            return "expired", 0.0, r
        return "ok", left, r

    def all_valid(self, vid: str, zones, now: float, trailer: str = "", ttl_h: dict | None = None) -> bool:
        zones = list(zones)
        return bool(zones) and all(self.state(vid, z, now, trailer, ttl_h)[0] in ("ok", "found") for z in zones)

    def valid_steps(self, vid: str, zones, now: float, trailer: str = "", ttl_h: dict | None = None) -> set:
        """Steps whose every zone is still valid (nothing new is drawn on them: they were seen recently)."""
        by: dict = {}
        for z in zones:
            by.setdefault(step_of(z), []).append(self.state(vid, z, now, trailer, ttl_h)[0] in ("ok", "found"))
        return {s for s, v in by.items() if v and all(v)}

    def after_repair(self, vid: str, zones=None) -> list:
        """Repaired: a red point is not known any more - it wants a new look."""
        out = []
        for z, r in (self.trucks.get(vid) or {}).items():
            if r.get("res") == "found" and (zones is None or z in zones):
                r["res"], r["why"] = "void", "repaired"
                out.append(z)
        return out

    # -- file -----------------------------------------------------------------------------------------------------
    def to_dict(self) -> dict:
        return {"version": 1, "trucks": self.trucks}

    @classmethod
    def load(cls, path: Path) -> "Book":
        try:
            return cls(json.loads(Path(path).read_text(encoding="utf-8")))
        except (OSError, ValueError, AttributeError):
            return cls()

    def save(self, path: Path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.to_dict(), indent=1), encoding="utf-8")
        tmp.replace(p)
