"""Hours-of-service enforcement: you only pay when somebody actually checks you.

Two ways to get checked:
* a roadside inspection (DOT / police): while you drive over your hours, a chance per game hour
  (``roadside_per_hour`` %); it comes with lights and a siren;
* the police stop you for something else (the game's own fine, not a speed camera) and look at
  your logbook too (``police_check`` %).
If you are over your hours at that moment, the rule ``inspection-hos`` charges the fine (price per
started half hour over, see rules.json). After an inspection nobody checks you again for a while.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

NO_OFFICER = {"speeding_camera", "red_signal_camera", "camera"}   # fines without anybody stopping you


@dataclass
class InspectionConfig:
    enabled: bool = True
    roadside_per_hour: float = 6.0     # % per game hour driven over the limit
    police_check: float = 70.0         # % that a police stop also checks the logbook
    cooldown_minutes: int = 360        # game minutes without a new check after one


class Inspections:
    def __init__(self, config: InspectionConfig | None = None, rng: random.Random | None = None):
        self.config = config or InspectionConfig()
        self.rng = rng or random.Random()
        self.last_time: float | None = None
        self.last_check: float = -1e9

    def tick(self, game_time, over_minutes: float, moving: bool, paused: bool = False,
             fined_offence: str | None = None) -> dict | None:
        """Call once a second. Returns {"kind": "roadside"|"police", "over": minutes} when you are checked
        while over your hours, else None."""
        c = self.config
        if not c.enabled or not isinstance(game_time, (int, float)) or game_time <= 0:
            return None
        dt = 0.0 if self.last_time is None else max(0.0, min(30.0, game_time - self.last_time))
        self.last_time = game_time
        if game_time - self.last_check < c.cooldown_minutes:
            return None
        if fined_offence is not None and fined_offence not in NO_OFFICER:
            if over_minutes > 0 and self.rng.random() * 100 < c.police_check:
                self.last_check = game_time
                return {"kind": "police", "over": over_minutes}
            return None
        if paused or not moving or over_minutes <= 0 or dt <= 0:
            return None
        p_minute = 1 - (1 - min(99.0, c.roadside_per_hour) / 100) ** (1 / 60)
        if self.rng.random() < 1 - (1 - p_minute) ** dt:
            self.last_check = game_time
            return {"kind": "roadside", "over": over_minutes}
        return None


def fine_units(over_minutes: float) -> int:
    """Started half hours over the limit, 1..10 (the rule multiplies its price by this)."""
    return max(1, min(10, int(over_minutes // 30) + 1))
