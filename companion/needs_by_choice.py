"""0.74.23.30: the needs are met only when YOU choose (the maintainer 2026-10-29: "we drop everything we had at first - the
chance that the driver eats, showers + the time skip - you do them only when you want; and the money penalty above
the threshold goes too").

Once: the rules that charged a meal / a shower / supplies / a penalty by chance at a refuel or a sleep are switched off
in the player's rules file (enabled: false - the rule stays, it can be switched on again), and the needs' automatic
habits (a drink while cruising, buying for the road, a stretch at a red light, the cab stock at stops) and penalties
go off. The fuel itself, a motel in a day cab and the truck's own supplies stay."""
from __future__ import annotations

import json
from pathlib import Path

AUTO_RULES = ("sleep-sleeper-shower", "refuel-commodities", "refuel-meal", "supply-coffee", "supply-water",
              "supply-soda", "supply-snacks", "supply-toiletries", "supply-air_freshener", "supply-reading",
              "supply-first_aid", "supply-pet", "carry-water", "carry-coffee", "carry-snacks", "need-water",
              "need-coffee", "need-food", "penalty-hunger", "penalty-thirst", "penalty-fatigue", "penalty-stretch",
              "refuel-coffee", "refuel-drink", "refuel-snack")
NEEDS_OFF = ("penalties", "cruise_enabled", "carry_enabled", "light_stretch", "stock_enabled")
SETTINGS_OFF = ("shop_at_parking", "shop_after_sleep")


def rules_off(path: Path) -> list:
    """The automatic rules -> enabled: false in the player's rules file. Returns the ids switched off."""
    p = Path(path)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    off = []
    for r in data.get("rules") or []:
        if r.get("id") in AUTO_RULES and r.get("enabled", True):
            r["enabled"] = False
            off.append(r["id"])
    if off:
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
    return off


def needs_off(cfg) -> list:
    off = []
    for k in NEEDS_OFF:
        if getattr(cfg, k, False):
            setattr(cfg, k, False)
            off.append(k)
    return off
