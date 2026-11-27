"""0.39: the driver thinks out loud on long quiet stretches (ElevenLabs "think_<topic>_<n>" lines).

Now and then (Settings: every ``driver_think_minutes`` real minutes on average, never twice within half of it),
while rolling steadily for a few minutes, he says one longer thought. The topic follows the moment: night or
morning by the game clock, tired / hungry by the needs, weather when it rains or is very hot or cold, job while
on a job, money after a recent expense; family, truck and road fit any time. A topic is never repeated twice in a
row, and only topics that have recordings are used (``has(topic)``).
"""
from __future__ import annotations

import random
from typing import Callable

GENERAL = ("family", "truck", "road")
STEADY_SECONDS = 180        # rolling this long without a stop before a thought


class Thinker:
    def __init__(self, has: Callable[[str], bool], rng: random.Random | None = None):
        self.has = has                      # topic -> are there think_<topic>_* recordings
        self.rng = rng or random.Random()
        self.next_at: float | None = None
        self.rolling_since: float | None = None
        self.last_topic: str | None = None

    def topics(self, d: dict, needs: dict | None, recent_expense: bool) -> list[tuple[str, float]]:
        gt = d.get("game.time") or 0
        hour = int(gt) % 1440 // 60
        temp, rain = d.get("world.temperature"), d.get("world.rain")
        needs = needs or {}
        out = [(t, 1.0) for t in GENERAL]
        if hour >= 22 or hour < 5:
            out.append(("night", 3.0))
        if 5 <= hour < 9:
            out.append(("morning", 3.0))
        if needs.get("fatigue", 0) >= 60:
            out.append(("tired", 3.0))
        if needs.get("hunger", 0) >= 60:
            out.append(("food", 3.0))
        if (isinstance(rain, (int, float)) and rain >= 0.2) or (isinstance(temp, (int, float)) and (temp <= 0 or temp >= 32)):
            out.append(("weather", 2.5))
        if d.get("job.on"):
            out.append(("job", 1.5))
        if recent_expense:
            out.append(("money", 2.5))
        return [(t, w) for t, w in out if t != self.last_topic and self.has(t)]

    def tick(self, now: float, d: dict, every_min: float, needs: dict | None = None,
             recent_expense: bool = False) -> str | None:
        """``now`` real seconds. Returns "think_<topic>" when it is time for a thought, else None."""
        every = max(3.0, float(every_min or 25)) * 60
        if self.next_at is None:
            self.next_at = now + self.rng.uniform(0.5, 1.5) * every
        speed = abs(d.get("truck.speed") or 0)
        if d.get("game.paused") or speed < 8:
            self.rolling_since = None
            return None
        self.rolling_since = self.rolling_since or now
        if now < self.next_at or now - self.rolling_since < STEADY_SECONDS:
            return None
        cands = self.topics(d, needs, recent_expense)
        self.next_at = now + self.rng.uniform(0.5, 1.5) * every
        if not cands:
            return None
        r = self.rng.uniform(0, sum(w for _, w in cands))
        for topic, w in cands:
            r -= w
            if r <= 0:
                break
        self.last_topic = topic
        return f"think_{topic}"
