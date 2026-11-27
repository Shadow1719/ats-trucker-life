"""Driver needs: fatigue, thirst, hunger and stretching, each 0-100 %.

Pure logic, fed once per second with game time (minutes), speed and the
tachograph's rest state. Needs rise with game time; they are relieved by
what actually happens in the game:

* fatigue  rises while driving since the last daily rest; a daily rest (or
           sleep) resets it, a coffee bought at the gas station takes a part off;
* thirst   rises with time; water / soda bought at the gas station resets it;
* hunger   rises with time; food bought at the gas station is eaten at the next
           stop (truck standing still for ``eat_seconds``), which resets it;
* stretch  rises while driving; standing still brings it down to 0 within
           ``stretch_seconds``.

Stops are measured in REAL seconds: while the truck stands still ATS advances
its clock much slower (about 1 game minute per 19 real seconds, against 1 per
3 s while driving, measured on ATS 1.60), so a stop of a real minute is only a
few game minutes. Paused time never counts.

Purchases are the app's own rules charged at refuel (``last.<rule id>`` in the
session state), so the needs only react to things that were actually paid.
The model also exposes ``need.<name>`` (0-100) for rules, e.g. "buy water at
the next gas station when thirst is at least 60 %".

Cabin stock (0.16): the consumables the cab holds (water, soda, snacks, coffee,
only for items detected in the cab) form a small stock, full when first seen.
At every stop of ``stop_seconds`` (real time) the driver may use one unit per need that is
above ``consume_at`` (chance ``consume_chance``): free, it is already paid. The
gas station only refills what is missing (rules supply-<tag>: ``stock.<tag>``
at most 1, price per missing unit ``stock_missing.<tag>``), and the need-* rules
buy on the spot only when the cab has nothing left.

At 100 % (0.17): a need that hits the maximum leaves a penalty due
(``penalty.<need>`` true until the matching rule ``penalty-<need>`` is charged at
the next gas station: fast food, pills, insurance surcharge, pharmacy), and
the driver complains (``*_max`` sound) again every ``nag_seconds`` real seconds
while it stays at 100 %.

Cruising (0.20): steady highway driving (``CruiseDetector``: cruise control on,
or a steady speed without braking and with little steering, for a while) lets
the driver drink, eat a snack or take a coffee from what he has, and stretch a
little in the seat (``cruise_stretch_min``-``cruise_stretch_max`` %). One try every
``cruise_every_seconds`` real seconds of cruising, chance ``cruise_chance``.
0.55.13: on the road each need has the driver's own threshold, rolled between ``cruise_thr_min`` and
``cruise_thr_max`` % and rolled again after every use (one time he drinks at 55 %, the next at 90 %).

Short stops (0.22): at a red light (standing still ``light_seconds``, real time) the
driver may stretch a little (chance ``light_chance``), like while cruising.

Food (0.22): a snack takes 20-30 % of hunger, food bought at the gas station
(need-food) 50-60 %, a sit-down meal (refuel-meal) all of it. ``actions`` lists what
the driver just did (act_snack, act_water, act_stretch ...), for the sound cues.

Cab storage (0.28): a quick job's truck is not yours, so only the items for the road
(carry). In your own (or assigned) truck there is also "stored" stock, out of sight in the
cab, a share of the full stock by cab size (``storage_share``: daycab 100 %, sleeper 300 %,
big sleeper 700 % - about two weeks of food and water). Visible cab items and the item for the road can be used while driving;
the stored stock only when you stop.

Long stop / sleep (0.55.13): while the game clock jumps with the truck standing (sleep, time skip) thirst and hunger
grow only ``sleep_growth`` % as fast (asleep you do not get thirsty like awake; a 9 h sleep was 100 % thirst at once).
Once per stop of ``long_stop_minutes`` game minutes the driver first eats / drinks what the cab stores (stored stock
before the visible one), then packs his bag for the road from the stock (taken out of it): always when the bag is
empty, with ``bag_topup_chance`` % when something is still in it. Never two meals within ``meal_gap_minutes`` game
minutes at a stop (it was 3 meals in 35 s after waking).

Carry item (0.20): at every refuel the driver buys one water, one coffee and one
snack for the road, if he does not have one already and the cab stock has none of it
(rules carry-<tag>, ``carry_missing.<tag>``). Not a stock: at most one of each.
"""
from __future__ import annotations

import json
import random
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

NEEDS = ("fatigue", "thirst", "hunger", "stretch")
# 0.55.13: at a stop the clock runs ~1 game minute per 19 real s; more than this in one update = a jump (sleep, skip)
JUMP_MINUTES = 15
# 0.55.8: "meal" = a microwave meal from the fridge, only when stopped (sleepers); before snacks, so a stop gets a meal
STOCK_TAGS = ("water", "soda", "meal", "snacks", "coffee")
# stock tag -> (need it relieves, % taken off; None = the coffee_relief setting)
CARRY_TAGS = ("water", "snacks", "coffee")
# 0.55.8 (the player's logic): a snack at the wheel takes 50 % of hunger, a meal at the table 100 %;
# a soda / energy drink also wakes you up and loosens you a bit (EXTRA_RELIEF)
STOCK_RELIEF = {"water": ("thirst", 100), "soda": ("thirst", 60), "meal": ("hunger", 100), "snacks": ("hunger", 50),
                "coffee": ("fatigue", None)}
EXTRA_RELIEF = {"soda": {"fatigue": 15, "stretch": 10}}
RELIEF_LINE = {"water": "relief_water", "soda": "relief_soda", "meal": "relief_meal", "snacks": "relief_snack",
               "coffee": "relief_coffee"}
STOP_ONLY = {"meal"}
# hunger relief of food bought at the gas station, eaten at the next stop: (min %, max %, sound)
FOOD_KINDS = {"meal": (100, 100, "act_meal"), "food": (50, 60, "act_food"), "snack": (20, 30, "act_snack")}
FOOD_RULES = {"refuel-meal": "meal", "need-food": "food"}           # any other hunger rule: a snack
ACTION_SOUND = {"water": "act_water", "soda": "act_soda", "meal": "act_meal", "snacks": "act_snack", "coffee": "act_coffee"}
# 0.55.8: what the cabinets / fridge hold, by cab (only your own truck; used when stopped). A big sleeper: about two
# weeks (2 snacks, 2 meals, 3 waters a day); fewer sodas than food; coffee for the stops (1 at the wheel)
STORAGE_CAP = {"big_sleeper": {"water": 42, "soda": 8, "meal": 28, "snacks": 42, "coffee": 10},
               "small_sleeper": {"water": 18, "soda": 6, "meal": 10, "snacks": 14, "coffee": 6},
               "daycab": {"water": 6, "soda": 2, "meal": 0, "snacks": 4, "coffee": 2},
               "unknown": {"water": 12, "soda": 4, "meal": 4, "snacks": 10, "coffee": 4}}


@dataclass
class NeedsConfig:
    enabled: bool = True
    fatigue_full: int = 990        # driving minutes since the daily rest until 100 %
    thirst_full: int = 470         # game minutes until 100 %
    hunger_full: int = 960
    # 0.55.3: was 240 (Real preset 180) = 0 -> 100 % in ~10-13 real minutes, far too fast (playtest 2026-10-12)
    stretch_full: int = 720        # driving minutes (game) without a stop until 100 %
    warn_at: int = 75              # % at which a warning (and its sound) is given
    eat_seconds: int = 60          # real seconds standing still to eat bought food
    stretch_delay_seconds: int = 30  # real seconds standing still before stretching starts
    stretch_seconds: int = 90      # then real seconds to go from 100 % to 0
    coffee_relief: int = 35        # % of fatigue a coffee takes off
    sounds: bool = True
    stock_enabled: bool = True     # use what the cab already holds at stops
    auto_use: bool = False         # 2026-11-08: the driver eats / drinks by himself at a stop (off: only by hand)
    stop_seconds: int = 30         # real seconds standing still that count as a stop
    consume_at: int = 40           # % from which a need is relieved from the stock at a stop
    consume_chance: int = 80       # % chance per stop and need
    capacity: dict = field(default_factory=lambda: {"water": 6, "soda": 4, "snacks": 4, "coffee": 1})   # at hand
    penalties: bool = True         # a need at 100 % costs extra at the next gas station (rules penalty-<need>)
    nag: bool = True               # repeat the 100 % complaint while the need stays at the maximum
    nag_seconds: int = 120         # real seconds between complaints
    cruise_enabled: bool = True    # drink / snack / coffee / a short stretch while cruising
    cruise_min_kmh: int = 60       # cruising means at least this speed ...
    cruise_settle_seconds: int = 45  # ... held steady for this many real seconds
    cruise_every_seconds: int = 120  # real seconds of cruising between tries
    cruise_chance: int = 35        # % chance per try
    cruise_stretch_min: int = 15   # % a stretch in the seat takes off (0.55.3: was 10-15)
    cruise_stretch_max: int = 25
    cruise_thr_min: int = 50       # 0.55.13: on the road a need is relieved from this % ...
    cruise_thr_max: int = 100      # ... up to this; a new personal threshold after every use
    carry_enabled: bool = True     # one water / coffee / snack for the road, bought at every refuel
    light_stretch: bool = True     # a short stretch at a red light / short stop
    light_seconds: int = 8         # real seconds standing still that count as a short stop
    light_chance: int = 25         # % chance per short stop
    stretch_cooldown: int = 180    # real seconds between two quick stretches (light / cruising)
    retry_seconds: int = 90        # a long stop: try the stock again every this many real seconds
    long_stop_minutes: int = 60    # 0.55.13: a stop this long (game minutes, sleep included) = breakfast + packing
    sleep_growth: int = 40         # % of the usual thirst / hunger growth while the clock jumps at a stop
    wake_at: int = 20              # after a long stop he eats / drinks when the need is at least this %
    bag_topup_chance: int = 15     # % chance to also top up a bag that still has something in it
    meal_gap_minutes: int = 30     # game minutes between two meals at a stop
    action_sounds: bool = True     # sound cues: wrapper + chewing, bottle + gulps, coffee, stretching
    storage_enabled: bool = True   # own truck: stock stored out of sight (only when stopped)
    storage_cap: dict = field(default_factory=lambda: {k: dict(v) for k, v in STORAGE_CAP.items()})
    shop_eat_chance: int = 70      # store key at a truck stop: % chance the driver also eats / drinks right there
    # 0.73.48 inventory (key I): the driver's own targets per item - restock when at / below min, up to max. Unset =
    # max is all the room the truck has (cab + storage), min 30 % of it. Edited in the inventory (or Settings).
    inv_min: dict = field(default_factory=dict)
    inv_max: dict = field(default_factory=dict)
    # 0.73.49: the stock lives in the cab's storage grids (cab_storage.py): what is in reach / stored, what fits where
    grid_storage: bool = True
    bag: bool = True               # the driver's own bag on the passenger seat (goes along to the next truck)
    coolbox: str = "auto"          # "auto" = when the cab shows one (accessory tag "coolbox"), "on", "off"
    grid_refill: bool = True       # 0.73.50: at a stop, what he keeps at hand comes out of the packs / storage
    unpack_below: int = 3          # a pack with fewer left falls apart into loose bottles / cans (0 = never)
    # 0.55.7: % of the cab stock kept in cabinets / fridge. A big sleeper is stocked for about two weeks on the road
    # (snacks 28 = 2 a day, water 42 = 3 a day); was 30/50/70 % = 3 snacks in a 74" sleeper (playtest)
    storage_share: dict = field(default_factory=lambda: {"daycab": 100, "small_sleeper": 300, "big_sleeper": 700,
                                                         "unknown": 200})
    # rule ids whose purchase relieves a need
    relief_rules: dict = field(default_factory=lambda: {
        "fatigue": ["supply-coffee", "need-coffee", "refuel-coffee"],
        "thirst": ["supply-water", "supply-soda", "need-water", "refuel-drink"],
        "hunger": ["refuel-meal", "supply-snacks", "need-food", "refuel-snack"],
    })


# defaults shipped up to 0.17 (whole config saved then): equal values were never changed by the user
DEFAULTS_0_17 = {"enabled": True, "fatigue_full": 660, "thirst_full": 360, "hunger_full": 480, "stretch_full": 240,
                 "warn_at": 75, "eat_seconds": 60, "stretch_seconds": 60, "coffee_relief": 35, "sounds": True,
                 "stock_enabled": True, "stop_seconds": 30, "consume_at": 40, "consume_chance": 80,
                 "capacity": {"water": 6, "soda": 6, "snacks": 4, "coffee": 3}, "penalties": True, "nag": True,
                 "nag_seconds": 120,
                 "relief_rules": {"fatigue": ["supply-coffee", "need-coffee"],
                                  "thirst": ["supply-water", "supply-soda", "need-water"],
                                  "hunger": ["refuel-meal", "supply-snacks", "need-food"]}}


class DriverNeeds:
    def __init__(self, config: NeedsConfig | None = None):
        self.config = config or NeedsConfig()
        self.level = {n: 0.0 for n in NEEDS}
        self.last_time: float | None = None
        self.still_since: float | None = None   # game time the truck stopped (daily rest fallback)
        self.still_real = 0.0                     # real seconds standing still at the current stop
        self.real_last: float | None = None
        self.food_pending = False
        self.seen_purchases: dict[str, float] = {}
        self.warned: set[str] = set()
        self.stock: dict[str, int] = {}
        self.have: set[str] = set()
        self.stop_used: dict[str, float] = {}  # need -> real seconds into the stop of the last try
        self.consumed: list[str] = []          # stock units used at the last update (for the log)
        self.rng = random.Random()
        self.penalty_due: set[str] = set()     # needs that reached 100 % and are not paid for yet
        self.maxed_now: list[str] = []         # needs that reached 100 % at the last update
        self.nags: list[str] = []              # needs at 100 % whose complaint is due again
        self.last_nag: dict[str, float] = {}
        self.carry: dict[str, int] = {}        # tag -> 1 when the driver has one for the road
        self.hidden: dict[str, int] = {}       # stock stored out of sight (own truck), usable when stopped
        self.hidden_cap: dict[str, int] = {}
        self.storage_key: str | None = None    # the truck the stored stock belongs to
        self.cruise_real = 0.0                 # real seconds cruised since the last try
        self.urgent_real, self.urgent_next = 0.0, 45.0   # 0.65.4: driving, not cruising, a need above 90 %
        self.stretched = 0.0                   # % a stretch while cruising took off at the last update
        self.food_kind = "meal"                # what is waiting to be eaten (FOOD_KINDS)
        self.light_done = False                # the short-stop stretch was tried at this stop
        self.last_quick = -1e9                 # real time of the last quick stretch
        self.test_until = 0.0                  # Settings test button: real time until which every chance is 100 %
        self.actions: list[str] = []           # sound cues of the last update (act_*)
        self.long_done = False                 # the long-stop routine ran at this stop
        self.last_meal: float | None = None    # game time of the last meal at a stop
        self.packed: list[str] = []            # what went into the bag at the last update (for the log)
        self.cruise_thr: dict[str, float] = {}  # need -> the driver's own threshold on the road (rolled again after use)
        self.storage = None                    # 0.73.49: cab_storage.Storage when config.grid_storage
        self._room_cache: dict = {}
        self.refilled: dict = {}               # 0.73.50: what went within reach at the last update (for the log)
        self._refill_done = False

    # -- updating ------------------------------------------------------------
    def set_cabin(self, tags, cab: str | None = None, source: str | None = None, key: str | None = None) -> None:
        """Consumables detected in the cab; a newly seen one starts with a full stock. A quick job's truck
        is not yours: nothing in it is your stock. Your own truck also stores stock out of sight."""
        tags_seen = set(tags or ())
        if self.storage is not None and not self.config.grid_storage:
            self.storage = None                     # 0.73.49: the grids switched off - back to the plain counters
        self._cab_type = cab or "unknown"
        self._quick = source == "quick_job"
        if source == "quick_job":
            self.have, self.hidden_cap = set(), {}
            if self.storage is not None:            # 0.73.49: your own truck's grids wait; nothing of them here
                self.stock, self.hidden = {}, {}
            return
        tags = {t for t in (tags or ()) if t in STOCK_TAGS}
        for t in tags - self.have:
            if t not in self.stock:
                self.stock[t] = self._cap(t)
        self.have = tags
        own = source in ("my_truck", "assigned_truck", "assigned_vehicles", "trucks")   # 1.60 saves: assigned_vehicles
        caps = (self.config.storage_cap or STORAGE_CAP).get(cab or "unknown") or STORAGE_CAP["unknown"]
        on = own and self.config.storage_enabled
        self.hidden_cap = {t: int(caps.get(t, 0)) for t in STOCK_TAGS if int(caps.get(t, 0)) > 0} if on else {}
        if own and key and key != self.storage_key:          # another truck of yours: its storage, full
            self.storage_key = key
            self.hidden = dict(self.hidden_cap)
        for t in list(self.hidden):
            self.hidden[t] = min(self.hidden[t], self.hidden_cap.get(t, 0))
        if self.config.grid_storage and own:
            self._grid_cab(cab, tags_seen)

    # -- 0.73.49: the storage grids ------------------------------------------------------------------------------------
    def _grid_cab(self, cab, seen_tags) -> None:
        from .cab_storage import Storage
        cb = self.config.coolbox
        cool = cb == "on" or (cb == "auto" and "coolbox" in seen_tags)
        ids = Storage.for_cab(cab, bag=self.config.bag, coolbox=cool).spaces
        ids += [s for s in getattr(self, "extra_spaces", ()) if s not in ids]   # 0.74.25.25: the cab's own fridge
        if self.storage is None:
            self.storage = Storage(ids, [])
            for t in STOCK_TAGS:                   # what the old counters held, placed where it fits
                self._grid_fill(t, self.stock.get(t, 0) + self.hidden.get(t, 0))
        elif ids != self.storage.spaces:
            self.storage.set_spaces(ids)           # another cab: what has no room there stays behind
        self._grid_mirror()

    def _grid_fill(self, tag: str, n: int) -> None:
        """n more of it: the usual handful at hand first (pieces in reach), the rest stored (packs, then pieces)."""
        if n <= 0 or self.storage is None:
            return
        at_hand = max(0, min(n, self._cap(tag) - self.storage.units(tag, reach=True)))
        put = self.storage.put_pieces(tag, at_hand)
        self.storage.buy(tag, n - put, prefer_reach=False)

    def _grid_mirror(self) -> None:
        """The needs' counters from the grids: in reach = the cab stock, the rest = stored."""
        if self.storage is None or getattr(self, "_quick", False):
            return
        self._room_cache = {}
        self.have = set(STOCK_TAGS)
        self.stock = {t: self.storage.units(t, reach=True) for t in STOCK_TAGS}
        self.hidden = {t: self.storage.units(t, reach=False) for t in STOCK_TAGS}

    def _grid_push(self) -> None:
        """What the needs used / got since the last mirror goes into the grids, then the counters are read back."""
        st = self.storage
        if st is None or getattr(self, "_quick", False):
            return
        st.unpack_below = max(0, int(self.config.unpack_below or 0))
        # 0.73.50: the item "for the road" (bought at a refuel / packed after a long stop) is a real one in the bag
        from .cab_storage import CARRY_PIECE
        put_in_bag = {t for t in CARRY_TAGS if self.carry.get(t)}
        for t in STOCK_TAGS:
            for reach, now in ((True, self.stock.get(t, 0)), (False, self.hidden.get(t, 0))):
                d = st.units(t, reach=reach) - now
                if d > 0:
                    st.take_at(t, d, reach)
                elif d < 0:
                    if reach:
                        st.put_pieces(t, -d)
                    else:
                        st.buy(t, -d, prefer_reach=False)
        for t in put_in_bag:
            if st.put_in("bag", CARRY_PIECE[t]) is not None:
                self.carry[t] = 0
        self._grid_mirror()

    def reset(self) -> None:
        """A new quick job: a fresh driver. Settings are kept."""
        self.level = {n: 0.0 for n in NEEDS}
        self.food_pending = False
        self.penalty_due.clear()
        self.last_nag.clear()
        self.warned.clear()
        if self.storage is not None:               # 0.73.49: the grids are your own truck's - they stay
            self.stock, self.hidden = {}, {}
            self.have, self.cruise_real = set(), 0.0
            self.still_real = 0.0
            self.stop_used.clear()
            return
        self.stock.clear()          # the new truck's cab is refilled when its items are seen
        self.have = set()
        self.still_real = 0.0
        self.stop_used.clear()
        # the items for the road are the driver's own (his bag), not the truck's: they go along to the next truck
        self.cruise_real = 0.0
        self.hidden.clear()
        self.storage_key = None

    def _cap(self, tag: str) -> int:
        try:
            return max(0, int(self.config.capacity.get(tag, 0)))
        except (TypeError, ValueError):
            return 0

    def update(self, game_time, speed, paused: bool = False, resting: bool = False,
               day_reset: bool = False, purchases: dict | None = None, now: float | None = None,
               cruising: bool = False) -> list[str]:
        """Advance to ``game_time`` (``now``: real seconds, default the clock); returns the needs
        that just crossed the warning level."""
        self.consumed, self.maxed_now, self.nags, self.stretched, self.actions = [], [], [], 0.0, []
        self.packed, self.refilled = [], {}
        now = time.monotonic() if now is None else now
        d_real = 0.0 if self.real_last is None else max(0.0, min(5.0, now - self.real_last))
        self.real_last = now
        if not isinstance(game_time, (int, float)) or game_time <= 0:
            return []
        c = self.config
        moving = isinstance(speed, (int, float)) and abs(speed) > 0.5
        # -- the stop, in real seconds ---------------------------------------
        if moving:
            self.still_real = 0.0
            self.still_since = None
            self.stop_used.clear()
            self.light_done = False
            self.long_done = False
        elif not paused:
            before = self.still_real
            self.still_real += d_real
            if (c.light_stretch and not self.light_done and self.still_real >= c.light_seconds
                    and before < c.stretch_delay_seconds):
                self.light_done = True             # a red light: maybe a quick stretch in the seat
                testing = now < self.test_until
                if ((self.level["stretch"] >= 30 or testing) and (testing or now - self.last_quick >= c.stretch_cooldown)
                        and (testing or self.rng.random() * 100 < c.light_chance)):
                    self._quick_stretch(now)
            if before < c.stretch_delay_seconds <= self.still_real and self.level["stretch"] >= 20 and not self.stretched:
                self.actions.append("act_stretch")  # out of the seat: the long stretch starts
            stretching = max(0.0, min(d_real, self.still_real - c.stretch_delay_seconds))
            self.level["stretch"] -= 100.0 * stretching / max(1, c.stretch_seconds)
            if self.food_pending and self.still_real >= c.eat_seconds and self._meal_ok(game_time):
                lo, hi, sound = FOOD_KINDS.get(self.food_kind, FOOD_KINDS["meal"])
                self.level["hunger"] -= self.rng.uniform(lo, hi)
                self.food_pending = False
                self.actions.append(sound)
                self._ate(game_time)
            # 2026-11-08 (the maintainer: "nu e ok sa faca toate astea de unul singur. acum avem picoare si radial"): eating and
            # drinking only by hand (the ring, the inventory) unless auto_use is switched on
            if c.auto_use and (c.stock_enabled or c.carry_enabled) and self.still_real >= c.stop_seconds:
                self._use_stock(game_time)
        testing = now < self.test_until
        if moving and (cruising or testing) and not paused and c.cruise_enabled:
            self.cruise_real += d_real
            if self.cruise_real >= (15 if testing else max(10, c.cruise_every_seconds)):
                self.cruise_real = 0.0
                self._cruise_try()
        elif moving and not paused and c.cruise_enabled:
            # 0.65.4: thirst at 100 % with six bottles in reach and no drink (a test PC 2026-10-15): the cruise
            # detector never saw steady driving on curvy roads / in traffic. Above 90 % the driver drinks or snacks
            # whatever the road, now and then (a real driver reaches for the bottle).
            self.urgent_real += d_real
            if self.urgent_real >= self.urgent_next:
                self.urgent_real = 0.0
                self.urgent_next = self.rng.uniform(30, 60)
                self._urgent_try()
        # -- growth, in game minutes -------------------------------------------
        if self.last_time is None or game_time < self.last_time or game_time - self.last_time > 24 * 60:
            self.last_time = game_time          # first tick, a reload or a long skip: no jump
            dt = 0.0
        else:
            dt = game_time - self.last_time
            self.last_time = game_time
        if not paused and dt > 0:
            grow = 1.0
            if moving:
                self.level["fatigue"] += 100.0 * dt / max(1, c.fatigue_full)
                self.level["stretch"] += 100.0 * dt / max(1, c.stretch_full)
            else:
                if self.still_since is None:
                    self.still_since = game_time - dt
                if dt > JUMP_MINUTES:              # the clock jumped at a stop: sleep or a time skip
                    grow = max(0, c.sleep_growth) / 100
            self.level["thirst"] += grow * 100.0 * dt / max(1, c.thirst_full)
            self.level["hunger"] += grow * 100.0 * dt / max(1, c.hunger_full)
        still_game = (game_time - self.still_since) if self.still_since is not None else 0
        if not moving and not paused and not self.long_done and still_game >= max(1, c.long_stop_minutes):
            self.long_done = True
            self._after_long_stop(game_time)
        if day_reset or resting and self.level["fatigue"] and still_game >= 8 * 60:
            self.level["fatigue"] = 0.0
        self._purchases(purchases or {})
        for n in NEEDS:
            self.level[n] = max(0.0, min(100.0, self.level[n]))
        for n in NEEDS:
            if self.level[n] >= 99.95:
                if n not in self.last_nag:             # just reached the maximum
                    self.maxed_now.append(n)
                    self.last_nag[n] = now
                    if c.penalties:
                        self.penalty_due.add(n)
                elif c.nag and not paused and now - self.last_nag[n] >= c.nag_seconds:
                    self.nags.append(n)
                    self.last_nag[n] = now
            elif self.level[n] < 95:
                self.last_nag.pop(n, None)
        crossed = [n for n in NEEDS if self.level[n] >= c.warn_at and n not in self.warned]
        self.warned = {n for n in NEEDS if self.level[n] >= c.warn_at}
        self._grid_push()
        if moving:
            self._refill_done = False
        elif (self.storage is not None and c.grid_refill and not paused and not self._refill_done
                and self.still_real >= c.stop_seconds):
            self._refill_done = True
            self._grid_refill()
        return crossed

    def _grid_refill(self) -> None:
        """0.73.50: a stop of stop_seconds: bottles / cans / a coffee / snacks back within reach, up to the usual
        handful (the cab capacity); taken out of the packs or moved out of storage."""
        if self.storage is None or getattr(self, "_quick", False):
            return
        for t in STOCK_TAGS:
            if t == "meal":
                continue
            got = self.storage.refill_reach(t, self._cap(t))
            if got["from_pack"] or got["moved"]:
                self.refilled[t] = got
        self._grid_mirror()

    # -- 0.73.48: the inventory (min / have / max per item) ---------------------------------------------------------
    def space(self, tag: str) -> int:
        """The room the truck has for it: the visible cab places (when the cab shows the item) + the storage.
        0.73.49 with the grids: what is there + what would still fit (packs / pieces the shop sells)."""
        if self.storage is not None:
            if tag not in self._room_cache:
                self._room_cache[tag] = self.total(tag) + self.storage.room_for(tag)
            return self._room_cache[tag]
        return (self._cap(tag) if tag in self.have else 0) + int(self.hidden_cap.get(tag, 0))

    def total(self, tag: str) -> int:
        return (self.stock.get(tag, 0) if tag in self.have else 0) + self.hidden.get(tag, 0)

    def target_max(self, tag: str) -> int:
        room = self.space(tag)
        v = (self.config.inv_max or {}).get(tag)
        if not isinstance(v, int) and self.storage is not None:
            # 0.73.49: unset = the usual stock of this cab (not every free square filled with water), if it fits
            caps = (self.config.storage_cap or STORAGE_CAP).get(getattr(self, "_cab_type", "unknown")) or STORAGE_CAP["unknown"]
            v = self._cap(tag) + int(caps.get(tag, 0))
        return room if not isinstance(v, int) else max(0, min(room, v))

    def target_min(self, tag: str) -> int:
        top = self.target_max(tag)
        v = (self.config.inv_min or {}).get(tag)
        if not isinstance(v, int):
            return min(top, max(1, round(top * 0.3))) if top else 0
        return max(0, min(top, v))

    def set_target(self, tag: str, which: str, value: int) -> None:
        """which = "min" / "max"; min never above max, max never above the room (both kept in the config)."""
        if tag not in STOCK_TAGS:
            return
        room = self.space(tag)
        if which == "max":
            self.config.inv_max = {**(self.config.inv_max or {}), tag: max(0, min(room, int(value)))}
            if self.target_min(tag) > self.target_max(tag):
                self.config.inv_min = {**(self.config.inv_min or {}), tag: self.target_max(tag)}
        elif which == "min":
            self.config.inv_min = {**(self.config.inv_min or {}), tag: max(0, min(self.target_max(tag), int(value)))}

    def adjust(self, tag: str, delta: int) -> None:
        """The driver corrects what is there (bought / ate something the app did not see): more goes to the cab places
        first, then storage; less comes out of storage first."""
        if tag not in STOCK_TAGS or not delta:
            return
        if self.storage is not None:
            if delta > 0:
                self._grid_fill(tag, delta)
            else:
                self.storage.take(tag, -delta)
            self._grid_mirror()
            return
        vis_cap = self._cap(tag) if tag in self.have else 0
        if delta > 0:
            for _ in range(delta):
                if tag in self.have and self.stock.get(tag, 0) < vis_cap:
                    self.stock[tag] = self.stock.get(tag, 0) + 1
                elif self.hidden.get(tag, 0) < self.hidden_cap.get(tag, 0):
                    self.hidden[tag] = self.hidden.get(tag, 0) + 1
        else:
            for _ in range(-delta):
                if self.hidden.get(tag, 0) > 0:
                    self.hidden[tag] -= 1
                elif self.stock.get(tag, 0) > 0:
                    self.stock[tag] -= 1

    def use_now(self, tag: str) -> bool:
        """From the inventory: the driver takes one now (anything stored too - he is the one reaching for it)."""
        self.actions, self.consumed = [], []
        if tag not in STOCK_TAGS or self.total(tag) <= 0:
            return False
        if self._cab_has(tag):
            self._consume(tag, stopped=True)
        else:
            self._consume(tag, stopped=True, stored_first=True)
        if STOCK_RELIEF[tag][0] == "hunger":
            self._ate(self.last_time)
        self._grid_push()
        return True

    def relieve(self, tag: str, scale: float = 1.0) -> None:
        """0.73.67: a drink / coffee / meal had outside the stock (the cab kitchen's portion) - only its effect on our
        levels."""
        need, relief = STOCK_RELIEF[tag]
        if relief is None:
            relief = self.config.coffee_relief
        elif isinstance(relief, tuple):
            relief = self.rng.uniform(*relief)
        self.level[need] = max(0.0, self.level[need] - relief * scale)
        for extra, pct in EXTRA_RELIEF.get(tag, {}).items():
            self.level[extra] = max(0.0, self.level[extra] - pct * scale)
        self.cruise_thr.pop(need, None)
        if STOCK_RELIEF[tag][0] == "hunger" and scale >= 0.5:
            self._ate(self.last_time)

    def use_item(self, uid: int) -> bool:
        """0.73.49: the driver takes one out of THAT item (the bottle he clicked), with its relief and sounds."""
        from .cab_storage import KINDS, SPACES
        self.actions, self.consumed = [], []
        it = self.storage.by_uid(uid) if self.storage is not None else None
        if it is None or it.units <= 0:
            return False
        tag, reach = KINDS[it.kind].stock, SPACES[it.space].reach
        if tag not in STOCK_RELIEF:
            return False                                     # 0.74.23.21: not a need of ours (an item of its own)
        it.units -= 1
        if it.units <= 0:
            self.storage.remove(it)
        self._grid_mirror()
        pool = self.stock if reach else self.hidden          # the one taken out, counted back for _consume to take
        pool[tag] = pool.get(tag, 0) + 1
        self._consume(tag, stopped=True, stored_first=not reach)
        if STOCK_RELIEF[tag][0] == "hunger":
            self._ate(self.last_time)
        self._grid_mirror()
        return True

    def unpack_item(self, uid: int) -> bool:
        """0.73.50: the driver opens the pack himself (the inventory button)."""
        it = self.storage.by_uid(uid) if self.storage is not None else None
        if it is None or not self.storage.unpack(it, force=True):
            return False
        self._grid_mirror()
        return True

    def drop_item(self, uid: int) -> bool:
        it = self.storage.by_uid(uid) if self.storage is not None else None
        if it is None:
            return False
        self.storage.remove(it)
        self._grid_mirror()
        return True

    def move_item(self, uid: int, space: str, x: int, y: int, turned: bool) -> bool:
        it = self.storage.by_uid(uid) if self.storage is not None else None
        if it is None or not self.storage.move(it, space, x, y, turned):
            return False
        self._grid_mirror()
        return True

    def inventory(self) -> list[dict]:
        """One row per item the truck has room for: have (cab + stored), min, max, room."""
        rows = []
        for t in STOCK_TAGS:
            room = self.space(t)
            if room <= 0 and self.total(t) <= 0:
                continue
            rows.append({"tag": t, "have": self.total(t), "cab": self.stock.get(t, 0) if t in self.have else 0,
                         "stored": self.hidden.get(t, 0), "min": self.target_min(t), "max": self.target_max(t),
                         "room": room})
        return rows

    def _cab_has(self, tag: str) -> bool:
        return self.config.stock_enabled and tag in self.have and self.stock.get(tag, 0) > 0

    def _stored_has(self, tag: str) -> bool:
        return self.config.stock_enabled and self.hidden.get(tag, 0) > 0

    def _available(self, tag: str, stopped: bool = False) -> bool:
        """At hand: the visible cab stock and the item for the road; stopped, also the stored stock."""
        return (self._cab_has(tag) or (self.config.carry_enabled and self.carry.get(tag, 0) > 0)
                or (stopped and self._stored_has(tag)))

    def _consume(self, tag: str, stopped: bool = False, stored_first: bool = False) -> None:
        """Use one: the visible cab stock first, then (stopped) the stored stock, then the item for the road.
        ``stored_first``: after a long stop the cabinets / fridge come first."""
        if stored_first and stopped and self._stored_has(tag):
            self.hidden[tag] -= 1
        elif self._cab_has(tag):
            self.stock[tag] -= 1
        elif stopped and self._stored_has(tag):
            self.hidden[tag] -= 1
        else:
            self.carry[tag] = 0
        for extra, pct in EXTRA_RELIEF.get(tag, {}).items():
            self.level[extra] = max(0.0, self.level[extra] - pct)
        need, relief = STOCK_RELIEF[tag]
        if relief is None:
            relief = self.config.coffee_relief
        elif isinstance(relief, tuple):
            relief = self.rng.uniform(*relief)
        self.level[need] = max(0.0, self.level[need] - relief)
        self.cruise_thr.pop(need, None)                   # next time another threshold
        self.consumed.append(tag)
        # 2026-11-09 (the maintainer: the microwave "ajunge la beeps, si continua"): no act_microwave with a meal any more - that
        # recording (fridge door, hum, beeps) played after every meal; the cab kitchen's microwave has its own sounds
        if tag == "snacks" and not stopped and self.rng.random() < 0.4:
            self.actions.append("act_bag")                # 0.55.11: out of the bag first
        self.actions.append(ACTION_SOUND[tag])
        if tag in ("water", "soda") and self.rng.random() < 0.35:
            self.actions.append("act_after_drink")        # a breath, now and then a burp
        if self.rng.random() < 0.6:                       # 0.55.10: now and then a word after it ( relief_*)
            self.actions.append(RELIEF_LINE[tag])

    def _road_thr(self, need: str) -> float:
        """The % from which the driver relieves ``need`` while cruising (rolled once, kept until he uses something)."""
        if need not in self.cruise_thr:
            lo, hi = sorted((self.config.cruise_thr_min, self.config.cruise_thr_max))
            self.cruise_thr[need] = self.rng.uniform(lo, hi)
        return self.cruise_thr[need]

    def _quick_stretch(self, now: float | None = None) -> None:
        if now is not None:
            self.last_quick = now
        lo, hi = sorted((self.config.cruise_stretch_min, self.config.cruise_stretch_max))
        self.stretched = self.rng.uniform(lo, hi)
        self.level["stretch"] -= self.stretched
        self.cruise_thr.pop("stretch", None)
        self.actions.append("act_stretch")
        if self.rng.random() < 0.5:
            self.actions.append("relief_stretch")

    def _meal_ok(self, game_time) -> bool:
        return self.last_meal is None or not isinstance(game_time, (int, float)) or \
            game_time - self.last_meal >= self.config.meal_gap_minutes or game_time < self.last_meal

    def _ate(self, game_time) -> None:
        if isinstance(game_time, (int, float)):
            self.last_meal = game_time

    def _after_long_stop(self, game_time) -> None:
        """A stop of an hour or more (sleep included): eat / drink what the cab stores, then pack the bag from it."""
        c = self.config
        for need, tags in (("hunger", ("meal", "snacks")), ("thirst", ("water", "soda")), ("fatigue", ("coffee",))):
            if self.level[need] < c.wake_at or (need == "hunger" and not self._meal_ok(game_time)):
                continue
            tag = next((t for t in tags if self._available(t, stopped=True)), None)
            if tag is None:
                continue
            self._consume(tag, stopped=True, stored_first=True)
            self.stop_used[need] = self.still_real
            if need == "hunger":
                self._ate(game_time)
        if self.food_pending and self._meal_ok(game_time):
            self.food_pending = False                  # the food bought before is breakfast now
            lo, hi, sound = FOOD_KINDS.get(self.food_kind, FOOD_KINDS["meal"])
            self.level["hunger"] = max(0.0, self.level["hunger"] - self.rng.uniform(lo, hi))
            self.actions.append(sound)
            self._ate(game_time)
        if not c.carry_enabled:
            return
        empty = not any(self.carry.get(t) for t in CARRY_TAGS)
        if not empty and self.rng.random() * 100 >= c.bag_topup_chance:
            return
        for tag in CARRY_TAGS:
            if self.carry.get(tag):
                continue
            if self._stored_has(tag):
                self.hidden[tag] -= 1
            elif self._cab_has(tag):
                self.stock[tag] -= 1
            else:
                continue                               # nothing of it left: bought at the next refuel
            self.carry[tag] = 1
            self.packed.append(tag)

    def _use_stock(self, game_time=None) -> None:
        c = self.config
        for tag in STOCK_TAGS:                 # water before soda for thirst
            need = STOCK_RELIEF[tag][0]
            if not self._available(tag, stopped=True) or self.level[need] < c.consume_at:
                continue
            if need == "hunger" and not self._meal_ok(game_time):
                continue                       # just ate: not another meal yet
            last = self.stop_used.get(need)
            if last is not None and self.still_real - last < c.retry_seconds:
                continue                       # tried a moment ago: again a bit later in a long stop
            self.stop_used[need] = self.still_real
            chance = 100 if self.level[need] >= 90 or self.still_real and (self.real_last or 0) < self.test_until \
                else c.consume_chance                                     # dying of thirst (or testing): he drinks
            if self.rng.random() * 100 >= chance:
                continue
            self._consume(tag, stopped=True)
            if need == "hunger":
                self._ate(game_time)

    def eat_at_stop(self) -> list[str]:
        """0.55.8: the store key at a truck stop - with shop_eat_chance % the driver eats / drinks right there
        (what the store charge already paid for): food waiting -> eaten now, thirst -> a water, tired -> a coffee."""
        self.actions = []
        if self.rng.random() * 100 >= self.config.shop_eat_chance:
            return []
        done = []
        if self.food_pending or self.level["hunger"] >= 30:
            lo, hi, sound = FOOD_KINDS.get(self.food_kind if self.food_pending else "meal", FOOD_KINDS["meal"])
            self.level["hunger"] = max(0.0, self.level["hunger"] - self.rng.uniform(lo, hi))
            self.food_pending = False
            self.actions.append(sound)
            done.append("food")
        if self.level["thirst"] >= 30:
            self.level["thirst"] = 0.0
            self.actions.append("act_water")
            done.append("water")
        if self.level["fatigue"] >= 30:
            self.level["fatigue"] = max(0.0, self.level["fatigue"] - self.config.coffee_relief)
            self.actions.append("act_coffee")
            done.append("coffee")
        return done

    def _cruise_try(self) -> None:
        """Steady highway driving: maybe a drink, a snack, a coffee or a short stretch in the seat."""
        c = self.config
        options, needs = [], set()
        for tag in STOCK_TAGS:
            need = STOCK_RELIEF[tag][0]
            if tag in STOP_ONLY:
                continue
            if need not in needs and self.level[need] >= self._road_thr(need) and self._available(tag):
                options.append(tag)
                needs.add(need)
        if (self.level["stretch"] >= self._road_thr("stretch") and self.real_last - self.last_quick >= c.stretch_cooldown) or \
                (self.real_last or 0) < self.test_until:
            options.append("stretch")
        testing = (self.real_last or 0) < self.test_until
        if testing and not options:
            options.append("stretch")
        if not options or (not testing and self.rng.random() * 100 >= c.cruise_chance):
            return
        pick = self.rng.choice(options)
        if pick == "stretch":
            self._quick_stretch(self.real_last)
        else:
            self._consume(pick)

    def _urgent_try(self) -> None:
        """A need above 90 % while driving anyhow: a drink or a snack from what is in reach (no meals, no stretch)."""
        options, needs = [], set()
        for tag in STOCK_TAGS:
            need = STOCK_RELIEF[tag][0]
            if tag in STOP_ONLY or need not in ("thirst", "hunger"):
                continue
            if need not in needs and self.level[need] >= 90 and self._available(tag):
                options.append(tag)
                needs.add(need)
        if options and self.rng.random() < 0.6:
            self._consume(self.rng.choice(options))

    def _purchases(self, purchases: dict) -> None:
        """``purchases``: rule id -> game time of its last charge (session ``last.<rule>``)."""
        for tag in CARRY_TAGS:
            rule = f"carry-{tag}"
            when = purchases.get(rule)
            if isinstance(when, (int, float)) and self.seen_purchases.get(rule) != when:
                first = rule not in self.seen_purchases
                self.seen_purchases[rule] = when
                if not (first and self.last_time is not None and when < self.last_time - 60):
                    self.carry[tag] = 1
        for need in NEEDS:
            rule = f"penalty-{need}"
            when = purchases.get(rule)
            if isinstance(when, (int, float)) and self.seen_purchases.get(rule) != when:
                self.seen_purchases[rule] = when
                self.penalty_due.discard(need)
        for need, rules in self.config.relief_rules.items():
            for rule in rules:
                when = purchases.get(rule)
                if not isinstance(when, (int, float)) or self.seen_purchases.get(rule) == when:
                    continue
                first = rule not in self.seen_purchases
                self.seen_purchases[rule] = when
                if first and self.last_time is not None and when < self.last_time - 60:
                    continue                   # an old purchase from before this app run
                tag = rule[len("supply-"):] if rule.startswith("supply-") else None
                if self.config.stock_enabled and tag in STOCK_TAGS:
                    if self.storage is not None:   # 0.73.49: what the grids still take, up to the driver's max
                        self._grid_fill(tag, max(0, self.target_max(tag) - self.total(tag)))
                        self._grid_mirror()
                        continue
                    # the gas station refilled up to the driver's max (0.73.48; was: everything full)
                    top = self.target_max(tag)
                    vis = min(self._cap(tag), top) if tag in self.have else 0
                    self.stock[tag] = vis if tag in self.have else self._cap(tag)
                    if tag in self.hidden_cap:
                        self.hidden[tag] = min(self.hidden_cap[tag], max(0, top - vis))
                    continue
                if need == "fatigue":
                    self.level["fatigue"] -= self.config.coffee_relief
                    self.actions.append("act_coffee")
                elif need == "thirst":
                    self.level["thirst"] = 0.0
                    self.actions.append("act_water")
                elif need == "hunger":
                    kind = FOOD_RULES.get(rule, "snack")
                    if not self.food_pending or FOOD_KINDS[kind][0] > FOOD_KINDS[self.food_kind][0]:
                        self.food_kind = kind  # the bigger one wins when two are waiting
                    self.food_pending = True   # eaten at the next stop

    # -- reading ---------------------------------------------------------------
    def context(self) -> dict:
        ctx = {f"need.{n}": round(self.level[n]) for n in NEEDS}
        if self.config.stock_enabled:
            for t in STOCK_TAGS:
                have = self.stock.get(t, 0) if t in self.have else 0
                cap = self._cap(t) if t in self.have else 0
                stored, scap = self.hidden.get(t, 0), self.hidden_cap.get(t, 0)
                ctx[f"stock.{t}"] = have + stored
                # 0.73.48: up to the driver's max; low = at / below his min (both default to the old values)
                ctx[f"stock_missing.{t}"] = max(0, self.target_max(t) - (have + stored))
                ctx[f"can_stock.{t}"] = bool(cap or scap)            # somewhere to keep it (visible or stored)
                ctx[f"stock_low.{t}"] = bool(cap or scap) and have + stored <= max(1 if self.target_max(t) else 0,
                                                                                   self.target_min(t))
            ctx["stock.drinks"] = ctx["stock.water"] + ctx["stock.soda"]
        if self.config.carry_enabled:
            for t in CARRY_TAGS:
                ctx[f"carry.{t}"] = self.carry.get(t, 0)
                ctx[f"carry_missing.{t}"] = int(not self._available(t))    # nothing at hand while driving
        if self.config.penalties:
            for n in NEEDS:
                ctx[f"penalty.{n}"] = n in self.penalty_due
        return ctx

    def stock_text(self) -> str:
        parts = []
        for t in STOCK_TAGS:
            vis = f"{self.stock.get(t, 0)}/{self._cap(t)}" if t in self.have else ""
            sto = f"stored {self.hidden.get(t, 0)}/{self.hidden_cap[t]}" if self.hidden_cap.get(t) else ""
            if vis or sto:
                parts.append(f"{t} " + " + ".join(x for x in (vis, sto) if x))
        return " · ".join(parts)

    def carry_text(self) -> str:
        return ", ".join(t for t in CARRY_TAGS if self.carry.get(t)) if self.config.carry_enabled else ""

    def status(self) -> dict:
        return {"levels": {n: round(self.level[n], 1) for n in NEEDS}, "food_pending": self.food_pending,
                "warn_at": self.config.warn_at, "stock": dict(self.stock)}

    # -- persistence -------------------------------------------------------------
    def save(self, path: Path) -> None:
        # only the settings the user changed: untouched ones follow new defaults after an update
        default = asdict(NeedsConfig())
        changed = {k: v for k, v in asdict(self.config).items() if v != default.get(k)}
        data = {"config_changed": changed, "stretch_v2": True, "food_v2": True, "level": self.level, "last_time": self.last_time,
                "food_pending": self.food_pending, "food_kind": self.food_kind, "seen_purchases": self.seen_purchases, "stock": self.stock,
                "hidden": self.hidden, "storage_key": self.storage_key,
                "penalty_due": sorted(self.penalty_due), "carry": self.carry, "cruise_thr": self.cruise_thr,
                "last_meal": self.last_meal,
                "storage": self.storage.to_dict() if self.storage is not None else None}
        try:
            tmp = Path(path).with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
            tmp.replace(path)
        except OSError:
            pass

    @classmethod
    def load(cls, path: Path) -> "DriverNeeds":
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        cfg = NeedsConfig()
        if "config_changed" in data:
            stored = data.get("config_changed") or {}
        else:                       # up to 0.17 the whole config was stored: keep only real changes
            stored = {k: v for k, v in (data.get("config") or {}).items() if DEFAULTS_0_17.get(k, object()) != v}
        if not data.get("stretch_v2") and stored.get("stretch_full") in (180, 240, 360):
            stored["stretch_full"] = {180: 600, 240: 720, 360: 900}[stored["stretch_full"]]   # old preset values
        for k, v in stored.items():
            if hasattr(cfg, k) and type(v) is type(getattr(cfg, k)):
                setattr(cfg, k, v)
        obj = cls(cfg)
        obj.level.update({k: float(v) for k, v in (data.get("level") or {}).items() if k in NEEDS})
        obj.last_time = data.get("last_time")
        obj.food_pending = bool(data.get("food_pending"))
        obj.food_kind = data.get("food_kind") if data.get("food_kind") in FOOD_KINDS else "meal"
        obj.seen_purchases = dict(data.get("seen_purchases") or {})
        obj.stock = {k: int(v) for k, v in (data.get("stock") or {}).items() if k in STOCK_TAGS}
        obj.hidden = {k: int(v) for k, v in (data.get("hidden") or {}).items() if k in STOCK_TAGS}
        obj.storage_key = data.get("storage_key") if data.get("food_v2") else None   # 0.55.8: refill once (meals)
        obj.penalty_due = {n for n in data.get("penalty_due") or [] if n in NEEDS}
        obj.carry = {k: 1 for k, v in (data.get("carry") or {}).items() if k in CARRY_TAGS and v}
        obj.last_meal = data.get("last_meal") if isinstance(data.get("last_meal"), (int, float)) else None
        obj.cruise_thr = {k: float(v) for k, v in (data.get("cruise_thr") or {}).items()
                          if k in NEEDS and isinstance(v, (int, float))}
        obj.last_nag = {n: 0.0 for n in NEEDS if obj.level[n] >= 99.95}   # already at max: no new penalty
        if isinstance(data.get("storage"), dict) and cfg.grid_storage:
            from .cab_storage import Storage
            obj.storage = Storage.from_dict(data["storage"])
            obj._grid_mirror()
        return obj


class CruiseDetector:
    """Steady highway driving, from the telemetry, fed about once a second.

    With probe 0.4.7+: cruise control on (``truck.cruise`` > 0), or the driver's own
    input calm (no brake, little steering) at a steady speed. Older probes: a steady
    speed alone. Either way at least ``min_kmh``, held for ``settle_seconds`` real seconds."""

    def __init__(self):
        self.since: float | None = None
        self.lo = self.hi = 0.0
        self.state = "off"                       # 0.55.13: why it is (not) cruising, for the once-a-minute log line

    def feed(self, now: float, speed_ms, cruise_ms=None, steering=None, brake=None, paused: bool = False,
             min_kmh: float = 60, settle_seconds: float = 45, band_kmh: float = 8) -> bool:
        if paused:
            self.state = "paused"
            return False
        kmh = abs(speed_ms) * 3.6 if isinstance(speed_ms, (int, float)) else 0.0
        cruise_on = isinstance(cruise_ms, (int, float)) and cruise_ms > 0
        calm, why = kmh >= min_kmh, f"slow {kmh:.0f} km/h"
        if isinstance(brake, (int, float)) and brake > 0.1:
            calm, why = False, "braking"
        if isinstance(steering, (int, float)) and abs(steering) > 0.25:
            calm, why = False, "steering"
        if calm and self.since is not None and not cruise_on:
            lo, hi = min(self.lo, kmh), max(self.hi, kmh)
            if hi - lo > band_kmh:               # speed changing: not cruising (yet)
                calm, why = False, f"speed changing {lo:.0f}-{hi:.0f} km/h"
            else:
                self.lo, self.hi = lo, hi
        if not calm:
            self.since = None
            if kmh >= min_kmh and not (isinstance(brake, (int, float)) and brake > 0.1):
                self.since, self.lo, self.hi = now, kmh, kmh     # a new steady window starts here
            self.state = "off: " + why
            return False
        if self.since is None:
            self.since, self.lo, self.hi = now, kmh, kmh
        held = now - self.since
        on = held >= settle_seconds
        how = "cruise control" if cruise_on else f"steady {kmh:.0f} km/h"
        self.state = f"{'on' if on else 'settling'}: {how}, {held:.0f}/{settle_seconds:.0f} s"
        return on
