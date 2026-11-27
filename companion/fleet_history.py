"""Fleet: the game's own log kept longer, and the warnings the vanilla menu hides ( sections 6-7: "players
miss the resignation email and lose trained drivers"; "statistics beyond seven days").

* HISTORY: every snapshot's per-day rows (driver / truck / garage) are merged into one file per profile, deduplicated,
  so 7 / 30 / 90-game-day totals exist even though the save keeps only the last few days. Nothing is invented: a gap
  is a gap.
* ALERTS: a hired driver without a truck (the game warns after 3 days, he quits after 5 - economy_data), a worn truck
  under a hired driver (drivers refuse worn trucks), the game's own quit warning, no work for 3+ days, a losing week.
  Each with what to do in the vanilla Company menu.
"""
from __future__ import annotations

import json
from pathlib import Path

WINDOWS = (7, 30, 90)
WORN_PCT = 30.0                  # % wear on engine / transmission / chassis / cabin that drivers complain about
IDLE_DAYS = 3
FIELDS = ("revenue", "wage", "maintenance", "fuel", "distance_km")


def _key(kind: str, ent: str, r: dict) -> str:
    return "|".join(str(x) for x in (kind, ent, r.get("day"), *(r.get(f) for f in FIELDS), r.get("cargo"), r.get("from"),
                                     r.get("to")))


class FleetHistory:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.rows: dict[str, dict] = {}
        try:
            self.rows = json.loads(self.path.read_text(encoding="utf-8")).get("rows", {})
        except (OSError, ValueError):
            self.rows = {}

    def merge(self, snap: dict) -> int:
        """Add the snapshot's rows; returns how many were new."""
        n = 0
        for kind, items, ent in (("driver", snap.get("drivers") or [], "id"), ("truck", snap.get("trucks") or [], "plate")):
            for it in items:
                for r in it.get("days") or []:
                    if r.get("day") is None:
                        continue
                    k = _key(kind, it.get(ent), r)
                    if k not in self.rows:
                        self.rows[k] = {"kind": kind, "ent": it.get(ent), **{f: r.get(f) or 0 for f in FIELDS},
                                        "day": r["day"]}
                        n += 1
        return n

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"rows": self.rows}), encoding="utf-8")
        tmp.replace(self.path)

    def totals(self, kind: str, ent: str, today: int, days: int) -> dict:
        # 0.74.23.43 ( P21): a window has an end too - rows after "today" (an older save loaded) are a
        # timeline that is not this one, never part of the last N days
        rows = [r for r in self.rows.values() if r["kind"] == kind and r["ent"] == ent and 0 <= today - r["day"] < days]
        t = {f: sum(r[f] for r in rows) for f in FIELDS}
        t["profit"] = t["revenue"] - t["wage"] - t["maintenance"] - t["fuel"]
        t["active_days"] = len({r["day"] for r in rows if r["distance_km"] or r["revenue"]})
        t["per_mile"] = round(t["profit"] / (t["distance_km"] / 1.609344), 2) if t["distance_km"] else None
        t["covered"] = min(days, today - min((r["day"] for r in self.rows.values()
                                              if r["kind"] == kind and r["ent"] == ent), default=today) + 1)
        return t

    def last_active(self, kind: str, ent: str) -> int | None:
        days = [r["day"] for r in self.rows.values() if r["kind"] == kind and r["ent"] == ent and (r["distance_km"] or r["revenue"])]
        return max(days) if days else None


def enrich(snap: dict, hist: FleetHistory) -> dict:
    """Adds per-driver / per-truck 7/30/90-day totals (from the kept history) and the alerts to the snapshot."""
    today = int((snap.get("game_time") or 0) // 1440)
    for kind, items, ent in (("driver", snap.get("drivers") or [], "id"), ("truck", snap.get("trucks") or [], "plate")):
        for it in items:
            it["hist"] = {str(w): hist.totals(kind, it.get(ent), today, w) for w in WINDOWS}
            it["last_active"] = hist.last_active(kind, it.get(ent))
    snap["today"] = today
    snap["alerts"] = alerts(snap, today)
    return snap


def alerts(snap: dict, today: int) -> list[dict]:
    """[{level, who, text, fix}] - what needs the player, most urgent first."""
    out = []
    by_plate = {t.get("plate"): t for t in snap.get("trucks") or []}
    hired = [d for d in snap.get("drivers") or [] if not d.get("player")]
    if snap.get("quit_warned"):
        out.append({"level": "bad", "who": "Company", "text": "The game has warned that a driver is about to quit.",
                    "fix": "Company > My Drivers: give the driver a working truck (assigned, not worn) - he leaves days later."})
    for d in hired:
        if not d.get("truck"):
            out.append({"level": "bad", "who": d["name"], "text": "has no truck - he cannot work.",
                        "fix": "Assign a truck in Company > Trucks. The game warns after 3 days without work, he quits after 5."})
            continue
        t = by_plate.get(d.get("truck"))
        worst = max((t or {}).get("wear", {}).values(), default=0)
        if worst >= WORN_PCT:
            out.append({"level": "warn", "who": d["name"], "text": f"drives a worn truck ({d['truck']}, {worst:.0f} %).",
                        "fix": "Drivers refuse badly worn trucks - repair it (Service) or swap it in Company > Trucks."})
        last = d.get("last_active")
        if last is not None and today - last >= IDLE_DAYS:
            out.append({"level": "warn", "who": d["name"], "text": f"no work logged for {today - last} game days.",
                        "fix": "Check his truck and garage in Company > My Drivers (a long load can also look idle)."})
        week = (d.get("hist") or {}).get("7") or {}
        if week.get("active_days", 0) >= 3 and week.get("profit", 0) < 0:
            out.append({"level": "info", "who": d["name"], "text": f"lost ${-week['profit']:,} over the last 7 days.",
                        "fix": "Training policy, cargo skills or a better garage for him (Company > My Drivers)."})
    rank = {"bad": 0, "warn": 1, "info": 2}
    return sorted(out, key=lambda a: rank[a["level"]])
