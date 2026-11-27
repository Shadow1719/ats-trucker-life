"""0.74.25.56: the knock before the talk (the maintainer 2026-11-01): "before a guard / an officer talks, he knocks on the window
- by how you are:
* awake in the seat: one knock or two, and he starts talking;
* eating or standing in the cab: he knocks more times;
* asleep: more insistent - the sleep stops right then; sometimes he gives up and walks on (you may sleep on), sometimes
  he keeps on;
* not in the seat: no talk, but he may leave a ticket or a warning, or leave you alone;
* woken by the knock and you go to the seat: the talk starts - you have better chances if you answer."

Pure logic (the app plays the sounds and the talk, knock_ui.py): a Visit is a timeline of knocks; tick(now, where)
returns what happens now. ``where`` = "seat" (awake at the wheel) | "cab" (standing / eating) | "sleep"."""
from __future__ import annotations

import random
from dataclasses import dataclass, field

SHORT = ("knock/glass_2", "knock/glass_4")
BURSTS = ("knock/glass_burst_a", "knock/glass_burst_b", "knock/glass_burst_c", "knock/glass_burst_e")
INSISTENT = ("knock/door_fast", "knock/glass_burst_d", "knock/door_4", "knock/glass_burst_c")
GIVE_UP = 0.22                          # asleep: the chance each knock after the third is his last


@dataclass
class Visit:
    where: str                          # how the driver was when he came: seat / cab / sleep
    start: float
    rng: random.Random = field(default_factory=random.Random)
    knocks: list = field(default_factory=list)        # [(time, clip)] still to play
    wait_until: float = 0.0             # after the last knock: how long he waits for you at the window
    talk_at: float = 0.0                # awake at the wheel: he starts talking from here
    played: int = 0
    done: bool = False
    gave_up: bool = False
    talked: bool = False

    def __post_init__(self):
        r, t = self.rng, self.start
        if self.where == "seat":                       # one knock or two, then he talks
            n, gap, pool = r.choice((1, 1, 2)), (1.2, 2.0), SHORT
        elif self.where == "sleep":                    # insistent
            n, gap, pool = r.randint(4, 7), (2.5, 5.0), INSISTENT
        else:                                          # standing / eating: more times
            n, gap, pool = r.randint(3, 5), (3.0, 6.0), BURSTS
        for _ in range(n):
            self.knocks.append((t, r.choice(pool)))
            t += r.uniform(*gap)
        last = self.knocks[-1][0]
        self.talk_at = last + 1.5
        self.wait_until = last + r.uniform(10.0, 20.0)

    def tick(self, now: float, where: str) -> list:
        """What happens now: ("knock", clip) / ("talk", answered) / ("gave_up",) / ("left",) - the visit is over after
        talk / gave_up / left. ``answered`` = you came to the seat after his knocks (you answered him: better chances)."""
        if self.done:
            return []
        out = []
        while self.knocks and self.knocks[0][0] <= now:
            _t, clip = self.knocks.pop(0)
            self.played += 1
            out.append(("knock", clip))
            # asleep: after the third knock or so, each one may be his last - he walks on (you may sleep on)
            if self.where == "sleep" and self.played >= 3 and self.knocks and self.rng.random() < GIVE_UP:
                self.knocks.clear()
                self.done = self.gave_up = True
                return out + [("gave_up",)]
        if where == "seat":
            if self.where != "seat":                   # woken / standing, and you came to the wheel: he talks now
                self.done = self.talked = True
                return out + [("talk", True)]
            if not self.knocks and now >= self.talk_at:   # awake at the wheel: his knock or two, then he talks
                self.done = self.talked = True
                return out + [("talk", False)]
            return out
        if not self.knocks and now >= self.wait_until:
            self.done = True
            return out + [("left",)]
        return out


def outcome(rng: random.Random, police: bool, place: str, ticket_pct: float) -> str:
    """Nobody came to the seat: "ticket" (an officer, on the road / off it), "warning" (a note on the windshield), or
    "none" (he leaves you alone). A guard never writes tickets."""
    if police and place in ("road", "off_road") and rng.random() * 100 < ticket_pct * (1.3 if place == "road" else 0.7):
        return "ticket"
    return "warning" if rng.random() < (0.55 if police else 0.4) else "none"
