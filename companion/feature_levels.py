"""0.74.23.24: every gameplay card of Settings on Easy / Medium / Real / Custom (the maintainer 2026-10-29: "rebuild the whole app
on easy, medium, real and custom - then there aren't all the config fields at every function; you set each one or
everything to REAL and that's it. Custom shows what's there now, with a default button to the last preset. It's too
cluttered and scares even me, who asked for it").

A card (a settings_schema feature) on a level shows no values: only its switch, its buttons, its status, the keys and
paths it has (never a difficulty) and its panel. Custom shows every value, with "Back to <the last level>". Changing a
value somewhere else makes the card Custom by itself: the level shown is always the one its values match.

What a level sets, per value:
  * the 0.47 tables (presets.PAGES: the driver's needs, the CB, traffic, the camera) where they have the value - there
    "real" is harder than today's defaults (their "medium"), as it always was;
  * today's default for everything else (Easy / Medium tables per value: proposed, then reviewed - LEVEL_VALUES).
Never set by a level: keys, paths, the Windows switches, volumes, sounds, where the phone sits, the cards that write
the game's mod folder (they need the game closed and a rebuild) and the categories that are preferences, not
difficulty (general, keys, menus, phone, radio, map, voices, mods, debug).

Kept in the settings: fp_levels {card: level picked}, fp_last {card: the last level}, fp_custom {card: {key: value}} =
the card's own values when it left Custom (they come back with Custom - the global switch never loses them)."""
from __future__ import annotations

import json
from pathlib import Path

from . import presets as pr
from . import settings_schema as ss

# 2026-11-05 (the maintainer: "easy, medium, real, custom don't do much any more - Default and Custom; Default is Real"): one
# level, shown as "Default" (its values = the old Real), and Custom. The old Easy / Medium tables stay only for the
# move (first_run): a card whose values were on one of them goes to Default; one with its own values stays Custom.
LEVELS = ("real",)
OLD_LEVELS = ("easy", "medium", "real")
ALL = LEVELS + ("custom",)
# the categories with a difficulty (the maintainer's "the whole app" - the rest are preferences, shown as they are)
CATEGORIES = ("bank", "camera", "cb", "hours", "cargo", "economy", "needs", "scenes", "pretrip", "traffic", "sleep",
              "parking", "weather")
FREE_KINDS = ("key", "spfkey", "text", "order", "multi")
FREE_STORES = ("sys", "kb", "season", "cab", "vol")
FREE_WORDS = ("sound", "volume", "_vol", "corner", "hud_scale", "radio_scale", "scale_radius", "skin", "lang",
              "channel", "path", "transcript", "banner", "bright", "icons", "opacity", "style", "radar", "_key",
              "driver_name", "nas")
# Easy / Medium values per key beyond the 0.47 tables (data/feature_levels.json: {"easy": {key: value}, "medium":
# {...}, "real": {...}} -  proposes, reviewed); a value outside its field's limits is left out
DATA = Path(__file__).resolve().parent / "data" / "feature_levels.json"


def _load() -> dict:
    try:
        d = json.loads(DATA.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    return {lv: dict((d.get(lv) or {}) if isinstance(d, dict) else {}) for lv in ("easy", "medium", "real")}


LEVEL_VALUES: dict[str, dict[str, object]] = _load()


def free(x: ss.Field) -> bool:
    """A value no level sets (always shown on the card)."""
    store, _, name = x.key.partition(".")
    return x.kind in FREE_KINDS or store in FREE_STORES or any(w in name for w in FREE_WORDS)


def has_levels(f: ss.Feature) -> bool:
    return (not f.mod and not f.debug and ss.category(f) in CATEGORIES
            and any(not free(x) for x in f.fields))


def tunables(f: ss.Feature) -> list:
    return [x for x in f.fields if not free(x)] if has_levels(f) else []


def value_for(store, x: ss.Field, level: str):
    """What this level puts in this value (None = the level does not know it: left as it is): the reviewed table
    (data/feature_levels.json), else the 0.47 one, else today's default - a value its field refuses is skipped."""
    from .settings_store import clean
    old = {}
    for page in pr.PAGES.values():
        old.update(page.get(level, {}))
    for table in (LEVEL_VALUES.get(level, {}), old):
        if x.key in table:
            v = clean(x, table[x.key])
            if v is not None:
                return v
    return store.default(x.key)


def _same(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return bool(a) == bool(b) if isinstance(a, bool) and isinstance(b, bool) else a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) < 1e-6
    return a == b


def matches(store, f: ss.Feature, level: str) -> bool:
    for x in tunables(f):
        want = value_for(store, x, level)
        if want is not None and not _same(store.get(x.key), want):
            return False
    return True


def level_of(settings, store, f: ss.Feature) -> str | None:
    """The card's level now (None = a card without levels): the one picked if its values still match, else the
    first that matches (real, medium, easy), else custom."""
    if not has_levels(f):
        return None
    picked = (settings.get("fp_levels") or {}).get(f.id)
    if picked == "custom":
        return "custom"
    if picked in LEVELS and matches(store, f, picked):
        return picked
    for lv in LEVELS:
        if matches(store, f, lv):
            return lv
    return "custom"


def last_of(settings, f: ss.Feature) -> str:
    lv = (settings.get("fp_last") or {}).get(f.id)
    return lv if lv in LEVELS else "real"


def set_level(settings, store, f: ss.Feature, level: str, keep: dict | None = None) -> bool:
    """Put one card on a level (Custom = its own values back). Returns True when values changed. keep = the three
    dicts to update instead of the settings (set_all saves them once)."""
    if level not in ALL or not has_levels(f):
        return False
    now = level_of(settings, store, f)
    own = keep is None
    if own:
        keep = {k: dict(settings.get(k) or {}) for k in ("fp_levels", "fp_last", "fp_custom")}
    levels, last, custom = keep["fp_levels"], keep["fp_last"], keep["fp_custom"]
    changed = False
    if level == "custom":
        if now in LEVELS:
            last[f.id] = now
        for k, v in (custom.get(f.id) or {}).items():
            x = next((y for y in tunables(f) if y.key == k), None)
            if x is not None and not _same(store.get(k), v):
                store.set(k, v, x)
                changed = True
    else:
        if now == "custom":                               # its own values are kept for Custom
            custom[f.id] = {x.key: store.get(x.key) for x in tunables(f)}
        for x in tunables(f):
            want = value_for(store, x, level)
            if want is not None and not _same(store.get(x.key), want):
                store.set(x.key, want, x)
                changed = True
        last[f.id] = level
    levels[f.id] = level
    if own:
        for k, v in keep.items():
            settings.set(k, v)
    return changed


def set_all(settings, store, level: str) -> list:
    """Every card on one level (the maintainer: "everything on REAL and that's it"); a card on Custom keeps its own values
    for Custom. Returns the cards whose values changed."""
    if level not in LEVELS:
        return []
    keep = {k: dict(settings.get(k) or {}) for k in ("fp_levels", "fp_last", "fp_custom")}
    out = [f for f in cards() if set_level(settings, store, f, level, keep)]
    for k, v in keep.items():
        settings.set(k, v)
    return out


def cards() -> list:
    """Every card with levels (debug ones included: has_levels leaves them out). FW-15 (audit 2026-11-03): in the
    Framework only the cards of this run's addons - a switched-off addon keeps its values (a global level skips it)."""
    from .edition import dev
    if dev():
        return [f for f in ss.features() if has_levels(f)]
    from . import release_scope as rs
    return [f for f in ss.features() if has_levels(f) and rs.public(f)]


def global_level(settings, store) -> str | None:
    """easy / medium / real when every card is on it, None when they differ."""
    seen = {level_of(settings, store, f) for f in cards()}
    return seen.pop() if len(seen) == 1 else None


def first_run(settings, store) -> None:
    """2026-11-05: the move to Default + Custom, once (a new install too). A card on Easy / Medium / Real (its values
    match one of them) goes to Default = the old Real; a card on Custom, or with values of its own, stays Custom with
    them untouched. Every "back to" becomes Default."""
    if settings.get("fp_v2"):
        return
    keep = {k: dict(settings.get(k) or {}) for k in ("fp_levels", "fp_last", "fp_custom")}
    for f in cards():
        picked = keep["fp_levels"].get(f.id)
        if picked == "custom" or not any(matches(store, f, lv) for lv in OLD_LEVELS):
            keep["fp_levels"][f.id] = "custom"
            continue
        set_level(settings, store, f, "real", keep)
    keep["fp_last"] = {k: "real" for k in keep["fp_last"]}
    for k, v in keep.items():
        settings.set(k, v)
    settings.set("fp_v1", True)
    settings.set("fp_v2", True)
