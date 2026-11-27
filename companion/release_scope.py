"""0.74.24: the confirmed-only version (the maintainer 2026-10-29: "a version with ONLY what is confirmed and works - we test it
until it is bulletproof, then the next half-built or not-tested-enough feature"; a audit: public / lab / retired).

Public = what the maintainer saw working in game: the CB, the needs, the tachograph, the economy mod, the weather applied in the
game - plus what keeps the app alive (settings, keys, updates, start). Everything else is in the lab: its Settings card
is hidden and its switch is off (the value it had is kept in "scope_saved", so a feature comes back as it was when it
moves to public). Settings > Debug > "Show the lab" shows the lab cards again, for testing one at a time.
A feature moves to public here, one at a time, once it is confirmed in game."""
from __future__ import annotations

from . import settings_schema as ss

PUBLIC = {
    # confirmed in game (the maintainer 2026-10-29)
    "cb", "cb_lib", "cb_rage", "cb_wx",                      # the CB
    "needs", "supplies", "shop",                             # the driver's needs
    "tacho", "duty",                                         # hours of service
    "econ_mod", "bundle", "market", "prices", "live_charge", "bank",   # the economy mod (as tested) and the charges
    "game_wx", "storm", "wx_fog", "live_wx", "map_cover",   # the weather applied in the game
    # 0.74.25.33: "climate_live" (the SPF climate dials, the old live light) back to the lab - the maintainer: "it got stuck and
    # is not quite right"; the live light moves to ReShade (TL_LiveLight.fx, the ReShade card)
    "scenes",                                                # 0.74.23.28: the police stops (the maintainer: "the police is ok again")
    "sleep",                                                 # 0.74.23.33: our sleep anywhere (the maintainer: "we promised it")
    "inventory", "radial", "radial_x", "radio",              # 0.74.23.36: the maintainer uses them (I, Z, X, R / [ ] / - =)
    "window_block",                                          # 0.74.23.39: the game's own option, asked by the maintainer
    "promo",                                                 # 0.74.26: Patreon / Discord / YouTube (Base)
    "walk",                                                  # 0.74.26: walking on foot (the maintainer: tested, in Base)
    # what keeps the app alive
    "general", "look", "display", "startup", "updates", "keys", "newprofile", "quiet", "game_plugins", "mods_found",
    "voice",
}
# lab switches that are not a card's own switch
EXTRA_OFF = ("kitchen_on", "cab_points_on", "mod_rstop", "mod_seat", "mod_physics", "mod_rain",
             "mod_used_fleet", "mod_light", "mod_smoke", "sky_on", "daylight_mod", "cargo_mod", "traffic_mod",
             "park_mod", "lights_mod", "inv_on", "radial_on", "radial_x_on", "mods_menu_on", "fleet_overlay",
             "reshade_light", "reshade_on")


# 2026-11-05 (the maintainer: "the wheel moves by itself and nothing else tells you why - no visible wind, no sound, no lean;
# put it in the LAB until we have something concrete - a new player would not know why his truck drives badly"):
# settings that are LAB-only inside a public card. Hidden, and read as off, while the LAB is not shown.
LAB_FIELDS = {"s.grip_fx": False, "s.grip_wind": False, "s.grip_lean": False, "s.grip_strength": None,
              "s.grip_wind_min": None, "s.grip_invert": None, "s.grip_lean_max": None,
              # 2026-11-07 (the maintainer: "Gogo cu ele. Le poti scrie, le lasi in lab"): the truck wash on foot, the tyre
              # sync with our Tyre wear build, the grip with the tyres' wear - written, not tried in game
              "s.wash_on": False, "s.wash_truck_min": None, "s.wash_truck_max": None, "s.wash_rig_min": None,
              "s.wash_rig_max": None, "s.wash_truck_minutes": None, "s.wash_rig_minutes": None,
              "s.pw_on": None, "s.pw_secs": None, "s.pw_floor_min": None, "s.pw_floor_max": None,   # 2026-11-10
              "s.tyre_sync": False, "s.grip_wear": False,
              # dev 2026-11-07 (the maintainer: "Apuca-te de tot din dev, si cand e gata ... muta in LAB"): the ADR course at
              # the recruitment agency (adr_course.py, core 0.9.68)
              "s.adr_course": False, "s.adr_hint": None, "s.adr_fee": None, "s.adr_hours": None,
              # 2026-11-09 (dev): refuel on foot (foot_fuel_ui.py, core 0.9.73)
              "s.foot_on": False, "s.foot_marker": None, "s.foot_hose": None, "s.foot_rate": None, "s.foot_fine": None, "s.foot_fine_usd": None, "s.foot_fine_odds": None}


def lab_field(key: str) -> bool:
    return key in LAB_FIELDS


def lab_value(settings, key: str, value):
    """A LAB-only setting's value as the app must use it: its off value while the LAB is not shown."""
    if key in LAB_FIELDS and LAB_FIELDS[key] is not None and not lab_shown(settings):
        return LAB_FIELDS[key]
    return value


# 2026-11-05 (the maintainer: the LAB for the paying Patreon tiers): a Base build shows the lab only while this PC's Patreon
# tier allows it (addons_ui._lab_gate sets it from early_access.lab); the dev edition is not gated.
LAB_OK = False


def lab_shown(settings) -> bool:
    return bool(settings.get("scope_lab")) and (LAB_OK or not _base())


def _base() -> bool:
    from .edition import edition
    return edition() == "base"


def public(f: ss.Feature) -> bool:
    if _base():                                  # 0.74.26: a Base build = its modules' cards (tiers.locked hides the rest)
        from .modules import features_of
        return f.id in features_of("base") or f.debug
    return f.id in PUBLIC or f.debug


def visible(settings, f: ss.Feature) -> bool:
    return public(f) or lab_shown(settings)


def lab_switches() -> list:
    """Every setting the lab turns off: the lab cards' own "s.<key>" switches and the extra ones."""
    keys = [f.on[2:] for f in ss.features() if not public(f) and f.on and f.on.startswith("s.")]
    return list(dict.fromkeys(keys + list(EXTRA_OFF)))


def lab_store_switches() -> list:
    """The lab cards' switches kept in another store (needs., park., cond., duty., ...): set through the Store."""
    return [f.on for f in ss.features() if not public(f) and f.on and not f.on.startswith("s.")]


def promote(settings, store=None) -> list:
    """A feature moved to public since the lab was switched off: its switch back as it was (once)."""
    saved = settings.get("scope_saved") or {}
    done = list(settings.get("scope_promoted") or [])
    back = []
    for f in ss.features():
        if not public(f) or not f.on or f.on not in saved or f.on in done:
            continue
        old = saved[f.on]
        if f.on.startswith("s."):
            settings.set(f.on[2:], old)
        elif store is not None:
            try:
                store.set(f.on, old)
            except Exception:  # noqa: BLE001
                continue
        done.append(f.on)
        back.append(f.on)
    if back:
        settings.set("scope_promoted", done)
    return back


def apply(settings, store=None) -> list:
    """Once: every lab switch off, its old value kept. Returns what was switched off."""
    if _base():                                  # 0.74.26: a Base build holds its own switches (tiers.enforce)
        settings.set("scope_v1", True)
        return []
    if settings.get("scope_v1"):
        promote(settings, store)
        return []
    saved, off = {}, []
    for k in lab_switches():
        saved["s." + k] = settings.get(k)
        if settings.get(k) not in (False, None):
            settings.set(k, False)
            off.append(k)
    if store is not None:
        for k in lab_store_switches():
            try:
                saved[k] = store.get(k)
                if store.get(k):
                    store.set(k, False)
                    off.append(k)
            except Exception:  # noqa: BLE001 - a store that is not there yet
                continue
    settings.set("scope_saved", saved)
    settings.set("scope_v1", True)
    return off
