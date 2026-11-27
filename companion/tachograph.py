"""Native tachograph (hours of service) computed from telemetry.

Replaces the third-party "Simple Tachograph": same limits (driving per day /
week / two weeks, minimum daily and weekly rest, shift and week length), the
same USA / EU presets, and a speed warning - but drawn in our own window.

Model (all times are in-game minutes):
* driving  = the game clock advanced by a normal tick (<= ``MAX_TICK``) while the
  truck moved faster than ``MOVING_MPS``;
* rest     = everything else, including clock jumps (sleeping, ferry, train);
* a continuous rest >= ``day_rest`` starts a new day (daily driving resets);
* a continuous rest >= ``week_rest`` is a restart (weekly driving resets);
* weekly / two-week totals also only count driving inside the last
  ``week_length`` / 2 x ``week_length`` minutes (rolling window);
* the clock going backwards (an older save was loaded) drops the driving
  recorded after the new time.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .ui_util import atomic_write_json

MOVING_MPS = 0.5
MAX_TICK = 5
SLEEP_JUMP = 60                 # 0.64.3: game minutes in one tick = a sleep / ferry, never "on duty"

PRESETS = {
    "USA": dict(day_drive=660, week_drive=4200, two_weeks_drive=8400, day_rest=600, week_rest=2040,
                shift_length=1440, week_length=11520),
    "EU": dict(day_drive=540, week_drive=3360, two_weeks_drive=5400, day_rest=660, week_rest=2700,
               shift_length=1440, week_length=10080),
}
LIMIT_KEYS = tuple(PRESETS["USA"])


@dataclass
class TachoConfig:
    day_drive: int = 660
    week_drive: int = 4200
    two_weeks_drive: int = 8400
    day_rest: int = 600
    week_rest: int = 2040
    shift_length: int = 1440
    week_length: int = 11520
    show_remaining: bool = True
    speed_warning: bool = True
    speed_tolerance_kmh: int = 5
    announce_speed_limit: bool = True
    voice: bool = True
    hotkey: str = "`"

    def apply_preset(self, name: str) -> None:
        for k, v in PRESETS[name].items():
            setattr(self, k, v)


@dataclass
class Tachograph:
    config: TachoConfig = field(default_factory=TachoConfig)
    intervals: list = field(default_factory=list)   # [[start, end], ...] driving, merged
    day_reset_at: float | None = None
    week_reset_at: float | None = None
    rest_since: float | None = None
    last_time: float | None = None
    load_seen: bool = False
    job_key: str | None = None     # quick job the current driving day belongs to

    # -- feeding -----------------------------------------------------------
    def update(self, game_time, speed_mps, paused: bool = False, working: bool = False) -> None:
        """working = 0.57 duty status On duty / Yard (not driving): with the rest rule on, that time is not rest."""
        if not isinstance(game_time, (int, float)) or isinstance(game_time, bool):
            return
        t = float(game_time)
        if t <= 0:   # the game reports time 0 for a few seconds while a save loads
            self.load_seen = True
            return
        if self.last_time is None:
            self.last_time, self.rest_since = t, t
            return
        dt = t - self.last_time
        if dt < 0:  # an older save was loaded: forget what happened "after" it
            self.intervals = [[s, min(e, t)] for s, e in self.intervals if s < t]
            for name in ("day_reset_at", "week_reset_at"):
                if getattr(self, name) is not None and getattr(self, name) > t:
                    setattr(self, name, None)
            self.last_time, self.rest_since = t, t
            return
        if dt == 0:
            return
        moving = isinstance(speed_mps, (int, float)) and abs(speed_mps) > MOVING_MPS and not paused
        if moving and dt <= MAX_TICK:
            if self.rest_since is not None:
                self._close_rest(self.last_time)
            if self.intervals and abs(self.intervals[-1][1] - self.last_time) < 1e-6:
                self.intervals[-1][1] = t
            else:
                self.intervals.append([self.last_time, t])
        elif working and not moving and dt < SLEEP_JUMP:
            # 0.64.3: a long clock jump (the game's sleep, a ferry) is rest even when the status was left on
            # "On duty" - two 10 h sleeps did not reset the hours (a test PC 2026-10-16)
            if self.rest_since is not None:
                self._close_rest(self.last_time)
        elif self.rest_since is None:
            self.rest_since = self.last_time
        self.last_time = t

    def new_day(self, at: float | None = None) -> None:
        """Start a fresh driving day at ``at`` (default: now), e.g. when a new quick job began.
        Weekly and two-week totals are kept."""
        if self.last_time is None:
            return
        start = at if isinstance(at, (int, float)) and 0 < at <= self.last_time else self.last_time
        self.day_reset_at = start
        if self.rest_since is not None:
            self.rest_since = max(self.rest_since, start)

    def on_job(self, job_key: str | None, job_start: float | None = None) -> bool:
        """Quick jobs: a different job than the remembered one starts a new driving day
        (from the job's start). The same job after a reload keeps the day. Returns True on reset."""
        if not job_key or job_key == self.job_key:
            return False
        first = self.job_key is None
        self.job_key = job_key
        if first:            # nothing remembered yet: just learn the current job
            return False
        self.new_day(job_start)
        return True

    def _close_rest(self, end: float) -> None:
        rest = end - self.rest_since
        if rest >= self.config.week_rest:
            self.week_reset_at = self.day_reset_at = end
        elif rest >= self.config.day_rest:
            self.day_reset_at = end
        self.rest_since = None

    # -- reading -----------------------------------------------------------
    def _driven_since(self, start: float | None, now: float) -> float:
        lo = start if start is not None else float("-inf")
        return sum(max(0.0, min(e, now) - max(s, lo)) for s, e in self.intervals if e > lo)

    def status(self) -> dict:
        c, now = self.config, self.last_time
        if now is None:
            return {"known": False}
        rest = (now - self.rest_since) if self.rest_since is not None else 0.0
        day_start, week_start = self.day_reset_at, self.week_reset_at
        if rest >= c.week_rest:
            day_start = week_start = now
        elif rest >= c.day_rest:
            day_start = now
        week_window = now - c.week_length
        week_from = max(week_start, week_window) if week_start is not None else week_window
        day = self._driven_since(day_start, now)
        week = self._driven_since(week_from, now)
        two = self._driven_since(now - 2 * c.week_length, now)
        return {
            "known": True, "now": now, "resting": self.rest_since is not None, "rest": rest,
            "day": day, "day_max": c.day_drive, "week": week, "week_max": c.week_drive,
            "two_weeks": two, "two_weeks_max": c.two_weeks_drive,
            "day_rest_needed": c.day_rest, "week_rest_needed": c.week_rest,
            "drive_left": max(0.0, min(c.day_drive - day, c.week_drive - week, c.two_weeks_drive - two)),
            "drive_left_signed": min(c.day_drive - day, c.week_drive - week, c.two_weeks_drive - two),
            "since_day_start": now - (day_start if day_start is not None else self._first(now)),
            "since_week_start": now - (week_start if week_start is not None else self._first(now)),
        }

    def _first(self, now: float) -> float:
        return self.intervals[0][0] if self.intervals else now

    def speeding(self, speed_mps, limit_mps) -> bool:
        if not self.config.speed_warning or not isinstance(speed_mps, (int, float)) or not isinstance(limit_mps, (int, float)):
            return False
        if limit_mps <= 0:
            return False
        return abs(speed_mps) * 3.6 > limit_mps * 3.6 + self.config.speed_tolerance_kmh

    # -- persistence -------------------------------------------------------
    def to_dict(self) -> dict:
        keep_from = (self.last_time or 0) - 2 * self.config.week_length
        return {"schema": 1, "config": self.config.__dict__,
                "intervals": [i for i in self.intervals if i[1] >= keep_from],
                "day_reset_at": self.day_reset_at, "week_reset_at": self.week_reset_at,
                "rest_since": self.rest_since, "last_time": self.last_time, "job_key": self.job_key}

    def save(self, path: Path) -> None:
        atomic_write_json(Path(path), self.to_dict())

    @classmethod
    def load(cls, path: Path) -> "Tachograph":
        try:
            d = json.loads(Path(path).read_text(encoding="utf-8"))
            cfg = TachoConfig(**{k: v for k, v in d.get("config", {}).items() if k in TachoConfig.__dataclass_fields__})
            return cls(cfg, [list(i) for i in d.get("intervals", [])], d.get("day_reset_at"), d.get("week_reset_at"),
                       d.get("rest_since"), d.get("last_time"), False, d.get("job_key"))
        except (OSError, ValueError, TypeError):
            return cls()


def hm(minutes) -> str:
    m = max(0, int(round(minutes or 0)))
    return f"{m // 60}:{m % 60:02d}"
