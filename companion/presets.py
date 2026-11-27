"""0.47: Easy / Medium / Real on every gameplay settings page, plus "Advanced" for everything.

One table, so a preset can change without touching UI code. A key is "<where>.<name>":
  s.<key>      a plain app setting (app_settings.DEFAULTS)
  needs.<attr> DriverNeeds.config (needs.json)
  cond.<attr>  Condition.config (settings "condition_cfg")
  park.<attr>  Parking.config (settings "parking_cfg")
Medium is always today's defaults (a test checks it), so choosing Medium = Restore default.
Generated mods (traffic room, parking, physics, economy build) are never switched by a preset: they write files into
the game's mod folder, so they stay explicit choices under Advanced.
"""
from __future__ import annotations

PRESET_NAMES = ("easy", "medium", "real")

PAGES: dict[str, dict[str, dict[str, object]]] = {
    "st_money": {      # what the app charges for the trucker's life (fuel, food, insurance ...) and how
        "easy": {"s.economy_percent": {"vanilla": 50, "gdc": 50, "custom": 50}, "s.live_charging": False},
        "medium": {"s.economy_percent": {"vanilla": 100, "gdc": 100, "custom": 100}, "s.live_charging": False},
        "real": {"s.economy_percent": {"vanilla": 100, "gdc": 100, "custom": 100}, "s.live_charging": True},
    },
    "st_needs": {      # the driver: needs, condition, full truck stops
        "easy": {"needs.fatigue_full": 1320, "needs.thirst_full": 720, "needs.hunger_full": 1440,
                 "needs.stretch_full": 900, "needs.penalties": False, "needs.nag": False,
                 "cond.break_every": 180, "park.busy": 25},
        "medium": {"needs.fatigue_full": 990, "needs.thirst_full": 470, "needs.hunger_full": 960,
                   "needs.stretch_full": 720, "needs.penalties": True, "needs.nag": True,
                   "cond.break_every": 120, "park.busy": 50},
        "real": {"needs.fatigue_full": 900, "needs.thirst_full": 360, "needs.hunger_full": 720,
                 "needs.stretch_full": 600, "needs.penalties": True, "needs.nag": True,
                 "cond.break_every": 105, "park.busy": 65},
    },
    "st_cb": {         # 2026-11-10: s.cb_cutoff_chance = the top of the road-rage reaction range (a third of it .. it)
        "easy": {"s.cb_density": "rare", "s.cb_remark_chance": 15, "s.cb_cutoff_chance": 15},
        "medium": {"s.cb_density": "normal", "s.cb_remark_chance": 30, "s.cb_cutoff_chance": 30},
        "real": {"s.cb_density": "real", "s.cb_remark_chance": 40, "s.cb_cutoff_chance": 45},
    },
    "st_traffic": {    # rush hour, inspections, long stops
        "easy": {"s.traffic_strength": "mild", "s.inspections": False, "s.insp_police_check": 50,
                 "s.long_stop_chance": 5},
        "medium": {"s.traffic_strength": "normal", "s.inspections": True, "s.insp_police_check": 70,
                   "s.long_stop_chance": 15},
        "real": {"s.traffic_strength": "strong", "s.inspections": True, "s.insp_police_check": 85,
                 "s.long_stop_chance": 25},
    },
    # "st_camera": gone 2026-11-05 with the old interior camera (MotionCab owns the driver's head)
    "st_econ_mod": {   # only what the next economy / physics build uses; building stays a button
        "easy": {"s.econ_preset": "relaxed", "s.phys_preset": "real"},
        "medium": {"s.econ_preset": "real", "s.phys_preset": "real"},
        "real": {"s.econ_preset": "real", "s.phys_preset": "heavy"},
    },
}


# Pages without levels (a price list, the tachograph law, the phone layout, volumes): only the module switch, one line
# that explains the page, and "Advanced" to show everything.
ADVANCED_ONLY = ("st_prices", "st_tacho", "st_phone", "st_sounds")


class Target:
    """Where preset values are read from / written to. The app passes getters and setters for each store."""

    def __init__(self, settings, needs_cfg=None, cond_cfg=None, park_cfg=None):
        self.settings, self.cfg = settings, {"needs": needs_cfg, "cond": cond_cfg, "park": park_cfg}

    def get(self, key: str):
        where, name = key.split(".", 1)
        if where == "s":
            return self.settings.get(name)
        obj = self.cfg.get(where)
        return getattr(obj, name, None) if obj is not None else None

    def set(self, key: str, value) -> None:
        where, name = key.split(".", 1)
        if where == "s":
            self.settings.set(name, value)
            return
        obj = self.cfg.get(where)
        if obj is not None:
            setattr(obj, name, value)


def current(page: str, target: Target) -> str:
    """Which preset the page matches right now: easy / medium / real, or "custom"."""
    for name in PRESET_NAMES:
        if all(target.get(k) == v for k, v in PAGES[page][name].items()):
            return name
    return "custom"


def apply(page: str, name: str, target: Target) -> list[str]:
    """Write a preset; returns the stores touched ("s", "needs", "cond", "park") so the app can save them."""
    touched = set()
    for k, v in PAGES[page][name].items():
        target.set(k, v)
        touched.add(k.split(".", 1)[0])
    return sorted(touched)
