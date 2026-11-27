"""0.73.95: a bad tire found on the pre-trip -> the spare goes on (the maintainer: "when it finds a bad wheel: skip time (random
from a pool) + a message 'I replaced the wheel' + a pending expense to repair the old one - repaired ONLY at a service,
you go in > you come out. All configurable and switchable").

* The swap: the clock moves by a random number of minutes from the player's range (a real spare change on a
  truck: jack, lug nuts, torque - 25 to 50 min by default), one of several messages, never the same twice in a row.
* The old tire rides along as a pending repair (its cost: the catalog's, or the player's own range). Nothing is paid
  until a service: the game's own repair (any wear going down while the truck stands) counts as having been in one.
  With "only at a service" off it is paid at once, with the swap. A button settles it by hand.
* The defect itself is gone (the spare is on): no roadside repair offer, the police cannot write it up.
"""
from __future__ import annotations

import json
import random
from dataclasses import asdict, dataclass, field
from pathlib import Path

TIRE_ZONE = "wheels_tires"
# English only (the app's text); {m} = minutes. Several, so the same words do not come back every time.
MESSAGES = (
    "Spare's on. Took {m} minutes - the bad one rides along until a shop can fix it.",
    "Swapped the wheel for the spare ({m} min). The old tire needs a shop.",
    "Changed the tire myself, {m} minutes of jack and lug nuts. Old one goes to the next service.",
    "Bad tire off, spare on - {m} minutes. I'll get the old one repaired at a service.",
    "Done with the wheel: spare mounted in {m} minutes. Repair of the old tire is pending.",
    "{m} minutes on the shoulder of the yard, but the spare is on. The flat one waits for a service.",
)


@dataclass
class SpareConfig:
    enabled: bool = True
    swap_min: int = 25              # minutes, the game clock
    swap_max: int = 50
    cost_min: int = 0               # $ for the old tire's repair; 0 / 0 = the defect catalog's own cost
    cost_max: int = 0
    service_only: bool = True       # paid only at a service (the game's repair), else at once with the swap

    def clean(self) -> "SpareConfig":
        lo, hi = sorted((max(0, int(self.swap_min)), max(0, int(self.swap_max))))
        clo, chi = sorted((max(0, int(self.cost_min)), max(0, int(self.cost_max))))
        return SpareConfig(bool(self.enabled), min(lo, 240), min(hi, 240), clo, chi, bool(self.service_only))


@dataclass
class Pending:
    id: str
    text: str
    cost: int
    since: float | None = None      # game minutes


@dataclass
class SpareBook:
    pending: list = field(default_factory=list)
    last_msg: int = -1

    def swap(self, rng: random.Random, cfg: SpareConfig, defect_id: str, text: str, catalog_cost: int,
             game_time=None) -> tuple[int, str]:
        """The spare goes on: (minutes, message). The old tire's repair is pending from now on."""
        minutes = rng.randint(cfg.swap_min, cfg.swap_max) if cfg.swap_max else 0
        cost = rng.randint(cfg.cost_min, cfg.cost_max) if cfg.cost_max else max(0, int(catalog_cost))
        self.pending.append(Pending(defect_id, text, cost, game_time))
        k = rng.randrange(len(MESSAGES))
        if k == self.last_msg:
            k = (k + 1) % len(MESSAGES)
        self.last_msg = k
        return minutes, MESSAGES[k].format(m=minutes)

    def settle(self) -> list:
        """At a service: everything pending is repaired (and paid by the caller)."""
        done, self.pending = self.pending, []
        return done

    def total(self) -> int:
        return sum(p.cost for p in self.pending)

    def to_dict(self) -> dict:
        return {"pending": [asdict(p) for p in self.pending], "last_msg": self.last_msg}

    @classmethod
    def load(cls, path: Path) -> "SpareBook":
        try:
            d = json.loads(Path(path).read_text(encoding="utf-8"))
            return cls([Pending(**p) for p in d.get("pending") or []], int(d.get("last_msg", -1)))
        except (OSError, ValueError, TypeError):
            return cls()

    def save(self, path: Path) -> None:
        p = Path(path)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.to_dict(), indent=1), encoding="utf-8")
        tmp.replace(p)


def repaired_at_service(before: dict, now: dict, speed) -> bool:
    """The game's own repair: some wear went DOWN (by 1 % or more) while the truck stood still."""
    if not isinstance(speed, (int, float)) or abs(speed) > 0.5:
        return False
    for k, v in now.items():
        b = before.get(k)
        if isinstance(v, (int, float)) and isinstance(b, (int, float)) and b - v >= 0.01:
            return True
    return False
