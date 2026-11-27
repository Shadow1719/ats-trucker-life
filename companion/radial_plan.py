"""0.74.8: the actions ring on X, two levels and adaptive (the maintainer: "it gets crowded - propose something"; then: "I like
B - and A+B if it is organic: favorites that favour themselves by frequent use"; 's mockup, approved).

* ADAPTIVE: the ring holds only what makes sense now - driving: CB reports, Radio; parked (parking brake): Services,
  Radio, Cabin; on foot: the walk's own short list (store, pre-trip, dispatch, a break) - no radio on foot.
* TWO LEVELS: the first ring = categories; holding the mouse on one opens its items on an outer arc (max 6); a click
  on an item does it. A category with one usable item shows that item directly; a short ring (on foot) is flat.
* ORGANIC FAVORITES: what you use most in a state grows into a direct wedge of the first ring (up to 2). They stay
  where they are (muscle memory): a slot changes only when another action clearly beats it (1.5x), uses fade slowly
  (each use multiplies the others by 0.97 - half after ~23 uses), a new favorite is marked once. A favorite also stays in its category.
Pure logic here (testable); radial_ui.py feeds it and sends the rows to the probe (radial.hpp draws them).
"""
from __future__ import annotations

from pathlib import Path

ICONS = Path(__file__).resolve().parent / "assets" / "inventory"     # <set>/<kind>.png (CC0, see LICENSE-CC0.md there)
ICON_SETS = ("gamey", "photo", "flat")

CATS = {"cb": ("cb_police", "cb_accident", "cb_roadwork", "cb_traffic", "cb_debris", "cb_weather"),
        "radio": ("radio", "radio_next", "radio_prev"),
        "services": ("weigh", "sleep", "pretrip", "noloads"),
        "cabin": ("mc_seat", "cab_light"),         # 2026-11-07 LAB: the cab light (the game's own, core CABCTL)
        "glass": ("defrost",)}                     # 2026-11-10: TruckerLifeLook's defroster (look_link.py)
STATE_CATS = {"driving": ("cb", "radio", "glass"), "parked": ("services", "radio", "cabin", "glass")}
FOOT = ("pretrip", "noloads")        # on foot: no radio (the maintainer), flat
CAT_ICON = {"cb": "cb_police", "radio": "radio", "services": "pretrip", "cabin": "mc_seat", "glass": "defrost"}
FAV_SLOTS = 2
FAV_MIN = 2.5          # uses (decayed) before something can become a favorite
FAV_BEAT = 1.5         # a newcomer replaces a favorite only when it is this much more used
DECAY = 0.97          # per use, the others fade (half after ~23 uses): favorites must not flicker
FLAT_MAX = 6           # this many usable actions or fewer: no categories, the items themselves


def state_of(moving: bool, parked: bool, on_foot: bool) -> str:
    if on_foot:
        return "foot"
    if parked and not moving:
        return "parked"
    return "driving"


class Usage:
    """{"scores": {state: {id: score}}, "slots": {state: [id, ...]}, "new": {state: id}} - kept in the settings."""

    def __init__(self, data: dict | None = None):
        d = data if isinstance(data, dict) else {}
        self.scores = {k: dict(v) for k, v in (d.get("scores") or {}).items() if isinstance(v, dict)}
        self.slots = {k: list(v) for k, v in (d.get("slots") or {}).items() if isinstance(v, list)}
        self.new = dict(d.get("new") or {})

    def to_dict(self) -> dict:
        return {"scores": self.scores, "slots": self.slots, "new": self.new}

    def record(self, state: str, aid: str) -> None:
        sc = self.scores.setdefault(state, {})
        for k in list(sc):
            sc[k] = round(sc[k] * DECAY, 4)
            if sc[k] < 0.05:
                del sc[k]
        sc[aid] = round(sc.get(aid, 0.0) + 1.0, 4)
        self._promote(state)

    def _promote(self, state: str) -> None:
        sc = self.scores.get(state, {})
        slots = self.slots.setdefault(state, [])
        slots[:] = [s for s in slots if sc.get(s, 0.0) >= 0.5]            # forgotten: the slot frees
        best = sorted((a for a in sc if a not in slots and sc[a] >= FAV_MIN), key=lambda a: -sc[a])
        if not best:
            return
        cand = best[0]
        if len(slots) < FAV_SLOTS:
            slots.append(cand)
            self.new[state] = cand
            return
        weakest = min(range(len(slots)), key=lambda i: sc.get(slots[i], 0.0))
        if sc[cand] > FAV_BEAT * sc.get(slots[weakest], 0.0):
            slots[weakest] = cand                                          # in ITS place: the others do not move
            self.new[state] = cand

    def favorites(self, state: str) -> list:
        return list(self.slots.get(state, []))

    def seen(self, state: str) -> str | None:
        """The favorite to mark as new this time (once)."""
        return self.new.pop(state, None)


def plan(rows, state: str, favorites=(), new_fav: str | None = None) -> list:
    """rows: the usable actions [(id, label, sub, ok)] (the player's ticks and what is installed already applied) ->
    the ring: [(id, label, sub, ok, parent, flags)]; parent "" = first ring, "cat:x" = inside category x; flags "f" =
    a favorite, "fn" = a favorite new this time. Categories are rows with id "cat:x" (never picked)."""
    by_id = {r[0]: r for r in rows}
    if state == "foot":
        ids = [a for a in FOOT if a in by_id]
        return [(*by_id[a], "", "") for a in ids]
    cats = [(c, [a for a in CATS[c] if a in by_id]) for c in STATE_CATS.get(state, ())]
    cats = [(c, items) for c, items in cats if items]
    if sum(len(items) for _, items in cats) <= FLAT_MAX:
        out = [(*by_id[a], "", "") for _, items in cats for a in items]
    else:
        out = []
        for c, items in cats:
            if len(items) == 1:
                out.append((*by_id[items[0]], "", ""))
                continue
            out.append((f"cat:{c}", c, str(len(items)), True, "", "c"))
            out += [(*by_id[a], f"cat:{c}", "") for a in items]
    top_ids = {r[0] for r in out if not r[4]}
    for f in favorites:
        if f in by_id and f not in top_ids:
            out.append((*by_id[f], "", "fn" if f == new_fav else "f"))
    return out
