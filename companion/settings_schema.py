"""0.69: every setting of the app, described once. v5 (Tk), v6 and v7 (web) all draw their Settings from this list, so a
setting added here shows up everywhere and none of them has to send the player back to another UI.

A feature = one thing the app does: a switch (on), the values behind it (fields, shown under "Advanced"), the buttons
it needs (actions), what runs after a change (apply), and "needs ATS closed" for the generated mods (mod=True).
Values are addressed as "<store>.<name>" (settings_store.Store reads and writes them):

  s.<key>            app_settings (settings.json)          needs.<attr>       the driver's needs (needs.json)
  cond.<attr>        driver condition (condition_cfg)       park.<attr>        full truck stops (parking_cfg)
  tacho.<attr>       the tachograph (tachograph.json)      ow.<attr>          heavy loads (overweight_cfg)
  loy.<attr>         loyalty cards (loyalty_cfg)            duty.<attr>        duty status (duty_cfg)
  maint.<attr>       maintenance (maint_cfg)                mc.<k>             load market numbers (market_cfg)
  uf.<k>             used fleet (used_fleet_cfg)            seat.<k> / rstop.<k>  custom seat / stop-sign values
  vol.<k>            volumes                                eco.<k>            price-profile percentages
  qg.<k>             quiet game pop-ups                     cab.<k>            the phone's place in this truck
  season.<s>.<f>     season hint table                      in.<key>.<item>    an item of a list setting
  sys.<what>         Windows state (start with ATS, desktop shortcut)

Nothing in here touches tkinter; labels are i18n keys (formatted with lo / hi).
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

PAGES = ("general", "driver", "hours", "money", "roads", "weather", "cb", "cab", "mods")
# 0.73.47 (the maintainer: "the settings fill up again with every new feature - a long list on the left, each with ONLY its
# own settings, like Adobe's Preferences"): the Settings window's categories. Every feature MUST name one here
# (test_settings_schema fails otherwise), so a new feature lands in its own small place, never on a crowded page.
# 0.74.9 (the maintainer: "see what each settings menu holds, reorganise them so they make sense, categories alphabetical"):
# grouped by topic - what the player looks for, not how it is built - and sorted A-Z by their English label
# (test_settings_schema checks the order).
CATEGORIES = ("bank", "camera", "cb", "debug", "general", "hours", "menus", "keys", "cargo", "map", "mods", "economy",
              "needs", "phone", "scenes", "pretrip", "radio", "traffic", "sleep", "voices", "parking", "weather")
CATEGORY = {
    "bank": "bank",
    "camera": "camera", "walk": "camera", "seat": "camera", "hold": "camera", "bunk": "camera", "window_block": "camera",
    "cb": "cb", "cb_rage": "cb", "cb_lib": "cb", "cb_wx": "cb",
    "debug": "debug", "dbg_scenes": "debug", "dbg_driver": "debug", "dbg_world": "debug", "dbg_wx": "debug",
    "dbg_walk": "debug", "dbg_truck": "debug", "dbg_grip": "debug", "dbg_spawn": "debug", "dbg_snd": "debug", "sky_test": "debug", "dbg_gfx": "debug", "dbg_phys": "debug", "dbg_wind": "debug", "dbg_tyre": "debug", "dbg_fuel": "debug", "dbg_tour": "debug", "dbg_cabpts": "debug",
    "promo": "general",                                      # 0.74.26: first in General (the maintainer: "in sight")
    "look": "general", "general": "general", "startup": "general", "display": "general", "quiet": "general",
    "newprofile": "general", "updates": "general",
    "tacho": "hours", "duty": "hours", "inspections": "hours", "cal_log": "hours",
    "inventory": "menus", "radial": "menus", "radial_x": "menus", "fleet": "menus",
    "keys": "keys",
    "cargo": "cargo", "market": "cargo", "market_day": "cargo", "overweight": "cargo", "waits": "cargo",
    "live_wx": "map", "map_cover": "map", "live_charge": "map",
    "bundle": "mods", "econ_mod": "mods", "physics": "mods", "game_settings": "mods", "open_world": "mods", "adr_course": "mods", "visuals": "mods", "used_fleet": "mods", "game_plugins": "mods", "cab_kitchen": "general",
    "mods_found": "mods", "mods_settings": "mods", "mods_menu": "mods", "engine_smoke": "mods", "reshade": "mods",
    "economy": "economy", "ins_premium": "economy", "truck": "economy", "prices": "economy", "loyalty": "economy", "foot_fuel": "economy", "pump": "economy", "unlocks": "economy",
    "needs": "needs", "supplies": "needs", "shop": "needs",
    "phone": "phone", "phone_cab": "phone", "phone_notes": "phone", "phone_web": "phone",
    "scenes": "scenes", "knock": "scenes",
    "pretrip": "pretrip", "pt_findings": "pretrip", "spare_tire": "pretrip", "maint": "pretrip",
    "radio": "radio",
    "grip": "traffic", "flat_tyres": "traffic", "traffic": "traffic", "traffic_mod": "traffic", "lights": "traffic", "rstop": "traffic",
    "sleep": "sleep", "condition": "sleep",
    "voice": "voices", "reactions": "voices",
    "parking": "parking", "park_mod": "parking", "long_stop": "parking",
    "game_wx": "weather", "storm": "weather", "wx_fog": "weather", "rain_mod": "weather", "alerts": "weather", "climate_live": "weather",
    "skies": "weather", "daylight": "weather", "season": "weather", "light_mod": "weather",
}
# the Easy / Medium / Real bar sits on the category that holds most of what the preset sets
CAT_PRESET = {"needs": "st_needs", "economy": "st_money", "cb": "st_cb", "traffic": "st_traffic",
              "mods": "st_econ_mod"}
# an old page link (setup cards, st_* keys) opens its first category
PAGE_CAT = {"general": "general", "driver": "needs", "hours": "hours", "money": "economy", "roads": "traffic",
            "weather": "weather", "cb": "cb", "cab": "radio", "mods": "mods"}
# the Easy / Medium / Real table (presets.PAGES) per page
PAGE_PRESET = {"driver": "st_needs", "money": "st_money", "cb": "st_cb", "roads": "st_traffic",
               "mods": "st_econ_mod"}


@dataclass(frozen=True)
class Field:
    key: str                       # accessor
    kind: str                      # bool / int / num / choice / text / key (app hotkey) / spfkey (SPF key)
    label: str                     # i18n key
    lo: float | None = None
    hi: float | None = None
    step: float = 1
    unit: str = ""
    choices: tuple = ()            # (value, i18n key)
    wide: bool = False             # a long text (a path)


@dataclass(frozen=True)
class Feature:
    id: str
    page: str
    title: str                     # i18n key
    hint: str | None = None        # i18n key: one line under the title
    on: str | None = None          # accessor of the main switch
    fields: tuple = ()
    actions: tuple = ()            # (action id, i18n key)
    panel: str | None = None       # a special part (keys, loyalty cards, prices ...): settings_tk / web draw it
    apply: str | None = None       # what runs after a change (settings_store.APPLY)
    mod: bool = False              # writes into the game's mod folder / config: "needs ATS closed"
    status: bool = False           # shows a status line (the app fills it)
    debug: bool = False            # only with Settings > General > debug tools
    tags: tuple = ()               # extra search words
    on_label: str | None = None    # i18n key of the switch's own text (ON_LABEL)


# 0.73.55: what each radial ring may hold (radial_ui.py keeps the same lists; a test checks they match)
RADIAL_WEDGES = ('water', 'soda', 'coffee', 'snacks', 'meal', 'stretch', 'inventory')
def _genres() -> tuple:
    """0.74.26 (the maintainer: "the genres as tags - pick what you want"): every genre with a stream, most stations first."""
    try:
        from collections import Counter
        from .radio_tuner import load
        c = Counter(str(st.get("genre") or "").lower() for st in load() if st.get("url") and st.get("genre"))
        c.pop("unknown", None)
        return tuple((g, "@" + g.title().replace("Npr", "NPR").replace("R&B", "R&B")) for g, _n in c.most_common())
    except Exception:  # noqa: BLE001 - no station list: no tags
        return ()


def _base_view(feats: list) -> list:
    """0.74.26: a Base build's Settings (modules.BASE_VIEW)."""
    from dataclasses import replace

    from .modules import BASE_ACTIONS, BASE_HINT, BASE_VIEW
    fields = {x.key: x for f in feats for x in f.fields}
    out = []
    for f in feats:
        if f.id not in BASE_VIEW:
            out.append(f)
            continue
        keys = BASE_VIEW[f.id]
        if keys is None:
            continue
        out.append(replace(f, fields=tuple(fields[k] for k in keys if k in fields), actions=BASE_ACTIONS.get(f.id, ()),
                           hint=BASE_HINT.get(f.id, f.hint), mod=False if f.id == "keys" else f.mod,
                           panel=None if f.id in ("keys", "updates") else f.panel))
    return out


def _ring(ids):
    """0.74.26: a Base build lists only the ring items its modules add (modules.radial_of)."""
    from .edition import edition
    if edition() != "base":
        return ids
    from .modules import radial_of
    return tuple(i for i in ids if i in radial_of("base"))


RADIAL_ACTIONS = ('cb_police', 'cb_accident', 'cb_roadwork', 'cb_traffic', 'cb_debris', 'cb_weather', 'weigh', 'sleep', 'pretrip', 'noloads', 'radio', 'radio_next', 'radio_prev', 'mc_seat', 'laptop', 'cab_light', 'defrost')



def B(key, label):
    return Field(key, "bool", label)


def N(key, label, lo, hi, step=1, unit=""):
    return Field(key, "int" if float(step).is_integer() and float(lo).is_integer() else "num", label, lo, hi, step, unit)


def C(key, label, values, prefix=None):
    """A choice; values are (value, i18n key) pairs or plain values labelled prefix + value."""
    ch = tuple(v if isinstance(v, tuple) else (v, (prefix or "") + str(v)) for v in values)
    return Field(key, "choice", label, choices=ch)


def T(key, label, wide=False):
    return Field(key, "text", label, wide=wide)


def O(key, label, ids, prefix):
    """0.73.56: an ordered list with a tick per row (the radial rings): value = ids in order, "-id" = off."""
    return Field(key, "order", label, choices=tuple((i, prefix + i) for i in ids))


def M(key, label, values):
    """0.74.26: tags to pick from (value = the picked ids, in the order they were picked)."""
    return Field(key, "multi", label, choices=tuple(values))


def K(key, label):
    return Field(key, "key", label)


@lru_cache(maxsize=1)
def features() -> tuple:
    """The Settings of this build: every card in dev; a Base build's own view (modules.BASE_VIEW)."""
    from .edition import dev as _dev
    allf = all_features()
    return allf if _dev() else tuple(_base_view(list(allf)))


@lru_cache(maxsize=1)
def all_features() -> tuple:
    """Every card as written (0.74.26: a Base build hides some of its own - their values still exist and the map's
    buttons, for one, still set them: see by_id_all). Base's cards are here; every addon's come from its
    actions_<group>.py, loaded by name (ADDON_CARDS) - a build without the module simply has none of them."""
    from . import keybinds as kbm
    from .voice import VOLUME_KEYS
    KINDS = ("thunderstorm", "tornado", "winter", "flood", "wind", "other")
    from .edition import dev as _dev
    F = [
        (0, Feature("look", "general", "skin_card", "skin_hint",
                fields=(C("s.ui_skin", "skin_card", ("v6", "v7"), "skin_"),), apply="skin", tags=("ui", "v6", "v7"))),
        (1, Feature("general", "general", "general",
                fields=(C("s.fuel_unit", "units", (("l", "unit_metric"), ("gal", "unit_us"))),
                        B("s.on_top", "on_top"),
                        # 0.78.2 (the maintainer: "the other 2 prompt skins, with an option to switch") - 's three
                        C("s.prompt_style", "prompt_style", (("3", "prompt_s3"), ("1", "prompt_s1"), ("2", "prompt_s2")))),
                apply="general",
                # 0.74.25.29: the debug cards moved to their own window (dev builds only - the Base app has none)
                actions=(("diag_export", "export"), ("diag_send", "diag_send"))   # 0.76.0: to support, asks first
                + ((("devtools", "devtools_open"),) if _dev() else ()),
                status=True)),
        (3, Feature("startup", "general", "startup_card",
                fields=(B("sys.autostart", "autostart"), B("sys.shortcut", "shortcut")), status=True)),
        (4, # 0.73.85: test ATS without the app - park our SPF files outside plugins/ instead of deleting them by hand
        Feature("game_plugins", "general", "gp_card", "gp_hint", fields=(B("sys.game_plugins", "gp_switch"),),
                status=True, tags=("spf", "probe", "plugins", "game folder", "uninstall", "disable", "test"))),
        (5, Feature("display", "general", "display_card",
                fields=(B("s.show_trailer_damage", "show_trailer"), B("s.fleet_tab", "fleet_on"), B("s.ledger_on", "ledger_on"),
                        B("s.trip_summary", "trip_c")),
                apply="display")),
        (6, Feature("keys", "general", "kb_card", "kb_hint",
                fields=(B("s.app_keys_first", "kb_c_first"),) + tuple(Field(f"kb.{g}.{a}", "spfkey", lab) for g, a, _d, lab in kbm.ACTIONS),
                actions=(("kb_save", "kb_save"),), status=True, mod=True, tags=("hotkey", "keyboard"))),
        (10, Feature("updates", "general", "upd_card", "upd_hint",
                fields=(C("s.update_channel", "upd_channel", ("stable", "test"), "upd_ch_"),
                        T("s.update_nas_path", "upd_nas_path", wide=True),
                        B("s.update_check", "upd_update_check"), B("s.update_auto", "upd_update_auto")),
                actions=(("upd_check", "upd_check_now"), ("upd_install", "upd_install"), ("upd_list", "upd_list")),
                panel="versions", status=True)),
        (11, # 0.74.26: the promo module (Base) - Patreon / Discord / YouTube
        Feature("promo", "general", "promo_title", "promo_hint",
                actions=(("promo_addons", "promo_b_addons"), ("promo_patreon", "promo_b_patreon"), ("promo_discord", "promo_b_discord"),
                         ("promo_youtube", "promo_b_youtube")), tags=("patreon", "discord", "youtube", "support"))),
        (35, # 0.73.54: the actions ring (CB reports, scale, shop, sleep, pre-trip, no loads, radio)
        Feature("radial_x", "driver", "radx_card", "radx_hint", on="s.radial_x_on", fields=(K("s.radial_x_key", "rad_k"),)
                + (O("s.radial_x_items", "rad_order", _ring(RADIAL_ACTIONS), "rin_"),),
                tags=("radial", "wheel", "cb", "report", "scale", "weigh", "shop", "sleep", "pre-trip", "radio", "keys"))),
        (43, Feature("tacho", "hours", "tacho_settings",
                fields=tuple(N("tacho." + k, "t_" + k, 1, 30000, unit="min") for k in
                             ("day_drive", "week_drive", "two_weeks_drive", "day_rest", "week_rest", "shift_length", "week_length"))
                + (B("tacho.show_remaining", "show_remaining"), B("tacho.speed_warning", "speed_warn"),
                   N("tacho.speed_tolerance_kmh", "tacho_tol", 0, 50, unit="km/h"), B("tacho.voice", "voice"),
                   B("tacho.announce_speed_limit", "voice_limit"), T("tacho.hotkey", "hotkey"),
                   C("s.tacho_voice", "tacho_voice_c", (("navigator", "tv_navigator"), ("tachograph", "tv_tachograph"),
                                                        ("files", "tv_files"))),
                   C("s.tacho_week_when", "tacho_c_week_when", (("day_end", "tww_day_end"), ("button", "tww_button"),
                                                                   ("off", "tww_off")))),
                actions=(("tacho_usa", "preset_usa"), ("tacho_eu", "preset_eu"), ("open_sounds", "sounds")),
                apply="tacho", status=True, tags=("hos", "hours of service"))),
        (69, Feature("live_wx", "weather", "live_card", "live_hint", on="s.map_on",
                fields=(C("s.wx_source", "live_n_wx_source", ("off", "app", "live"), "wxsrc_"),
                        B("s.map_precip", "live_c_map_precip"), B("s.map_clouds", "live_c_map_clouds"),
                        B("s.map_alerts", "live_c_map_alerts"), B("s.map_route", "live_c_map_route"),
                        B("s.map_wind", "live_c_map_wind"), B("s.map_temp", "live_c_map_temp"),
                        B("s.live_radar", "live_c_live_radar"), B("s.wx_fusion", "live_c_fusion"), B("s.live_clouds", "live_c_live_clouds"),
                        B("s.map_night_auto", "live_c_map_night_auto"),
                        B("s.map_calib", "map_calib"), B("s.map_trail", "map_trail"),
                        N("s.map_trail_km", "map_trail_km", 50, 3000, 50, "km"),
                        C("s.map_base", "live_n_map_base", ("satellite", "dark", "light", "osm"), "mapbase_"),
                        C("s.map_radar", "live_n_map_radar", ("rainviewer", "iem"), "mapradar_"),
                        C("s.map_radar_style", "live_n_map_radar_style", ("blue", "classic"), "mapstyle_"),
                        N("s.map_opacity", "live_n_map_opacity", 0.2, 1.0, 0.05), N("s.live_interval_min", "live_n_live_interval_min", 5, 120),
                        N("s.live_min_rain_mm", "live_n_live_min_rain_mm", 0, 5, 0.1), N("s.live_confirm", "live_n_live_confirm", 1, 6)),
                actions=(("map_open", "live_open"),), tags=("radar", "map"))),
        (70, Feature("map_cover", "weather", "cover_title", "cover_hint", actions=(("cover_scan", "cover_scan"),),
                status=True, tags=("dlc", "map mod", "sectors", "coverage"))),
        (71, Feature("game_wx", "weather", "gw_title", "gw_hint", on="s.wx_apply",
                fields=(B("s.wx_apply_live", "gw_c_wx_apply_live"), B("s.wx_rain", "gw_c_wx_rain"), B("s.wx_thunder", "gw_c_wx_thunder"),
                        B("s.wx_sway", "gw_c_wx_sway"), B("s.wx_instant", "gw_c_wx_instant"), N("s.wx_transition_min", "gw_n_wx_transition", 0, 70, 5, "min"),
                        N("s.wx_lease_s", "gw_n_wx_lease_s", 10, 600),
                        N("s.wx_min_interval_s", "gw_n_wx_min_interval_s", 5, 600), N("s.wx_rain_step", "gw_n_wx_rain_step", 0.02, 0.5, 0.01),
                        N("s.wx_ramp", "gw_n_wx_ramp", 0, 1, 0.01),
                        N("s.wx_sky_min_s", "gw_n_wx_sky_min_s", 0, 3600, 60, "s"),
                        N("s.wx_settle_s", "gw_n_wx_settle_s", 0, 300, 5, "s")), status=True)),
        (72, Feature("storm", "weather", "storm_title", on="s.wx_storm",
                fields=(N("s.wx_storm_pct", "gw_n_wx_storm_pct", 0, 300, 10, "%"),), tags=("fog", "downpour"))),
        (73, # 0.73.15: fog / mist from the model's hours, drawn as a fog density - nice weather too
        Feature("wx_fog", "weather", "wxfog_title", "wxfog_hint", on="s.wx_fog", tags=("fog", "mist", "morning"))),
        (80, Feature("alerts", "weather", "alert_title", "alert_hint", on="s.alert_on",
                fields=(B("s.alert_warnings_only", "alert_c_alert_warnings_only"), B("s.alert_sound", "alert_c_alert_sound"),
                        B("s.alert_banner", "alert_c_alert_banner"), B("s.alert_ingame", "alert_c_alert_ingame"),
                        C("s.alert_min_severity", "alert_n_alert_min_severity", ("Moderate", "Severe", "Extreme"), "sev_"))
                + tuple(B("in.alert_kinds." + k, "alert_ev_" + k) for k in KINDS)
                + (N("s.alert_volume", "alert_n_alert_volume", 0, 100), N("s.alert_tone_s", "alert_n_alert_tone_s", 1, 10),
                   N("s.alert_ahead_h", "alert_n_alert_ahead_h", 0.5, 12, 0.5), N("s.alert_poll_min", "alert_n_alert_poll_min", 2, 60),
                   N("s.alert_ingame_s", "alert_n_ingame_s", 2, 30, unit="s"), N("s.alert_banner_s", "alert_n_banner_s", 0, 300, 5, "s")),
                actions=(("alert_test", "alert_test"),))),
        (87, # 0.72: local radio - real stations by where the truck really is, worn down at the edge, R = next
        Feature("radio", "cab", "radio_title", "radio_hint", on="s.radio_on",
                fields=(N("s.radio_volume", "radio_volume", 0, 100, 5, "%"), M("s.radio_genres", "radio_genres", _genres()),
                        B("s.radio_am", "radio_am"), N("s.radio_scale", "radio_scale", 1, 20, 1, "x"),
                        K("s.radio_key", "radio_key"), N("s.radio_hold_ms", "radio_n_hold", 300, 3000, 100, "ms"),
                        K("s.radio_vol_down_key", "radio_vol_down_key"), K("s.radio_vol_up_key", "radio_vol_up_key"),
                        K("s.radio_seek_up_key", "radio_seek_up_key"), K("s.radio_seek_down_key", "radio_seek_down_key"),
                        N("s.radio_vol_step", "radio_n_step", 1, 25, 1, "%"), B("s.radio_block_game", "radio_c_block"),
                        B("s.radio_pause_with_game", "radio_c_pause"), B("s.radio_in_game", "radio_c_in_game"),
                        N("s.radio_game_gain", "radio_n_gain", 0, 400, 5, "%"),
                        N("s.radio_spk_x", "radio_n_spk_x", -1.5, 1.5, 0.05, "m"),
                        N("s.radio_spk_y", "radio_n_spk_y", -1.0, 1.0, 0.05, "m"),
                        N("s.radio_spk_z", "radio_n_spk_z", -1.0, 2.0, 0.05, "m")),
                status=True, tags=("radio", "music", "fm", "am", "station"))),
        # (88) "camera", the old interior camera: gone 2026-11-05 (the maintainer: "we stayed on MotionCab completely") - its
        # values stay (cam_enabled off), so the core keeps standing back; MotionCab is switched in the Addons tab
        (90, # 0.73.69 (the maintainer: "W A S D sometimes move the truck when you walk in the cab or outside"): probe 0.8.38
        # 0.74.26 (docs/MODULAR_BASE.md): walking on foot is its own card (the Base "walk" module) - out of the pre-trip
        Feature("walk", "cab", "walk_title", "walk_hint", on="s.door_exit_on", on_label="walk_on",
                fields=(N("duty.walk_eye", "walk_n_eye", 1.2, 2.2, 0.05, "m"),
                        N("duty.walk_speed", "walk_n_speed", 0.5, 3.0, 0.1, "m/s"),
                        N("duty.walk_radius", "walk_n_radius", 5, 300, 5, "m"), B("duty.walk_collide", "walk_c_collide"),
                        B("duty.walk_bob", "walk_c_bob"), B("duty.walk_door", "walk_c_door"),
                        N("duty.walk_door_m", "walk_n_door", 1, 10, 0.5, "m"),
                        B("s.walk_own_keys", "walk_c_own_keys"),
                        # 0.74.24.2 / core 0.9.6: the game's own ground and walls (our PhysX queries, W2/W3)
                        B("duty.walk_physics", "walk_c_physics"),
                        B("s.walk_steps_on", "walk_c_steps"), B("s.cab_sounds_on", "walk_c_sounds"),
                        # 2026-11-07 LAB: our truck wash on foot at a fuel station (truck_wash.py, wash_ui.py)
                        B("s.wash_on", "wash_c_on"),
                        N("s.wash_truck_min", "wash_n_truck_min", 0, 1000, 5, "$"),
                        N("s.wash_truck_max", "wash_n_truck_max", 0, 1000, 5, "$"),
                        N("s.wash_rig_min", "wash_n_rig_min", 0, 2000, 5, "$"),
                        N("s.wash_rig_max", "wash_n_rig_max", 0, 2000, 5, "$"),
                        N("s.wash_truck_minutes", "wash_n_truck_minutes", 5, 120, 5, "min"),
                        N("s.wash_rig_minutes", "wash_n_rig_minutes", 5, 180, 5, "min"),
                        # 2026-11-10 LAB: the pressure washer on foot (truck_wash.PressureWash)
                        B("s.pw_on", "pw_c_on"), N("s.pw_secs", "pw_n_secs", 20, 900, 10, "s"),
                        N("s.pw_floor_min", "pw_n_floor_min", 0, 90, 1, "%"), N("s.pw_floor_max", "pw_n_floor_max", 0, 90, 1, "%")),
                tags=("walk", "on foot", "get out", "door", "footsteps"))),
        (91, Feature("hold", "cab", "hold_title", "hold_hint", on="s.hold_on", on_label="hold_on",
                fields=(N("s.hold_dist", "hold_n_dist", 0.3, 2.0, 0.05, "m"),
                        C("s.hold_btn", "hold_btn", (("handbrake", "hold_btn_hand"), ("embrake", "hold_btn_em")))),
                tags=("wasd", "walk", "motioncab", "brake", "standing"))),
        # 0.74.26: the Sounds card (every volume + the speed chime) is Base's: the tachograph's voice uses it
        (85, Feature("voice", "cb", "sounds_card", "sounds_hint",
                fields=tuple(N("vol." + k, "vol_" + k, 0, 100, unit="%") for k in VOLUME_KEYS)
                + (B("s.speed_chime", "chime"),),
                actions=(("open_sounds", "sounds"),), apply="voice")),
    ]
    import importlib
    for name in ADDON_CARDS:
        try:
            mod = importlib.import_module("." + name, __package__)
        except ImportError:
            continue
        F += mod.cards()
    from dataclasses import replace
    out = tuple(replace(f, on_label=ON_LABEL.get(f.id, "v5_on")) if f.on else f for _o, f in sorted(F, key=lambda x: x[0]))
    return split_tests(out)


TESTS_SUFFIX = "_tests"


def is_test_action(aid: str) -> bool:
    return aid == "test" or aid.startswith("test_") or aid.endswith("_test") or "_test_" in aid


def split_tests(feats) -> tuple:
    """2026-11-05 (the maintainer: "go through every addon's menus - it must be one whole, not look made of pieces"): a card's
    test buttons ("Test: a blowout now"...) are tools for testing, not settings - they move to a twin debug card
    (<id>_tests, the same title, its own status line) that only the Dev Tools window shows."""
    from dataclasses import replace
    out = []
    for f in feats:
        tests = tuple(a for a in f.actions if is_test_action(a[0]))
        if not tests or f.debug:
            out.append(f)
            continue
        out.append(replace(f, actions=tuple(a for a in f.actions if not is_test_action(a[0]))))
        out.append(Feature(f.id + TESTS_SUFFIX, f.page, f.title, actions=tests, status=True, debug=True,
                           tags=("test",) + tuple(f.tags)))
    return tuple(out)


# 0.74.26: the modules that hold addon cards (a missing one = that addon is not in this build)
ADDON_CARDS = ('profile_ui', 'sky_ui', 'daylight_ui', 'season_ui', 'addons_ui', 'physics_ui', 'game_settings', 'open_world', 'qol_ui', 'visuals_ui', 'actions_mods', 'actions_profile', 'actions_phone', 'actions_debug', 'actions_needs', 'actions_sleep', 'actions_economy', 'actions_fleet', 'actions_hours', 'actions_gamemods', 'actions_mechanical', 'actions_law', 'actions_visuals', 'actions_cb')


# the text next to each feature's switch (the old v5 checkbox texts)
ON_LABEL = {"needs": "needs_on", "sleep": "duty_c_sleep_enabled", "supplies": "supplies_on", "condition": "cond_on",
            "parking": "park_on", "park_mod": "park_mod_on", "duty": "duty_c_enabled", "pretrip": "duty_c_pretrip_enabled",
            "maint": "maint_c_enabled", "live_charge": "live", "economy": "economy_on", "loyalty": "loy_on",
            "overweight": "ow_on", "traffic": "traffic_on", "traffic_mod": "tmod_on", "inspections": "insp_on",
            "long_stop": "stop_on", "lights": "lights_on", "live_wx": "live_c_map_on", "game_wx": "gw_c_wx_apply",
            "storm": "gw_c_wx_storm", "daylight": "day_on", "season": "season_on", "alerts": "alert_c_alert_on",
            "cb": "cb_on", "cb_wx": "gw_c_cb_wx", "reactions": "react_on",
            "phone_notes": "hud_toasts", "market_day": "mday_on", "phone_web": "pw_on",
            "bank": "bank_trust_on", "cargo": "cargo_on"}


def by_id() -> dict:
    return {f.id: f for f in features()}


def by_id_all() -> dict:
    """0.74.26: every card, the ones a Base build hides too (never the cards of modules the build does not hold -
    callers check tiers.locked)."""
    return {f.id: f for f in all_features()}


def category(f) -> str:
    base = f.id[:-len(TESTS_SUFFIX)] if f.id.endswith(TESTS_SUFFIX) else f.id
    return CATEGORY.get(base, PAGE_CAT.get(f.page, "general"))


def cat_features(cat: str, debug: bool = False) -> list:
    """In the order CATEGORY lists them (the main one first)."""
    from .tiers import locked                    # 0.74.25.29: a Base build without the addon
    order = {fid: i for i, fid in enumerate(CATEGORY)}
    return sorted((f for f in features() if category(f) == cat and (debug or not f.debug) and not locked(f.id)),
                  key=lambda f: order.get(f.id, 999))


def all_keys() -> set:
    """Every accessor the schema covers (switches and fields)."""
    out = set()
    for f in features():
        if f.on:
            out.add(f.on)
        out.update(x.key for x in f.fields)
    return out


def search(query: str, t, debug: bool = False) -> list:
    """(feature, field or None, text) for every title / label matching all the words of query."""
    words = [w for w in query.lower().split() if w]
    if not words:
        return []
    from .tiers import locked
    hits = []
    for f in features():
        if (f.debug and not debug) or locked(f.id):
            continue
        title = t(f.title)
        base = " ".join([title, t(f.hint) if f.hint else "", " ".join(f.tags), f.page]).lower()
        if all(w in base for w in words):
            hits.append((f, None, title))
        for x in f.fields:
            text = x.label[1:] if x.label.startswith("@") else t(x.label, lo=x.lo, hi=x.hi, n="", v="")
            if all(w in (text + " " + title).lower() for w in words):
                hits.append((f, x, text))
    return hits
