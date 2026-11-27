"""0.73.49: the cab's storage as grids (the maintainer: "DayZ-like - every item has an icon, every storage space a limited room;
no water above the steering wheel, no snacks on the floor; a pack of water takes several squares and does not fit
everywhere"; "logic for the bag and the cool box too - I have them in the cab").

A storage space (Space) is a grid of w x h squares that accepts some kinds of items, within the driver's reach while
driving or only when stopped. An item (Kind) has a footprint (w x h, can be turned), carries some units of one need
stock (a pack of water = 6 waters) and kinds of its own (drink / pack / meal ...). The cab type decides the spaces;
the bag is the driver's own (it goes along to the next truck), the cool box is there when the cab shows one or the
driver says so.

This module only places things (pure, tested); companion/needs.py still decides when the driver eats / drinks -
cab_storage_sync keeps the two in step."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Kind:
    id: str
    stock: str              # the needs stock it counts for (water / soda / meal / snacks / coffee)
    w: int
    h: int
    units: int              # how many of the stock it holds when new
    tags: frozenset         # what spaces look at: small / bottle / can / pack / snack / hot / meal / pantry


def _k(id, stock, w, h, units, *tags):
    return Kind(id, stock, w, h, units, frozenset(tags))


KINDS = {k.id: k for k in (
    _k("water_bottle", "water", 1, 2, 1, "bottle", "drink"),
    _k("water_pack", "water", 3, 2, 6, "pack", "drink"),
    _k("soda_can", "soda", 1, 1, 1, "can", "drink", "small"),
    _k("soda_pack", "soda", 3, 2, 6, "pack", "drink"),
    _k("coffee_cup", "coffee", 1, 1, 1, "hot", "small"),
    _k("coffee_jar", "coffee", 2, 2, 10, "pantry"),
    _k("snack_bar", "snacks", 2, 1, 1, "snack", "small"),
    _k("biscuits", "snacks", 2, 1, 2, "snack"),
    _k("meal", "meal", 2, 2, 1, "meal"),
    # 0.74.23.21: items that are not a need of ours, kept as items
    _k("cigarettes", "cigarettes", 1, 1, 20, "small"),
    _k("first_aid_kit", "first_aid", 2, 2, 1, "pantry"),
    # 0.74.23.22: the cab kitchen (kitchen_ui.py) - a bag of groceries for the microwave, a cooked portion
    _k("groceries", "groceries", 2, 2, 1, "pantry"),
    _k("home_meal", "home_meal", 2, 1, 1, "meal", "pantry"),
)}
# what a shop sells first when it restocks (bigger first = fewer squares per unit)
BUY = {"water": ("water_pack", "water_bottle"), "soda": ("soda_pack", "soda_can"), "coffee": ("coffee_jar", "coffee_cup"),
       "snacks": ("biscuits", "snack_bar"), "meal": ("meal",)}


@dataclass(frozen=True)
class Space:
    id: str
    w: int
    h: int
    reach: bool             # within reach while driving
    accepts: frozenset      # item tags it takes (an item fits when it has one of them)
    own: bool = False       # the driver's own (the bag): it goes along to the next truck


def _s(id, w, h, reach, *accepts, own=False):
    return Space(id, w, h, reach, frozenset(accepts), own)


SMALL_REACH = ("small", "bottle", "snack", "hot", "can")
SPACES = {
    "dash": _s("dash", 6, 2, True, "small", "snack", "hot", "can"),           # the tray on top: nothing tall / heavy
    "cup_l": _s("cup_l", 1, 1, True, "hot", "can"),
    "cup_r": _s("cup_r", 1, 1, True, "hot", "can"),
    "door_l": _s("door_l", 2, 4, True, "bottle", "can", "snack", "small"),
    # 0.74.25.39 (the maintainer: "at the wheel only what is in the zone"): the passenger's door and the bag only when stopped
    "door_r": _s("door_r", 2, 4, False, "bottle", "can", "snack", "small"),
    "bag": _s("bag", 4, 4, False, "bottle", "can", "snack", "small", "hot", "pantry", own=True),
    "coolbox": _s("coolbox", 4, 3, True, "bottle", "can", "meal", "pack", "drink"),
    "overhead_1": _s("overhead_1", 6, 4, False, "bottle", "can", "snack", "small", "pack", "pantry"),
    "overhead_2": _s("overhead_2", 6, 4, False, "bottle", "can", "snack", "small", "pack", "pantry"),
    "overhead_3": _s("overhead_3", 6, 4, False, "bottle", "can", "snack", "small", "pack", "pantry"),
    "fridge": _s("fridge", 4, 4, False, "meal", "bottle", "can", "drink"),
    "under_bunk": _s("under_bunk", 8, 4, False, "bottle", "can", "snack", "small", "pack", "pantry"),
    "floor": _s("floor", 6, 6, False, "pack"),                               # behind the seats: packs only
}
# 0.74.25.39 (the maintainer: "a pack of water in your hand while driving - we drop the hands"): the two hand slots of
# 0.74.25.25 are gone; what a saved inventory held in them is put away on load (the bag first)
RETIRED = ("hand_l", "hand_r")
PACK_FIRST = ("floor", "under_bunk", "coolbox")
# 0.73.50: what comes out of a pack / jar one at a time (the maintainer agreed: refill at a stop, a pack falls apart below 3)
PIECE = {"water_pack": "water_bottle", "soda_pack": "soda_can", "coffee_jar": "coffee_cup"}
CARRY_PIECE = {"water": "water_bottle", "snacks": "snack_bar", "coffee": "coffee_cup"}
CAB_SPACES = {
    "daycab": ("dash", "cup_l", "cup_r", "door_l", "door_r", "floor"),
    "small_sleeper": ("dash", "cup_l", "cup_r", "door_l", "door_r", "overhead_1", "overhead_2", "under_bunk", "floor"),
    "big_sleeper": ("dash", "cup_l", "cup_r", "door_l", "door_r", "overhead_1", "overhead_2", "overhead_3", "fridge",
                    "under_bunk", "floor"),
}
CAB_SPACES["unknown"] = CAB_SPACES["small_sleeper"]


@dataclass
class Item:
    kind: str
    space: str
    x: int
    y: int
    turned: bool = False
    units: int = 0
    uid: int = 0            # stable id for the in-game window's clicks
    made: float = 0.0       # 0.74.23.22: cooked food - when it was cooked (game minutes; 0 = keeps)
    hot_until: float = 0.0  # hot until then
    out_since: float = 0.0  # out of the fridge since (0 = in the cold)
    spoiled: bool = False   # 0.74.25.25: gone bad - it stays until thrown away, it cannot be eaten

    @property
    def size(self) -> tuple[int, int]:
        k = KINDS[self.kind]
        return (k.h, k.w) if self.turned else (k.w, k.h)


@dataclass
class Storage:
    spaces: list = field(default_factory=list)     # space ids of this cab (+ bag / cool box)
    items: list = field(default_factory=list)
    next_uid: int = 1
    unpack_below: int = 3          # a pack with fewer left falls apart into loose pieces (0 = never)

    def _new(self, kind, space, x, y, turned, units) -> Item:
        it = Item(kind, space, x, y, turned, units, self.next_uid)
        self.next_uid += 1
        self.items.append(it)
        return it

    def by_uid(self, uid: int):
        return next((i for i in self.items if i.uid == uid), None)

    # -- which spaces --------------------------------------------------------------------------------------------
    @classmethod
    def for_cab(cls, cab: str | None, bag: bool = True, coolbox: bool = False) -> "Storage":
        ids = list(CAB_SPACES.get(cab or "unknown") or CAB_SPACES["unknown"])
        if bag:
            ids.append("bag")
        if coolbox:
            ids.append("coolbox")
        return cls(ids, [])

    def set_spaces(self, ids: list) -> list:
        """Another cab (or the bag / cool box switched): what no longer has its space comes out (returned)."""
        self.spaces = list(ids)
        out = [i for i in self.items if i.space not in self.spaces]
        self.items = [i for i in self.items if i.space in self.spaces]
        return out

    # -- placing --------------------------------------------------------------------------------------------------
    def accepts(self, space: str, kind: str) -> bool:
        return space in self.spaces and bool(SPACES[space].accepts & KINDS[kind].tags)

    def _cells(self, space: str, skip=None) -> set:
        taken = set()
        for it in self.items:
            if it.space != space or it is skip:
                continue
            w, h = it.size
            taken.update((it.x + dx, it.y + dy) for dx in range(w) for dy in range(h))
        return taken

    def fits(self, kind: str, space: str, x: int, y: int, turned: bool = False, skip=None) -> bool:
        if not self.accepts(space, kind):
            return False
        k, sp = KINDS[kind], SPACES[space]
        w, h = (k.h, k.w) if turned else (k.w, k.h)
        if x < 0 or y < 0 or x + w > sp.w or y + h > sp.h:
            return False
        taken = self._cells(space, skip)
        return not any((x + dx, y + dy) in taken for dx in range(w) for dy in range(h))

    def find_spot(self, kind: str, prefer_reach: bool | None = None, skip=None, first: str | None = None,
                  only: tuple | None = None):
        """(space, x, y, turned) - the first free spot, the spaces in reach first (or last when prefer_reach=False);
        ``first``: try this space before the others; ``only``: just these spaces."""
        order = [s for s in self.spaces if only is None or s in only]
        if prefer_reach is not None:
            order.sort(key=lambda s: SPACES[s].reach != prefer_reach)
        if "pack" in KINDS[kind].tags:                 # heavy packs go low first: the floor, under the bunk
            order.sort(key=lambda s: PACK_FIRST.index(s) if s in PACK_FIRST else len(PACK_FIRST))
        if first in order:
            order.remove(first)
            order.insert(0, first)
        for sp in order:
            if not self.accepts(sp, kind):
                continue
            S = SPACES[sp]
            for turned in (False, True):
                for y in range(S.h):
                    for x in range(S.w):
                        if self.fits(kind, sp, x, y, turned, skip):
                            return sp, x, y, turned
        return None

    def add(self, kind: str, units: int | None = None, prefer_reach: bool | None = None) -> Item | None:
        spot = self.find_spot(kind, prefer_reach)
        if spot is None:
            return None
        sp, x, y, turned = spot
        return self._new(kind, sp, x, y, turned, KINDS[kind].units if units is None else units)

    def move(self, it: Item, space: str, x: int, y: int, turned: bool | None = None) -> bool:
        turned = it.turned if turned is None else turned
        if not self.fits(it.kind, space, x, y, turned, skip=it):
            return False
        it.space, it.x, it.y, it.turned = space, x, y, turned
        return True

    def remove(self, it: Item) -> None:
        self.items = [i for i in self.items if i is not it]

    # -- counting (what the needs see) ----------------------------------------------------------------------------
    def units(self, stock: str, reach: bool | None = None) -> int:
        return sum(i.units for i in self.items if KINDS[i.kind].stock == stock
                   and (reach is None or SPACES[i.space].reach == reach))

    def room_for(self, stock: str) -> int:
        """How many more units of the stock would fit if the shop sold its packs / pieces now (a dry run)."""
        grids = {}
        mine = list(self.spaces)
        for sp in mine:                                # one occupancy grid per space, filled greedily (fast: no copies)
            S = SPACES[sp]
            g = [[False] * S.w for _ in range(S.h)]
            for x, y in self._cells(sp):
                if 0 <= x < S.w and 0 <= y < S.h:
                    g[y][x] = True
            grids[sp] = g
        n = 0
        for kind in BUY.get(stock, ()):
            k = KINDS[kind]
            for sp in mine:
                if not self.accepts(sp, kind):
                    continue
                S, g = SPACES[sp], grids[sp]
                for w, h in ((k.w, k.h), (k.h, k.w)):
                    for y in range(S.h - h + 1):
                        for x in range(S.w - w + 1):
                            if all(not g[y + dy][x + dx] for dy in range(h) for dx in range(w)):
                                for dy in range(h):
                                    for dx in range(w):
                                        g[y + dy][x + dx] = True
                                n += k.units
        return n

    def take(self, stock: str, n: int = 1, reach_only: bool = False) -> int:
        """Use n units: from what is in reach first, an opened pack before a new one, the smallest first. Returns how
        many came out. An empty item is gone (the bottle is drunk, the pack is used up)."""
        got = 0
        while got < n:
            pool = [i for i in self.items if KINDS[i.kind].stock == stock and i.units > 0
                    and (not reach_only or SPACES[i.space].reach)]
            if not pool:
                break
            pool.sort(key=lambda i: (not SPACES[i.space].reach, i.units == KINDS[i.kind].units, i.units))
            it = pool[0]
            it.units -= 1
            got += 1
            self._after_take(it)
        return got

    # -- 0.73.50: packs ----------------------------------------------------------------------------------------------
    def unpack(self, it: Item, force: bool = False) -> bool:
        """The pack / jar falls apart into its loose pieces, in the same space first, then wherever they fit. If they do
        not all fit, it stays a pack (nothing is lost). ``force``: the driver's button (any count)."""
        piece = PIECE.get(it.kind)
        if piece is None or it.units <= 0 or (not force and not (0 < it.units < self.unpack_below)):
            return False
        if it.kind == "coffee_jar" and not force:
            return False                               # a jar is not "opened into" cups - only made one at a time
        old = (it.space, it.x, it.y, it.turned, it.units)
        self.remove(it)
        placed = []
        for _ in range(it.units):
            spot = self.find_spot(piece, prefer_reach=False, first=old[0])   # where it was, else stored (not at hand)
            if spot is None:
                for p in placed:
                    self.remove(p)
                self.items.append(it)                  # back as it was
                return False
            sp, x, y, turned = spot
            placed.append(self._new(piece, sp, x, y, turned, KINDS[piece].units))
        return True

    def _after_take(self, it: Item) -> None:
        if it.units <= 0:
            self.remove(it)
        elif it.kind in PIECE and it.kind != "coffee_jar":
            self.unpack(it)

    def refill_reach(self, stock: str, want: int) -> dict:
        """At a stop: the driver puts what he keeps at hand back within reach - pieces taken out of packs / jars
        (an opened one first), loose pieces moved out of storage. Returns {"from_pack": n, "moved": n}."""
        done = {"from_pack": 0, "moved": 0}
        reach_ids = tuple(s for s in self.spaces if SPACES[s].reach)
        while self.units(stock, reach=True) < want:
            src = [i for i in self.items if KINDS[i.kind].stock == stock and not SPACES[i.space].reach and i.units > 0]
            loose = [i for i in src if i.kind not in PIECE and "meal" not in KINDS[i.kind].tags]
            packs = sorted((i for i in src if i.kind in PIECE), key=lambda i: i.units)
            moved = False
            for it in loose:
                spot = self.find_spot(it.kind, prefer_reach=True, skip=it, only=reach_ids)
                if spot is not None:
                    sp, x, y, turned = spot
                    it.space, it.x, it.y, it.turned = sp, x, y, turned
                    done["moved"] += it.units
                    moved = True
                    break
            if not moved:
                for pk in packs:
                    piece = PIECE[pk.kind]
                    spot = self.find_spot(piece, prefer_reach=True, only=reach_ids)
                    if spot is None:
                        continue
                    sp, x, y, turned = spot
                    self._new(piece, sp, x, y, turned, KINDS[piece].units)
                    pk.units -= 1
                    self._after_take(pk)
                    done["from_pack"] += 1
                    moved = True
                    break
            if not moved:
                break                                  # nothing more to take or no room at hand
        return done

    def put_in(self, space: str, kind: str) -> Item | None:
        """One piece into that space (the bag), else anywhere in reach, else anywhere."""
        for only in ((space,), tuple(s for s in self.spaces if SPACES[s].reach), None):
            spot = self.find_spot(kind, only=only)
            if spot is not None:
                sp, x, y, turned = spot
                return self._new(kind, sp, x, y, turned, KINDS[kind].units)
        return None

    def take_at(self, stock: str, n: int, reach: bool) -> int:
        """n units out of the spaces in reach (or the stored ones): an opened item first."""
        got = 0
        for it in sorted((i for i in self.items if KINDS[i.kind].stock == stock and SPACES[i.space].reach == reach),
                         key=lambda i: i.units):
            while it.units > 0 and got < n:
                it.units -= 1
                got += 1
            self._after_take(it)
            if got >= n:
                break
        return got

    def put_pieces(self, stock: str, n: int, reach_only: bool = True) -> int:
        """Single pieces (bottles, cans, bars, cups) into the spaces in reach - what the driver keeps at hand."""
        piece = BUY.get(stock, ())[-1:] or ()
        put = 0
        for kind in piece:
            while put < n:
                spot = self.find_spot(kind, prefer_reach=True)
                if spot is None or (reach_only and not SPACES[spot[0]].reach):
                    break
                sp, x, y, turned = spot
                self._new(kind, sp, x, y, turned, KINDS[kind].units)
                put += KINDS[kind].units
        return put

    def buy(self, stock: str, n: int, prefer_reach: bool = False) -> int:
        """The shop brings n units: packs where they fit (they go to storage), then pieces. Returns what found room."""
        put = 0
        for kind in BUY.get(stock, ()):
            k = KINDS[kind]
            while n - put >= k.units:
                if self.add(kind, prefer_reach=prefer_reach if k.units == 1 else False) is None:
                    break
                put += k.units
        return put

    # -- saving ----------------------------------------------------------------------------------------------------
    def to_dict(self) -> dict:
        return {"spaces": list(self.spaces), "items": [[i.kind, i.space, i.x, i.y, int(i.turned), i.units]
                                                        + ([i.made, i.hot_until, i.out_since, int(i.spoiled)]
                                                           if i.made else [])
                                                        for i in self.items]}

    @classmethod
    def from_dict(cls, d: dict) -> "Storage":
        st = cls([s for s in (d or {}).get("spaces") or [] if s in SPACES], [])
        held = []
        for row in (d or {}).get("items") or []:
            try:
                kind, sp, x, y, turned, units = row[:6]
                made, hot, out, bad = (float(v) for v in (list(row[6:10]) + [0, 0, 0, 0])[:4])
            except (TypeError, ValueError):
                continue
            if kind not in KINDS or int(units) <= 0:
                continue
            if sp in RETIRED:
                held.append((kind, int(units), made, hot, out, bad))
            elif st.fits(kind, sp, int(x), int(y), bool(turned)):
                it = st._new(kind, sp, int(x), int(y), bool(turned), int(units))
                it.made, it.hot_until, it.out_since, it.spoiled = made, hot, out, bool(bad)
        for kind, units, made, hot, out, bad in held:      # what was in the hands: put away, the bag first
            spot = st.find_spot(kind, first="bag")
            if spot is not None:
                it = st._new(kind, *spot, units)
                it.made, it.hot_until, it.out_since, it.spoiled = made, hot, out, bool(bad)
        return st
