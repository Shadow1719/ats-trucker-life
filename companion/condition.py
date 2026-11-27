"""0.39: the driver's body after the night (brief 2026-10-09, section 1; defaults from docs/research/driver_condition_2026-10.md).

* Sleeping is always free and never blocked. Its quality depends on where: a day cab's seat 50 %, a sleeper (or a
  motel) 100 %; editable. A bad night gives a penalty; bad nights stack (50 -> 70 -> cap 80 %); one good night
  clears everything.
* The driving day after a bad night needs stretch breaks: every ``break_every`` game minutes of driving (fewer
  minutes at a higher penalty). A break = truck stopped with the parking brake on for ``break_seconds`` real
  seconds (about 5 game minutes, as the ergonomics sources recommend).
* Missing a break (soft mode, the only one for now): the back pain turns severe and the driver complains more.
  The hardcore mode (earlier in-game fatigue through player.driving_time) waits for the in-game check of the
  player finder; it is not built.
* Events for sounds / toasts: wake_bad_sleep, wake_good_sleep (first time the truck rolls after the sleep),
  stretch_break_due (shortly before a break is due), stretch_break_done, pain_back / pain_legs (now and then while
  the penalty lasts; more often when severe), missed (a break was skipped).
"""
from __future__ import annotations

import random
from dataclasses import asdict, dataclass, field


@dataclass
class ConditionConfig:
    enabled: bool = True
    quality: dict = field(default_factory=lambda: {"daycab": 50, "small_sleeper": 100, "big_sleeper": 100,
                                                   "unknown": 100, "motel": 100})
    stack: list = field(default_factory=lambda: [50, 70, 80])       # penalty after 1, 2, 3+ bad nights
    break_every: int = 120          # game minutes of driving between breaks at the first penalty step
    break_every_min: int = 90       # ... at the cap
    break_seconds: int = 90         # real seconds stopped with the parking brake on
    due_warning: int = 15           # game minutes before the break: "stretch break due"
    grace: int = 30                 # game minutes late before a break counts as missed
    complain_minutes: int = 20      # real minutes between complaints on average (half that when severe)

    @classmethod
    def defaults(cls) -> "ConditionConfig":
        return cls()

    @classmethod
    def from_dict(cls, d: dict | None) -> "ConditionConfig":
        c = cls()
        for k, v in (d or {}).items():
            if hasattr(c, k):
                setattr(c, k, v)
        return c


class Condition:
    def __init__(self, config: ConditionConfig | None = None, rng: random.Random | None = None):
        self.config = config or ConditionConfig()
        self.rng = rng or random.Random()
        self.bad_nights = 0
        self.penalty = 0                 # % of rest lost, 0 = fine
        self.where = ""                  # where the last night was (cab type)
        self.driven = 0.0                # game minutes driven since the last break (or the sleep)
        self.missed = 0                  # breaks skipped since the sleep
        self.wake: str | None = None     # "bad" / "good": said when the truck first rolls
        self.stopped_real = 0.0
        self.break_done = False          # this stop already counted
        self.due_said = False
        self.missed_said = False
        self.last_game: float | None = None
        self.last_real: float | None = None
        self.next_complaint: float | None = None

    # -- state -----------------------------------------------------------------------
    @property
    def severe(self) -> bool:
        return self.missed > 0

    def interval(self) -> int:
        c = self.config
        if not self.penalty:
            return 0
        lo, hi = (c.stack[0], c.stack[-1]) if c.stack else (50, 80)
        k = 0.0 if hi <= lo else max(0.0, min(1.0, (self.penalty - lo) / (hi - lo)))
        return int(round(c.break_every - k * (c.break_every - c.break_every_min)))

    def minutes_left(self) -> int | None:
        iv = self.interval()
        return None if not iv else int(round(iv - self.driven))

    # -- events ----------------------------------------------------------------------
    def on_sleep(self, cab: str | None, where: str | None = None, illegal_quality: int | None = None) -> None:
        """A rest that started a new driving day. ``cab``: daycab / small_sleeper / big_sleeper / unknown;
        ``where`` = "motel" when the app knows the driver paid for a room, "illegal" (0.41) when he slept on a full
        lot's ramp / shoulder: the worse of the cab's quality and ``illegal_quality``."""
        place = where or cab or "unknown"
        q = int((self.config.quality or {}).get(place if where != "illegal" else (cab or "unknown"), 100))
        if where == "illegal" and illegal_quality is not None:
            q = min(q, int(illegal_quality))
        self.where = place
        if q < 100:
            self.bad_nights += 1
            st = self.config.stack or [50]
            self.penalty = int(st[min(self.bad_nights, len(st)) - 1])
            self.wake = "bad"
        else:
            self.bad_nights, self.penalty, self.missed = 0, 0, 0
            self.wake = "good"
        self.driven, self.due_said, self.missed_said = 0.0, False, False
        self.missed = 0 if q >= 100 else self.missed
        self.next_complaint = None

    def tick(self, now: float, game_time, speed, parking_brake: bool = False, paused: bool = False) -> list[str]:
        """``now`` real seconds. Returns the events of this moment."""
        out: list[str] = []
        c = self.config
        if not c.enabled or not isinstance(game_time, (int, float)) or game_time <= 0:
            self.last_game, self.last_real = None, now
            return out
        d_real = 0.0 if self.last_real is None else max(0.0, min(5.0, now - self.last_real))
        self.last_real = now
        d_game = 0.0
        if self.last_game is not None and 0 < game_time - self.last_game < 60:
            d_game = game_time - self.last_game
        self.last_game = game_time
        if paused:
            return out
        moving = isinstance(speed, (int, float)) and abs(speed) > 0.5
        if moving:
            if self.wake:
                out.append(f"wake_{self.wake}_sleep")
                self.wake = None
            self.stopped_real, self.break_done = 0.0, False
            if self.penalty:
                self.driven += d_game
        elif parking_brake:
            self.stopped_real += d_real
            if self.penalty and not self.break_done and self.stopped_real >= c.break_seconds:
                self.break_done = True
                if self.driven >= max(10, c.due_warning):          # a real break, not a stop right after one
                    out.append("stretch_break_done")
                self.driven, self.due_said, self.missed_said = 0.0, False, False
        iv = self.interval()
        if iv and moving:
            if not self.due_said and self.driven >= iv - c.due_warning:
                self.due_said = True
                out.append("stretch_break_due")
            if not self.missed_said and self.driven >= iv + c.grace:
                self.missed_said = True
                self.missed += 1
                out.append("missed")
            every = max(1.0, c.complain_minutes * (0.5 if self.severe else 1.0)) * 60
            if self.next_complaint is None:
                self.next_complaint = now + self.rng.uniform(0.5, 1.5) * every
            elif now >= self.next_complaint:
                self.next_complaint = now + self.rng.uniform(0.5, 1.5) * every
                out.append("pain_legs" if self.driven >= iv and self.rng.random() < 0.5 else "pain_back")
        return out

    # -- what the panel shows ----------------------------------------------------------
    def status(self) -> dict:
        """{"title": str|None, "level": "bad"/"warn"/"ok", "issues": [...]}: one entry per active cause with the body
        zone it marks (back / legs), its severity and a short value."""
        issues = []
        if self.penalty:
            issues.append({"cause": "slept_seat", "zone": "back", "level": "bad",
                           "effect": "back_severe" if self.severe else "back_pain", "value": f"-{self.penalty}%"})
            left = self.minutes_left()
            if left is not None:
                late = left < 0
                issues.append({"cause": "stretch_missed" if late else "stretch_due", "zone": "legs",
                               "level": "bad" if late or self.severe else "warn", "effect": "stiff_legs",
                               "value": ("+" if late else "") + f"{abs(left) // 60}:{abs(left) % 60:02d}"})
        title = f"BAD SLEEP -{self.penalty}%" if self.penalty else None
        level = "bad" if self.penalty else "ok"
        return {"title": title, "level": level, "issues": issues}

    def to_dict(self) -> dict:
        return {"bad_nights": self.bad_nights, "penalty": self.penalty, "where": self.where, "driven": self.driven,
                "missed": self.missed, "wake": self.wake}

    def load(self, d: dict | None) -> None:
        for k, v in (d or {}).items():
            if k in ("bad_nights", "penalty", "where", "driven", "missed", "wake"):
                setattr(self, k, v)

    def config_dict(self) -> dict:
        return asdict(self.config)
