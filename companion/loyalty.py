"""0.48: fuel loyalty cards, one per gas station chain, modelled on the real truck-stop programs.

Real programs give a driver about one point per gallon of diesel (worth about a cent) to spend in that chain's store,
often a free shower after so many gallons that expires within days, and better earning at higher tiers. Every chain
runs its own program (PROGRAMS below): the big networks have showers, the small ones discounts in the store, and one
chain does not take big rigs at all. Nothing here touches the price of fuel; the rewards pay the app's OWN charges, so
no new write to the game is needed:
* a shower charge at a chain where your card has a valid shower credit is covered (status "loyalty");
* food / drinks / snacks bought at that chain: the store discount first, then points, the rest is charged as usual.

The chain of a station comes from companion/data/gas_stations.json (tools/map/gas_stations.py); independent stations
have no card. Cards are created by the player in Settings > Money.
"""
from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path

LITERS_PER_GALLON = 3.785411784
DAY = 1440
NEAR_M = 150.0                       # at the pumps: within this many meters of the station
STOP_M = 300.0                       # at the truck stop (store, showers, lot): within this many meters
SHOWER_CATEGORIES = {"shower"}
STORE_CATEGORIES = {"food", "commodities"}       # store purchases at the counter
# Like the real programs, the tier follows how much you buy there LATELY (gallons in the last TIER_DAYS game days at
# that chain), not a lifetime total: stay loyal to keep Gold, move to another chain and it slips back.
TIER_DAYS = 30
TIERS = (("gold", 2000, 1.5), ("silver", 750, 1.25), ("bronze", 0, 1.0))


@dataclass(frozen=True)
class Program:
    """One chain's rules. shower_gallons None = the chain gives no shower credits."""
    points_per_gallon: float = 1.0
    cents_per_point: float = 1.0
    shower_gallons: float | None = 50.0
    shower_days: int = 7
    store_discount: int = 0          # % off store food / drinks for card holders
    trucks_welcome: bool = True


# Fictional SCS brands, each run differently (the user's wish: "every station manages it its own way"):
PROGRAMS = {
    "Gallon Oil": Program(1.0, 1.0, 50, 7),                      # the big network: the classic deal
    "Chemron": Program(1.0, 1.0, 60, 10, store_discount=5),      # showers less often, kept longer, a little off food
    "GP": Program(2.0, 0.5, 75, 7),                              # double points, half the worth, fewer showers
    "Hearts": Program(1.5, 1.0, None, store_discount=10),        # family stops: no showers, kinder food prices
    "Vortex": Program(1.0, 1.0, 40, 14),                         # premium: the most generous showers
    "Green Petrol": Program(2.0, 1.0, None),                     # small eco chain: no showers, rich points
    "WP": Program(1.0, 1.0, None, store_discount=15),            # tiny chain: just a good store discount
    "Aron": Program(1.0, 1.0, None, store_discount=10),
    "Fusion": Program(1.5, 1.0, None),
    "NAF": Program(1.0, 1.0, None, store_discount=5),
    "Buc-ee's": Program(trucks_welcome=False),                  # like the real chain: big rigs not allowed
}
DEFAULT_PROGRAM = Program()


def program(chain: str) -> Program:
    return PROGRAMS.get(chain, DEFAULT_PROGRAM)


def tier(gallons: float) -> tuple[str, float]:
    """Tier for the gallons bought at a chain in the last TIER_DAYS game days."""
    for name, need, mult in TIERS:
        if gallons >= need:
            return name, mult
    return "bronze", 1.0


@dataclass
class LoyaltyConfig:
    enabled: bool = True
    max_showers: int = 5              # shower credits you can hold at once

    @classmethod
    def from_dict(cls, d: dict | None) -> "LoyaltyConfig":
        c = cls()
        for k, v in (d or {}).items():
            if hasattr(c, k):
                setattr(c, k, type(getattr(c, k))(v))
        return c


@dataclass
class Card:
    chain: str
    joined: float = 0
    points: float = 0.0
    toward_shower: float = 0.0        # gallons since the last shower credit
    showers: list = field(default_factory=list)   # expiry game times
    gallons: float = 0.0              # lifetime
    saved_cents: int = 0              # lifetime value received
    recent: list = field(default_factory=list)    # [game_time, gallons] of the refuels in the tier window
    use_points: bool = True           # 0.73.64: points pay store purchases (off = saved for later; the pump's middle key)

    def window_gallons(self, game_time) -> float:
        if isinstance(game_time, (int, float)):
            self.recent = [r for r in self.recent if r[0] > game_time - TIER_DAYS * DAY]
        return sum(r[1] for r in self.recent)


class Loyalty:
    def __init__(self, stations: list[dict] | None = None, config: LoyaltyConfig | None = None):
        self.config = config or LoyaltyConfig()
        self.cards: dict[str, Card] = {}
        self.removed: list[dict] = []     # cards the player removed: their stats are kept, a new card starts fresh
        self.stations = stations or []
        self.grid: dict[tuple[int, int], list[dict]] = {}
        for s in self.stations:
            self.grid.setdefault((int(s["x"] // 500), int(s["y"] // 500)), []).append(s)

    # -- data ----------------------------------------------------------------
    @classmethod
    def load(cls, stations_path: Path, cards_path: Path, config: LoyaltyConfig | None = None) -> "Loyalty":
        try:
            stations = json.loads(Path(stations_path).read_text(encoding="utf-8")).get("stations") or []
        except (OSError, ValueError):
            stations = []
        lo = cls(stations, config)
        try:
            for d in json.loads(Path(cards_path).read_text(encoding="utf-8")).get("cards", []):
                lo.cards[d["chain"]] = Card(**d)
        except (OSError, ValueError, TypeError, KeyError):
            pass
        try:
            lo.removed = list(json.loads(Path(cards_path).read_text(encoding="utf-8")).get("removed") or [])
        except (OSError, ValueError, TypeError):
            pass
        return lo

    def save(self, cards_path: Path) -> None:
        tmp = Path(cards_path).with_suffix(".tmp")
        tmp.write_text(json.dumps({"cards": [asdict(c) for c in self.cards.values()],
                                   "removed": self.removed}, indent=1), encoding="utf-8")
        tmp.replace(cards_path)

    def chains(self) -> list[str]:
        """Chains with stations on the map (independent ones have no program), most stations first."""
        count: dict[str, int] = {}
        for s in self.stations:
            if s["chain"] != "independent":
                count[s["chain"]] = count.get(s["chain"], 0) + 1
        return sorted(count, key=lambda c: -count[c])

    def chain_at(self, x, z, radius: float = NEAR_M) -> str | None:
        """The chain of the station the truck is at (None: not at a station, or an independent one)."""
        if x is None or z is None:
            return None
        best, bd = None, radius
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for s in self.grid.get((int(x // 500) + dx, int(z // 500) + dy), ()):
                    d = math.hypot(s["x"] - x, s["y"] - z)
                    if d < bd:
                        best, bd = s, d
        return None if best is None or best["chain"] == "independent" else best["chain"]

    def station_near(self, x, z, radius: float = STOP_M) -> dict | None:
        """Any station (independent ones too) within radius - e.g. a truck stop with a scale."""
        if x is None or z is None:
            return None
        best, bd = None, radius
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for s in self.grid.get((int(x // 500) + dx, int(z // 500) + dy), ()):
                    d = math.hypot(s["x"] - x, s["y"] - z)
                    if d < bd:
                        best, bd = s, d
        return best

    def join(self, chain: str, game_time: float = 0) -> Card | None:
        if not program(chain).trucks_welcome:
            return None
        return self.cards.setdefault(chain, Card(chain, joined=game_time or 0))

    def remove(self, chain: str, game_time: float = 0) -> Card | None:
        """Cut up a card: points and shower credits are gone, its stats stay in the removed list."""
        card = self.cards.pop(chain, None)
        if card is not None:
            self.removed.append({**asdict(card), "removed": game_time or 0})
        return card

    # -- earning ---------------------------------------------------------------
    def _expire(self, card: Card, game_time) -> None:
        if isinstance(game_time, (int, float)):
            card.showers = [t for t in card.showers if t > game_time]

    def on_refuel(self, liters: float, chain: str | None, game_time) -> dict | None:
        """Points (and maybe a shower credit) for a refuel at a chain where you hold a card."""
        if not self.config.enabled or not chain or chain not in self.cards or not liters or liters <= 0:
            return None
        card, prog = self.cards[chain], program(chain)
        self._expire(card, game_time)
        gal = liters / LITERS_PER_GALLON
        before, mult = tier(card.window_gallons(game_time))
        pts = gal * prog.points_per_gallon * mult
        card.points += pts
        card.gallons += gal
        card.recent.append([game_time or 0, round(gal, 2)])
        new_showers = 0
        if prog.shower_gallons:
            card.toward_shower += gal
            while card.toward_shower >= prog.shower_gallons:
                card.toward_shower -= prog.shower_gallons
                if len(card.showers) < self.config.max_showers:
                    card.showers.append((game_time or 0) + prog.shower_days * DAY)
                    new_showers += 1
        after = tier(card.window_gallons(game_time))[0]
        order = [t[0] for t in reversed(TIERS)]
        return {"chain": chain, "gallons": round(gal, 1), "points": round(pts), "total": int(card.points),
                "showers": new_showers, "showers_held": len(card.showers), "tier": after,
                "tier_up": after if order.index(after) > order.index(before) else None}

    # -- spending ---------------------------------------------------------------
    def cover(self, category: str, amount_cents: int, chain: str | None, game_time) -> int:
        """How many cents of a charge your card pays (0 = none): a shower credit, the store discount, points."""
        if not self.config.enabled or not chain or chain not in self.cards or amount_cents <= 0:
            return 0
        card, prog = self.cards[chain], program(chain)
        self._expire(card, game_time)
        if category in SHOWER_CATEGORIES and card.showers:
            card.showers.sort()
            card.showers.pop(0)
            card.saved_cents += amount_cents
            return amount_cents
        if category not in STORE_CATEGORIES:
            return 0
        paid = amount_cents * prog.store_discount // 100
        rest = amount_cents - paid
        if rest > 0 and card.use_points and card.points >= 1:
            by_points = min(int(card.points * prog.cents_per_point), rest)
            card.points -= by_points / prog.cents_per_point
            paid += by_points
        card.saved_cents += paid
        return paid

    def describe(self, chain: str) -> str:
        """One line of what a chain's program gives (English; the UI translates the frame)."""
        p = program(chain)
        if not p.trucks_welcome:
            return "no program for big rigs (trucks are not allowed)"
        parts = [f"{p.points_per_gallon:g} pt/gal x {p.cents_per_point:g} cent"]
        parts.append(f"shower per {p.shower_gallons:g} gal ({p.shower_days} days)" if p.shower_gallons else "no showers")
        if p.store_discount:
            parts.append(f"{p.store_discount}% off food")
        return ", ".join(parts)
