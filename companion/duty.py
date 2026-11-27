"""0.57: duty status, like a US ELD - Off duty / Sleeper berth / On duty (not driving) / Driving, plus Yard move,
Personal conveyance and the Pre-trip inspection.

Driving is never chosen by hand: the truck moving is driving. The driver picks what the truck NOT moving means:
* off / sleeper       rest (the tachograph counts it toward the 10-h break)
* on                  working, not driving (loading, fuelling, paperwork): with ``on_duty_breaks_rest`` it is not rest
* yard                on duty; the truck may move in a yard up to ``yard_kmh`` - faster for ``yard_grace_s`` real
                      seconds ends the yard move (status On duty, the movement is driving again)
* pc                  personal conveyance: driving off duty, only without a job (a job starts -> it ends)
* pre-trip            on duty for ``pretrip_min``-``pretrip_max`` game minutes (random each time, like a real walk-around:
                      a known truck goes faster); walked on foot (the Mechanical addon's inspection book),
                      the minutes not walked are skipped

The log keeps [start, end, status] in game minutes for two weeks; the paper-log rows come from ROW.
"""
from __future__ import annotations

import json
import random
from dataclasses import asdict, dataclass, field
from pathlib import Path

MANUAL = ("off", "sleeper", "on", "yard", "pc")
ROW = {"off": "off", "pc": "off", "sleeper": "sleeper", "driving": "driving", "on": "on", "yard": "on", "pretrip": "on"}
REST = {"off", "sleeper", "pc"}
MOVING_MPS = 0.5
KEEP = 2 * 11520                  # two US weeks of log
SLEEP_JUMP = 60                   # 0.64.3: game minutes in one tick, standing = the game's sleep


@dataclass
class DutyConfig:
    enabled: bool = True
    on_duty_breaks_rest: bool = True      # real rule: work that is not driving is not rest
    yard_enabled: bool = True
    pretrip_enabled: bool = True          # the key + the button
    pretrip_stretch: bool = True          # walking round the truck: no longer stiff
    yard_kmh: float = 20.0
    yard_grace_s: float = 5.0
    pretrip_min: int = 10
    pretrip_max: int = 30
    pretrip_risk: bool = True             # a check without a pre-trip today may find a defect
    pretrip_risk_pct: float = 50.0
    pc_enabled: bool = True
    pretrip_key: str = "backspace"        # the app's own hotkey, only while ATS is the window in front
    # 0.71: walk-around - the same key gets you out of the cab and back in (2026-11-07: the only pre-trip; the quick
    # 20 s walk-through is gone - the maintainer: "Scoatem pretripul vechi")
    walk_enter: bool = True               # Enter too: the game's use first (refuel, service...), then the walk
    walk_eye: float = 1.75                # m above the ground
    walk_speed: float = 1.4               # m/s at most
    walk_radius: float = 150.0            # m from the truck / trailer (0.74.26: a gas station's building; 25 m without the walk physics)
    walk_collide: bool = True             # never inside the truck / trailer
    walk_bob: bool = True                 # a small head bob while walking
    walk_door: bool = True                # back in only at the driver's door
    walk_door_m: float = 3.0
    walk_physics: bool = True             # 0.73.30: the game's own ground + walls (PhysX); on since 2026-11-09
    sleep_enabled: bool = True            # 0.65.5: sleep anywhere (the key + the button)
    sleep_hours: int = 10                 # the full break by default
    sleep_key: str = "\\"                 # the app's own hotkey, only while ATS is the window in front
    sleep_key_v: int = 0                  # 0.69.12: 1 = the old End default moved to \ (End clashed with a mod's key)

    def clean(self) -> "DutyConfig":
        self.yard_kmh = max(5.0, min(40.0, float(self.yard_kmh)))
        self.yard_grace_s = max(1.0, min(30.0, float(self.yard_grace_s)))
        lo, hi = sorted((int(self.pretrip_min), int(self.pretrip_max)))
        self.pretrip_min, self.pretrip_max = max(5, min(60, lo)), max(5, min(60, hi))
        self.pretrip_risk_pct = max(0.0, min(100.0, float(self.pretrip_risk_pct)))
        from .hotkey import key_to_vk
        self.pretrip_key = str(self.pretrip_key or "backspace").strip().lower()
        if key_to_vk(self.pretrip_key) is None:
            self.pretrip_key = "backspace"
        self.walk_eye = max(1.2, min(2.2, float(self.walk_eye)))
        self.walk_speed = max(0.5, min(3.0, float(self.walk_speed)))
        self.walk_radius = max(5.0, min(300.0, float(self.walk_radius)))
        self.walk_door_m = max(1.0, min(10.0, float(self.walk_door_m)))
        self.sleep_hours = max(1, min(14, int(self.sleep_hours)))
        self.sleep_key = str(self.sleep_key or "\\").strip().lower()
        if int(self.sleep_key_v or 0) < 1:
            if self.sleep_key == "end":
                self.sleep_key = "\\"
            self.sleep_key_v = 1
        if key_to_vk(self.sleep_key) is None or self.sleep_key == self.pretrip_key:
            self.sleep_key = "\\"
        return self


@dataclass
class Duty:
    config: DutyConfig = field(default_factory=DutyConfig)
    manual: str = "off"
    log: list = field(default_factory=list)          # [[start, end, status], ...]
    last_time: float | None = None
    pretrip_at: float | None = None
    yard_over_since: float | None = None             # real seconds (monotonic) the yard limit has been exceeded

    # -- choosing ------------------------------------------------------------------------------------------------
    def set(self, status: str, job_on: bool = False) -> str | None:
        """The driver picks a status. Returns None when done, else why not (an i18n key)."""
        if status not in MANUAL:
            return "duty_bad"
        if status == "yard" and not self.config.yard_enabled:
            return "duty_yard_off"
        if status == "pc" and not self.config.pc_enabled:
            return "duty_pc_off"
        if status == "pc" and job_on:
            return "duty_pc_job"
        self.manual = status
        self.yard_over_since = None
        return None

    # -- feeding (once a second) ----------------------------------------------------------------------------------
    def status_now(self, speed_mps, job_on: bool) -> str:
        moving = isinstance(speed_mps, (int, float)) and abs(speed_mps) > MOVING_MPS
        if not moving:
            return self.manual
        if self.manual == "yard":
            return "yard"
        if self.manual == "pc" and not job_on:
            return "pc"
        return "driving"

    def update(self, game_time, speed_mps, job_on: bool = False, paused: bool = False, now: float = 0.0) -> list:
        """Returns events: ("yard_end", km/h) / ("pc_end", None)."""
        events = []
        if not isinstance(game_time, (int, float)) or game_time <= 0 or paused:
            return events
        kmh = abs(speed_mps) * 3.6 if isinstance(speed_mps, (int, float)) else 0.0
        if self.manual == "yard":
            if kmh > self.config.yard_kmh:
                if self.yard_over_since is None:
                    self.yard_over_since = now
                elif now - self.yard_over_since >= self.config.yard_grace_s:
                    self.manual, self.yard_over_since = "on", None
                    events.append(("yard_end", round(kmh)))
            else:
                self.yard_over_since = None
        if self.manual == "pc" and job_on:
            self.manual = "off"
            events.append(("pc_end", None))
        status = self.status_now(speed_mps, job_on)
        t = float(game_time)
        if self.last_time is None or t < self.last_time:          # first tick / an older save was loaded
            self.log = [e for e in self.log if e[0] < t]
            if self.log and self.log[-1][1] > t:
                self.log[-1][1] = t
            self.last_time = t
            return events
        if t - self.last_time >= SLEEP_JUMP and status not in ("driving", "off", "sleeper"):
            # 0.64.3: the game's sleep (a long clock jump, standing) while the status was left on On duty / Yard /
            # PC: the driver went to bed - log it as sleeper berth and stay there until he picks something else
            status = self.manual = "sleeper"
            events.append(("slept", round(t - self.last_time)))
        if self.log and self.log[-1][2] == status and abs(self.log[-1][1] - self.last_time) < 1e-6:
            self.log[-1][1] = t
        elif t > self.last_time:
            self.log.append([self.last_time, t, status])
        self.last_time = t
        lo = t - KEEP
        self.log = [e for e in self.log if e[1] >= lo]
        return events

    def working(self) -> bool:
        """Not driving and not resting: counts against the rest when ``on_duty_breaks_rest``."""
        return self.config.enabled and self.config.on_duty_breaks_rest and self.manual in ("on", "yard")

    # -- pre-trip -------------------------------------------------------------------------------------------------
    def pretrip_minutes(self, rng: random.Random | None = None) -> int:
        c = self.config.clean()
        return (rng or random).randint(c.pretrip_min, c.pretrip_max)

    def pretrip_done(self, game_time) -> None:
        self.pretrip_at = float(game_time) if isinstance(game_time, (int, float)) else self.last_time

    def pretrip_today(self, game_time, window: float = 840) -> bool:
        """A pre-trip inside the last 14 h (one duty day)."""
        return (self.pretrip_at is not None and isinstance(game_time, (int, float))
                and -60 <= game_time - self.pretrip_at <= window)    # 0.64.3: the skip may not have landed yet

    # -- reading --------------------------------------------------------------------------------------------------
    def day_rows(self, now) -> dict:
        """The in-game calendar day so far as paper-log rows: {"off": [[a, b], ...], ...} in minutes from midnight,
        and the totals per row."""
        out = {"off": [], "sleeper": [], "driving": [], "on": []}
        if not isinstance(now, (int, float)):
            return {"rows": out, "totals": {k: 0 for k in out}}
        mid = now - now % 1440
        for s, e, st in self.log:
            if e > mid and s < now:
                out[ROW.get(st, "off")].append([max(s, mid) - mid, min(e, now) - mid])
        return {"rows": out, "totals": {k: round(sum(b - a for a, b in v)) for k, v in out.items()}}

    def to_dict(self) -> dict:
        return {"schema": 1, "config": asdict(self.config), "manual": self.manual, "log": self.log,
                "last_time": self.last_time, "pretrip_at": self.pretrip_at}

    @classmethod
    def from_dict(cls, d: dict) -> "Duty":
        cfg = DutyConfig(**{k: v for k, v in (d.get("config") or {}).items() if k in DutyConfig.__dataclass_fields__})
        out = cls(config=cfg.clean())
        out.manual = d.get("manual") if d.get("manual") in MANUAL else "off"
        out.log = [list(e) for e in d.get("log") or [] if isinstance(e, (list, tuple)) and len(e) == 3]
        out.last_time, out.pretrip_at = d.get("last_time"), d.get("pretrip_at")
        return out

    def save(self, path: Path) -> None:
        from .ui_util import atomic_write_json
        atomic_write_json(Path(path), self.to_dict())

    @classmethod
    def load(cls, path: Path) -> "Duty":
        try:
            return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            return cls()


def defect_found(rng: random.Random, pretrip_today: bool, worst_pct, config: DutyConfig) -> bool:
    """At a check (police stop, roadside inspection): without a pre-trip today a worn part may be written up."""
    if not config.pretrip_risk or pretrip_today or not isinstance(worst_pct, (int, float)) or worst_pct < 3:
        return False
    return rng.random() * 100 < config.pretrip_risk_pct
