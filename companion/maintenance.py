"""0.65: maintenance by the truck's real configuration (the player's call,  phase A).

The game's wear rates are the same for every truck (def/damage_data.sii, no per-brand key), so the difference between
a Volvo D13 / I-Shift and a Cascadia DD15 / DT12 lives here: service items with the manufacturer's intervals for
that engine / gearbox family, counted on the truck's own odometer. The brand itself stays neutral (no
comparable data says one brand wears faster).

Engine and gearbox come from the save (cab_detect: /def/vehicle/truck/<model>/engine|transmission/<unit>.sii).
Intervals in miles, linehaul. Sources: Cummins X15 2024 oil 60k (normal), PACCAR MX-13 2021 oil 75k
(<20 % idle), Volvo I-Shift oil 500k, Eaton Endurant 750k, Detroit DPF 300-400k. Marked "est" = no source in hand:
a careful estimate, editable through the interval scale.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

KM_PER_MI = 1.609344

# (regex on the engine unit / name, family, oil interval mi, has a DPF)
ENGINES = [
    (r"x15", "Cummins X15", 60_000, True),                     # X15 EPA2024, normal duty
    (r"isx|x12", "Cummins ISX / X12", 50_000, True),           # est (0.74.23.41, an audit: not the X15's 60k)
    (r"mx[-_]?1[13]", "PACCAR MX", 75_000, True),
    (r"dd1[3-6]", "Detroit DD", 50_000, True),                 # est
    (r"mp[78]", "Mack MP", 50_000, True),                      # est
    (r"\bd1[13]|d13|d11|volvo", "Volvo D13", 50_000, True),    # est
    (r"a26|n13|maxx", "Navistar A26", 50_000, True),           # est
    (r"cat|c1[35]|3406|c-?15", "Caterpillar", 15_000, False),  # est, pre-2010 engines: no DPF
    (r"series[_ ]?60|s60|60_", "Detroit Series 60", 15_000, False),  # est
    (r"electric|battery|\bev\b", "Electric", 0, False),
]
# (regex on the gearbox unit / name, family, gearbox oil interval mi)
GEARBOXES = [
    (r"i[-_]?shift|mdrive|m[-_]?drive", "Volvo I-Shift / Mack mDRIVE", 500_000),
    (r"endurant", "Eaton Endurant", 750_000),
    (r"dt12", "Detroit DT12", 500_000),                         # est
    (r"allison", "Allison", 150_000),                           # est
    (r"ultra|fuller|eaton|rto|18|13|10", "Eaton Fuller", 250_000),  # est
]
DPF_MI = 350_000
BRAKES_MI = 250_000                                             # est, linehaul
COST = {"oil": 450, "gearbox": 650, "dpf": 550, "brakes": 1400}  # USD, est (parts + shop labor)


def family(text: str | None, table) -> tuple:
    t = (text or "").lower()
    for row in table:
        if re.search(row[0], t):
            return row[1:]
    return None


def items_for(engine: str | None, gearbox: str | None) -> dict[str, int]:
    """Service items and their intervals (miles) for this configuration; unknown parts get the careful default."""
    # 0.74.23.41 (an audit): an unknown engine gets the careful oil interval, but no DPF item - we can't know
    # it has one
    e = family(engine, ENGINES) or ("Unknown engine", 50_000, False)
    g = family(gearbox, GEARBOXES) or ("Unknown gearbox", 250_000)
    out = {}
    if e[1]:
        out["oil"] = e[1]
    out["gearbox"] = g[1]
    if e[2]:
        out["dpf"] = DPF_MI
    out["brakes"] = BRAKES_MI
    return out


@dataclass
class MaintConfig:
    enabled: bool = True
    scale: int = 100            # % of the intervals (50 = twice as often)
    costs: bool = True          # a service is charged to the Ledger
    remind: bool = True         # notification when due / overdue

    def clean(self) -> "MaintConfig":
        self.scale = max(50, min(200, int(self.scale)))
        return self


ENGINE_ITEMS = ("oil", "dpf")       # 0.74.23.41 (an audit): what an engine swap resets - nothing else
GEARBOX_ITEMS = ("gearbox",)


def vehicle_id(profile, plate, model) -> str:
    """0.74.23.41 (an audit): one service book per truck and profile - profile|plate, or profile|model:<model>
    when the save gave no plate yet (then two identical trucks of one profile share a book, and the key says so)."""
    return f"{profile or '?'}|{plate}" if plate else f"{profile or '?'}|model:{model or '?'}"


@dataclass
class Maintenance:
    config: MaintConfig = field(default_factory=MaintConfig)
    # vehicle id -> {"model", "engine", "gearbox", "last": {item: {"odo": km, "known": bool}}, "told": {}}
    trucks: dict = field(default_factory=dict)

    @staticmethod
    def key(model, engine, gearbox) -> str:
        """The book key before 0.74.23.41 (model|engine|gearbox), kept to carry old books over once."""
        return f"{model or '?'}|{engine or '?'}|{gearbox or '?'}"

    def _truck(self, vid, model, engine, gearbox, odo_km) -> dict:
        t = self.trucks.get(vid)
        if t is None:
            t = {"model": model, "engine": engine, "gearbox": gearbox, "last": {}, "told": {}}
            old = self.trucks.pop(self.key(model, engine, gearbox), None)      # an old shared book: carried over,
            if old:                                                            # its dates of unknown provenance
                t["last"] = {i: {"odo": float(v), "known": False} for i, v in (old.get("last") or {}).items()
                             if isinstance(v, (int, float))}
            self.trucks[vid] = t
        for part, items in (("engine", ENGINE_ITEMS), ("gearbox", GEARBOX_ITEMS)):
            now = engine if part == "engine" else gearbox
            if now and t.get(part) and t[part] != now:                         # D02: a swap renews that part only
                for item in items:
                    t["last"][item] = {"odo": float(odo_km), "known": True}
                    t["told"].pop(item, None)
            if now:
                t[part] = now
        for item, v in list(t["last"].items()):
            if isinstance(v, (int, float)):
                t["last"][item] = {"odo": float(v), "known": False}
        return t

    def status(self, vid, model, engine, gearbox, odo_km) -> list[dict]:
        """Every item: interval, miles since the last service, state ok / due / overdue, or unknown (D03): first seen
        by the app, no service on the book - counted from that day, said so, until it is due anyway."""
        if not isinstance(odo_km, (int, float)) or odo_km <= 0:
            return []
        t = self._truck(vid, model, engine, gearbox, odo_km)
        out = []
        for item, every in items_for(engine, gearbox).items():
            rec = t["last"].setdefault(item, {"odo": float(odo_km), "known": False})
            every_mi = every * self.config.clean().scale / 100
            since = max(0.0, (odo_km - rec["odo"]) / KM_PER_MI)
            if since >= every_mi * 1.1:
                state = "overdue"
            elif since >= every_mi:
                state = "due"
            else:
                state = "ok" if rec.get("known") else "unknown"
            out.append({"item": item, "every_mi": round(every_mi), "since_mi": round(since), "state": state,
                        "left_mi": round(every_mi - since), "cost": COST.get(item, 0), "known": bool(rec.get("known"))})
        return out

    def news(self, vid, model, engine, gearbox, odo_km) -> list[dict]:
        """Items that just became due or overdue (each said once per state)."""
        out = []
        for s in self.status(vid, model, engine, gearbox, odo_km):
            told = self.trucks[vid]["told"]
            if s["state"] in ("due", "overdue") and told.get(s["item"]) != s["state"]:
                told[s["item"]] = s["state"]
                out.append(s)
        return out

    def serviced(self, vid, model, engine, gearbox, item, odo_km) -> int:
        """The item was done now; returns its cost (0 when costs are off)."""
        t = self._truck(vid, model, engine, gearbox, odo_km)
        t["last"][item] = {"odo": float(odo_km), "known": True}
        t["told"].pop(item, None)
        return COST.get(item, 0) if self.config.costs else 0

    def overdue(self, vid, model, engine, gearbox, odo_km) -> list[str]:
        return [s["item"] for s in self.status(vid, model, engine, gearbox, odo_km) if s["state"] == "overdue"]

    def save(self, path: Path) -> None:
        tmp = Path(path).with_suffix(".tmp")
        tmp.write_text(json.dumps({"trucks": self.trucks}), encoding="utf-8")
        tmp.replace(path)

    @classmethod
    def load(cls, path: Path, config: MaintConfig | None = None) -> "Maintenance":
        m = cls(config or MaintConfig())
        try:
            m.trucks = json.loads(Path(path).read_text(encoding="utf-8")).get("trucks") or {}
        except (OSError, ValueError):
            pass
        return m
