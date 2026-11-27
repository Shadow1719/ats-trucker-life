"""0.53: the Ledger - every expense and income of ONE profile, plus its Driver Record (MVR style).

One file per profile: <data>/ledger/<profile id>.json. Entries come from the game (fines, tolls, ferries, refuels,
job pay, cancel penalties) and from the app (its charges, loyalty savings, the receiver's bonus). Each entry has a
fixed id, so adding the same thing twice does nothing. Nothing here touches the game or the bank.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

INCOME = {"job_pay", "bonus"}
# 0.74.23.26 (an audit): what a loyalty card paid for you - the charge already dropped by it, so it is a saving
# shown on its own, never income (a $10 buy, $2 by the card: -$8, not -$6)
SAVING = {"loyalty"}
# 0.74.23.41 (an audit): categories that are information, not money in or out - never part of a profit / cash sum
NON_CASH = SAVING


def signed(e) -> int:
    """An entry as cash flow: + income, - cost, 0 for information only (a loyalty saving is already in the lower price)."""
    if e.cat in NON_CASH:
        return 0
    return e.cents if e.income else -e.cents
# game offence ids (SCS telemetry fine.offence) -> what the record says
OFFENCES = {"crash": "Crash with another vehicle", "avoid_sleeping": "Hours of service (no sleep)",
            "wrong_way": "Wrong way driving", "speeding_camera": "Speeding (camera)", "no_lights": "Driving without lights",
            "red_signal": "Red light", "speeding": "Speeding", "avoid_weighing": "Bypassed a weigh station",
            "illegal_trailer": "Illegal trailer", "avoid_inspection": "Avoided an inspection",
            "illegal_border_crossing": "Illegal border crossing", "hard_shoulder_violation": "Shoulder driving",
            "damaged_vehicle_usage": "Driving a damaged vehicle", "generic": "Violation"}


@dataclass
class Entry:
    id: str
    cat: str                       # fuel, food, shower, motel, hotel, commodities, misc, fines, toll, ferry, cancel, job_pay, bonus, loyalty
    cents: int                     # always positive; INCOME categories add, the rest cost
    game_time: float | None = None
    day: str | None = None         # calendar date (ISO)
    real: str = ""
    note: str = ""
    source: str = "game"           # game / app / legacy
    city: str | None = None
    state: str | None = None

    @property
    def income(self) -> bool:
        return self.cat in INCOME


@dataclass
class RecordEvent:
    id: str
    kind: str                      # CRASH / CONVICTION
    offence: str
    day: str | None
    city: str | None
    state: str | None
    case: str
    cents: int = 0
    severity: str = ""             # CRASH: NON-INJURY (more later)


@dataclass
class Ledger:
    profile: str
    name: str = ""
    entries: list = field(default_factory=list)
    record: list = field(default_factory=list)
    imported_store: bool = False
    created: int | None = None     # profile creation time: dates every entry (game_calendar)
    trip_start: float | None = None  # 0.73.73: game time the current job began (the trip summary)
    trips: list = field(default_factory=list)   # 0.73.73: the last trips' summaries (newest last)

    # -- files ---------------------------------------------------------------------
    @classmethod
    def load(cls, folder: Path, profile: str, name: str = "") -> "Ledger":
        p = Path(folder) / f"{profile}.json"
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            return cls(profile, d.get("name") or name, [Entry(**e) for e in d.get("entries", [])],
                       [RecordEvent(**r) for r in d.get("record", [])], bool(d.get("imported_store")), d.get("created"),
                       d.get("trip_start"), list(d.get("trips") or []))
        except (OSError, ValueError, TypeError):
            return cls(profile, name)

    def save(self, folder: Path) -> None:
        Path(folder).mkdir(parents=True, exist_ok=True)
        p = Path(folder) / f"{self.profile}.json"
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps({"profile": self.profile, "name": self.name, "imported_store": self.imported_store,
                                   "created": self.created, "trip_start": self.trip_start, "trips": self.trips,
                                   "entries": [asdict(e) for e in self.entries],
                                   "record": [asdict(r) for r in self.record]}, indent=1), encoding="utf-8")
        tmp.replace(p)

    # -- adding ----------------------------------------------------------------------
    def add(self, entry: Entry) -> bool:
        if entry.cents <= 0 or any(e.id == entry.id for e in self.entries):
            return False
        entry.real = entry.real or datetime.now().isoformat(timespec="seconds")
        if entry.day is None:
            from .game_calendar import date_for
            d = date_for(self.created, entry.game_time)
            entry.day = d.isoformat() if d else None
        self.entries.append(entry)
        return True

    def add_record(self, kind: str, offence: str, day: str | None, city, state, cents: int, key: str) -> RecordEvent | None:
        rid = "rec:" + key
        if any(r.id == rid for r in self.record):
            return None
        case = "00" + str(int(hashlib.md5(rid.encode()).hexdigest()[:8], 16) % 10 ** 8).zfill(8)
        ev = RecordEvent(rid, kind, OFFENCES.get(offence, offence or "Violation"), day, city, state, case, cents,
                         "NON-INJURY" if kind == "CRASH" else "")
        self.record.append(ev)
        return ev

    def import_store(self, transactions: dict) -> int:
        """Once per profile: the app's charges made before the ledger existed (marked legacy)."""
        n = 0
        for tx_id, tx in transactions.items():
            n += self.from_store(tx_id, tx, legacy=True)
        self.imported_store = True
        return n

    def from_store(self, tx_id: str, tx: dict, legacy: bool = False) -> int:
        """An app charge (and what a loyalty card paid of it)."""
        n = 0
        if tx.get("status") not in ("applied", "loyalty"):
            return 0                       # not charged (yet): pending, sending, missed - it comes in once settled
        cents = int(tx.get("amount_cents") or 0) if tx.get("status") != "loyalty" else 0
        src = "legacy" if legacy else "app"
        if cents and self.add(Entry("app:" + tx_id, str(tx.get("category") or "misc"), cents, tx.get("game_time"),
                                    None, "", str(tx.get("reason") or ""), src)):
            n += 1
        cover = int(tx.get("loyalty_cents") or 0)
        if cover and self.add(Entry("loy:" + tx_id, "loyalty", cover, tx.get("game_time"), None, "",
                                    str(tx.get("loyalty_note") or "loyalty card"), src)):
            n += 1
        return n

    # -- reading ---------------------------------------------------------------------
    def between(self, start: date | None, end: date | None) -> list[Entry]:
        out = []
        for e in self.entries:
            if start is None or (e.day and start.isoformat() <= e.day <= end.isoformat()):
                out.append(e)
        return out

    @staticmethod
    def totals(entries: list[Entry]) -> dict:
        spent = sum(e.cents for e in entries if not e.income and e.cat not in SAVING)
        earned = sum(e.cents for e in entries if e.income)
        saved = sum(e.cents for e in entries if e.cat in SAVING)
        by_cat: dict[str, int] = {}
        for e in entries:
            by_cat[e.cat] = by_cat.get(e.cat, 0) + e.cents
        return {"spent": spent, "earned": earned, "net": earned - spent, "saved": saved, "by_cat": by_cat}

    def trip(self, start, end, note: str = "", km: float | None = None, outcome: str = "delivered") -> dict:
        """0.73.73: what one job earned and cost, from its start to its end (game minutes); kept in ``trips``."""
        inside = [e for e in self.entries if isinstance(e.game_time, (int, float)) and isinstance(start, (int, float))
                  and isinstance(end, (int, float)) and start <= e.game_time <= end]
        t = self.totals(inside)
        costs = {c: v for c, v in t["by_cat"].items() if c not in INCOME and c not in SAVING}
        miles = round(km * 0.621371, 1) if isinstance(km, (int, float)) and km > 0 else None
        rec = {"start": start, "end": end, "note": note, "outcome": outcome, "earned": t["earned"], "spent": t["spent"],
               "net": t["net"], "costs": costs, "miles": miles,
               "per_mile": round(t["net"] / 100 / miles, 2) if miles else None}
        self.trips = (self.trips + [rec])[-200:]
        return rec

    def eligibility(self, today: date | None) -> str:
        """ELIGIBLE / WARNING (3+ events in the last 365 days) / SUSPENDED (6+)."""
        if today is None:
            return "ELIGIBLE"
        since = (today - timedelta(days=365)).isoformat()
        n = sum(1 for r in self.record if r.day and r.day >= since)
        return "SUSPENDED" if n >= 6 else "WARNING" if n >= 3 else "ELIGIBLE"

    def csv_text(self) -> str:
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["date", "game_time", "category", "type", "amount_usd", "note", "source", "city", "state", "id"])
        for e in sorted(self.entries, key=lambda e: (e.day or "", e.game_time or 0)):
            w.writerow([e.day or "", e.game_time if e.game_time is not None else "", e.cat,
                        "income" if e.income else "saving" if e.cat in SAVING else "expense", f"{e.cents / 100:.2f}",
                        e.note, e.source,
                        e.city or "", e.state or "", e.id])
        return buf.getvalue()
