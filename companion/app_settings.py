"""Small persistent UI settings (units, live charging, autostart, feature switches)."""
from __future__ import annotations

import json
from pathlib import Path

from .ui_util import atomic_write_json

PRIVATE = "private.json"            # in devtools/ (dev builds only, never in Base or the public tree)


def dev_private(key: str) -> str:
    """OSS-09: the author's own test channels (LAN folders, the private source repo) are not in the public code. A
    dev build reads them from devtools/private.json ({"update_repo", "update_nas", "scenes_audio_src"}); every other
    build gets "" (no LAN path is ever contacted by default)."""
    from .edition import DEVTOOLS, dev
    if not dev():
        return ""
    try:
        v = json.loads((DEVTOOLS / PRIVATE).read_text(encoding="utf-8")).get(key)
    except (OSError, ValueError, AttributeError):
        return ""
    return v if isinstance(v, str) else ""

DEFAULTS = {"market_cfg": None, "phone_web_actions": True, "phone_web": False, "phone_web_token": "", "debug_menu": False, "ledger_on": True, "market_day": True, "market_day_now": "", "last_game_time": None, "econ_unlock_added": False, "econ_weigh_added": False, "econ_weigh_v2": False, "econ_wear_added": False, "maint_cfg": None, "bank_cfg": None, "bank_trust": True, "cargo_mod": False, "sky_test_n": 0, "cargo_share": 30, "cargo_families": [], "bank_trust_built": None, "credit_cfg": None, "seat_preset": "game", "seat_custom": None, "daylight_mod": False, "daylight_last": None, "season_hint": True, "season_cfg": None, "season_last": None, "storm_mode": "real", "storm_custom": 0.37, "last_place": None, "rstop_preset": "game", "rstop_custom": None, "lights_mod": False, "lights_factor": 1.3, "ui_skin": "v6", "unlock_cities": False, "unlock_dealers": False, "unlock_skills": False, "map_on": True, "map_calib": True, "map_trail": True, "map_trail_km": 500, "map_view": None, "map_window": None, "map_base": "dark", "map_radar": "rainviewer", "map_radar_style": "blue", "map_precip": True, "map_clouds": True, "map_anim": False, "map_route": True, "map_alerts": True, "map_opacity": 0.7, "wx_source": "live", "wx_live_default_v1": False, "old_act_sounds_v1": False, "cb_regional": True, "live_interval_min": 15, "live_min_rain_mm": 0.0, "live_confirm": 2, "live_radar": True, "live_clouds": True, "map_night_auto": True, "wx_apply": False, "wx_apply_live": True, "wx_live_on_v1": False, "wx_rain": True, "wx_thunder": True, "wx_instant": False, "wx_transition_min": 45, "wx_lease_s": 120, "wx_min_interval_s": 20, "wx_rain_step": 0.1, "wx_ramp": 0.05, "rain_glass": 300, "rain_spray": True, "rain_spray_pct": 250, "wx_storm": True, "wx_storm_pct": 150, "cb_wx": True, "cb_wx_make": True, "cb_wx_every_min": 10, "cb_wx_chance": 35, "alert_on": True, "alert_min_severity": "Severe", "alert_warnings_only": True, "alert_kinds": ["thunderstorm", "tornado", "winter", "flood", "wind", "other"], "alert_sound": True, "alert_volume": 70, "alert_tone_s": 4, "alert_banner": True, "alert_ingame": True, "alert_ingame_s": 3, "alert_banner_s": 20, "alert_ahead_h": 3, "alert_poll_min": 5, "quiet_game": {}, "quiet_orig": {}, "cam_window_block": True, "overweight_cfg": None, "loyalty_cfg": None, "parking_cfg": None, "parking_paused_v1": False, "park_mod": False, "traffic_mod": False, "traffic_max": 250, "traffic_reckless": 50, "traffic_spread": 50, "traffic_shape": True, "traffic_reach": 130, "update_channel": "stable", "update_nas_path": "", "phys_preset": "real", "phys_base_sig": None, "phys_want": None, "prompt_style": "3", "tier_saved": {}, "cab_light_auto": True, "glare_on": True, "glare_auto_shade": False, "fa_tire_wear": False, "fa_truck_dirt": False, "gs_auto": True, "gs_done": {}, "vis_on": False, "vis_level": "medium", "cond_voice": True, "condition_cfg": None, "cb_nas_sync": True, "cb_nas_path": "", 
            "needs_lines_v2": False, "old_voices_out_v1": False, "driver_think": True, "driver_react_brake": True, "driver_react_sunset": True, "driver_react_bumps": True, "driver_think_minutes": 25, "econ_auto_rebuild": True,"update_check": True, "update_auto": False, "update_repo": "","fuel_unit": "l", "live_charging": False, "language": "en", "start_with_ats": False,
            "probe_dir": "", "show_trailer_damage": True, "speed_chime": True, "supplies": True,
            "fleet_tab": True, "economy_on": True, "economy_mode": "auto",
            "economy_percent": {"vanilla": 100, "gdc": 100, "custom": 100},
            "window": {}, "volumes": {}, "cb_enabled": True, "cb_density": "normal", "cb_transcript": True, "cb_needs_item": False, "traffic_enabled": False, "traffic_strength": "normal", "inspections": True, "insp_roadside_per_hour": 0, "insp_police_check": 70, "driver_reactions": True, "long_stop": False, "long_stop_chance": 15, "cb_remark_chance": 30, "cb_nsfw": False, "cam_motioncab": True, "cb_report_fixed": False, "look_defrost": False, "cb_cutoff": True, "cb_highbeam": True, "cb_cutoff_chance": 30, "cb_rage_range_v1": False,"on_top": False, "hud_enabled": True, "hud_phone_corner": 3, "hud_toast_corner": 1, "hud_scale": 100, "hud_toasts": True, "hud_n_cb": True, "hud_n_needs": True, "hud_n_money": True, "hud_n_hos": True, "hud_n_job": True, "hud_n_region": True, "hud_n_weather": True, "hud_n_road": True, "hud_n_sms": True, "hud_sms_minutes": 25, "hud_sound": True, "hud_phone_mode": "screen", "hud_cab_places": {}, "hud_cab_flip": True, "cab_flip_v1": False, "hud_cab_head": True, "hud_cab_sway": 100, "hud_phone_bright": 65, "phone_keys_v1": False, "cb_driver_name": "", "shop_at_parking": False, "shop_after_sleep": False, "shop_key": True, "shop_cooldown_min": 120, "econ_preset": "real", "econ_modules": []}


DEFAULTS["used_fleet_cfg"] = None
DEFAULTS["map_wind"] = True                 # 0.74.26: the map's wind particles (wind_grid.py)
DEFAULTS["map_temp"] = False                # 0.74.26: the map's temperature colours
DEFAULTS["base_first_v1"] = False           # 0.74.26: tiers.base_first_run
DEFAULTS["promo_state"] = None             # 0.74.26: the promo pop-ups' clock (promo.py)
DEFAULTS["engine_smoke_cfg"] = None          # 0.74.23.9: the engine smoke's dials (the "smoke." store)
DEFAULTS["engine_smoke_state"] = None        # 0.74.23.9: the latched fault and since when
# 0.74.23.38: ReShade - our fatigue look (reshade_link.py; lab): off, the intensity, the "sleepy" % where it begins
DEFAULTS["reshade_on"] = True       # 0.74.25.45: on, as the live light (the maintainer: "tiredness does nothing" - it was off)
DEFAULTS["reshade_strength"] = 70
DEFAULTS["reshade_from"] = 60
DEFAULTS["reshade_light"] = True                  # 0.74.25.33: TL_LiveLight.fx - the light follows the weather and the sun
# (0.74.25.34: on - the app sets ReShade up by itself; only where the ReShade card is shown)
DEFAULTS["reshade_light_strength"] = 70
DEFAULTS["climate_live_cfg"] = None          # 0.74.23.13: the sky & weather live dials (the "cl." store)
# 0.74.15: set by the code but missing here, so the load dropped them at every start (the maintainer: "Rebuild does nothing" -
# mods_game_version was lost, the old-mods banner came back and rebuilt the mods on every start). test_app_settings
# now fails when a key the code sets is not listed.
DEFAULTS.update({"mods_game_version": None, "bank_terms_v2": False, "sky_index_hd": None,
                 "profile_id": None, "set_win_geo": None})
# 0.69: these were set but never in DEFAULTS, so the load dropped them at every start: the duty settings were lost
# and the economy mod was rebuilt at every app start (generator / game signature / fuel week "changed")
DEFAULTS.update({"duty_cfg": None, "econ_generator": None, "econ_game_sig": None, "econ_fuel_week": None,
                 "set_open": []})
DEFAULTS.update({"foot_on": True, "foot_marker": False, "foot_hose": 6, "foot_rate": 8, "foot_fine": True, "foot_fine_usd": 150, "foot_fine_odds": 150,   # 2026-11-09: refuel on foot
                 "mods_menu_on": True, "mods_menu_key": "home", "sky_on": True, "sky_blend_min": 5, "insp_check": "real", "insp_key": "f", "insp_easy_miss": 35, "insp_auto_start": False, "radio_on": False, "radio_volume": 60, "radio_genres": "", "radio_am": True, "radio_key": "r", "radio_vol_down_key": "-", "radio_vol_up_key": "=", "radio_seek_up_key": "]", "radio_seek_down_key": "[", "radio_dial_ring_v1": False, "laptop_ring_v1": False, "cab_light_ring_v1": False, "defrost_ring_v1": False, "radial_pause": True, "phone_key_toggle": "tab", "inv_on": True, "interop_on": True, "pump_on": True, "pump_secs": 14, "pump_sounds": True, "pump_perks": True, "lights_auto": True, "inv_cigs": False, "kitchen_on": True, "kitchen_key": "f", "kitchen_groceries": 1, "kitchen_yaw_flip": False, "fp_levels": {}, "fp_last": {}, "fp_custom": {}, "fp_v1": False, "fp_v2": False, "scope_lab": False, "scope_v1": False, "scope_saved": {}, "scope_promoted": [], "keys_only_v1": False, "needs_choice_v1": False, "sleep_ours_v1": False, "keys_fix_v2": False, "walk_world_v1": False, "door_exit_on": True, "cab_stand_on": True, "diag_dir": "", "cab_walk_motioncab": True, "dtyre_cand": 0, "walk_steps_on": True, "cab_sounds_on": True, "dphys_cand": 0, "bunk_point_on": True, "dcab_kind": "fridge", "dtour_i": 1, "flat_on": False, "flat_per_1000km": 1.5, "flat_blowout_pct": 35, "flat_trailer_pct": 55, "flat_leak_min": 4, "flat_leak_max": 15, "flat_pull_pct": 100, "flat_sound": True, "flat_impact_on": True, "flat_impact_pct": 35, "flat_impact_blow_pct": 60, "flat_drag_pct": 100, "flat_blowout_mph": 45, "keys_only_spf_v1": False, "cab_points_on": True, "shop_doors_on": True, "shop_menu_on": True, "cab_anim_on": True, "wx_sky_min_s": 600, "wx_settle_s": 40, "pretrip_warn": True, "hold_on": True, "walk_own_keys": True, "trip_summary": True, "hold_dist": 0.55, "hold_btn": "handbrake", "insp_secs": 2.5, "insp_radius": 1.8, "insp_ttl_tires": 12, "insp_ttl_lights": 12, "insp_ttl_engine": 24, "insp_ttl_coupling": 24, "insp_ttl_trailer": 24, "lights_game_sig": None, "our_mods_v1": False, "mod_economy": None, "mod_rstop": None, "mod_seat": None, "mod_physics": None, "mod_rain": None, "mod_used_fleet": None, "mod_light": None, "mod_smoke": None, "post_lut": "", "post_lut_mix": 100, "post_mode": "grade", "post_log": "slog3", "post_ev": 0, "post_auto": True, "post_bloom": 100,"light_preset": "real", "light_exposure": 82, "light_sat": 92, "light_contrast": 105, "light_ambient": 135, "light_sun": 85, "light_fill": 0,"radial_on": True, "radial_key": "z", "radial_x_on": True, "radial_x_key": "x", "radial_items": ['water', 'soda', 'coffee', 'snacks', 'meal', 'stretch', 'inventory'], "radial_x_items": ['cb_police', 'cb_accident', 'cb_roadwork', 'cb_traffic', 'cb_debris', 'cb_weather', 'weigh', 'shop', 'sleep', 'pretrip', 'noloads', 'radio', 'radio_next', 'radio_prev', 'laptop'], "inv_key": "i", "inv_pause": True, "tacho_voice": "navigator", "tacho_week_when": "day_end", "sleep_menu": True, "ins_on": True, "ins_occ": False, "ins_value": 0, "ins_trailer_value": 0, "fleet_key": "g", "fleet_overlay": True, "fleet_pause": True, "inv_icons": "gamey", "phone_key_next": ".", "phone_key_prev": ",", "radio_vol_step": 5, "radio_hold_ms": 800, "app_keys_first": True, "radio_pause_with_game": False, "radio_in_game": True, "mod_scan_on": True, "phone_map_base": "same", "phone_same_v1": False, "phone_map_mpp": 20, "phone_real_v1": False, "phone_map_every": 3, "radio_game_gain": 100, "radio_spk_x": 0.45, "radio_spk_y": -0.30, "radio_spk_z": 0.70, "radio_block_game": True, "phone_trail": False, "phone_radio": True, "radio_scale": 5, "dbg_spawn": "vehicle traffic.f_150", "sky_index": None, "sky_sig": None, "sky_pairs": None, "sky_fade": None, "sky_gradual": True, "sky_compress": True, "sky_tex_only": False, "phone_screen_mirror": False, "wx_fog": True, "wx_fusion": True, "traffic_real": True, "waits_on": True, "scenes_on": True, "knock_on": True, "knock_road": 60, "knock_off_road": 15, "knock_company": 10, "knock_closed": 50, "knock_ticket": 60, "knock_fines": True, "knock_fine_min": 100, "knock_fine_max": 300, "knock_stand_min": 20, "knock_stand_max": 45, "scenes_voice": True, "scenes_dialog": True, "scenes_skip_button": True, "scenes_audio_src": dev_private("scenes_audio_src"), "scenes_volume": 160, "scenes_pullover": True, "scenes_pullover_s": 90, "po_lights": True, "po_lights_pct": 60, "po_lights_style": "soft", "po_lights_night": True, "po_spawn": True, "scenes_leave_s": 20, "scenes_police_pct": 75, "scenes_leave_fine": 1000, "po_lights_streaks": True, "scenes_flee_fine": 1500, "scenes_pretrip_pct": 5, "scenes_limit": True, "scenes_gap_s": 90, "scenes_place_min": 30, "scenes_max_lines": 5, "waits_pickup": True, "waits_delivery": True, "waits_preset": "real", "waits_owner": True, "waits_pay": True, "waits_rate": 0, "waits_pay_pct": 60, "waits_noload_max": 24, "traffic_weather": True, "sky_tod": True, "sky_fade_n": 9, "sky_step_s": 5, "dbg_hour": 12, "insp_v": 0, 
                 # 0.74.25.77: the dev app starts on the maintainer's 16K upscales (devtools/private.json); others: none
                 "sky_tex_dir": dev_private("sky_tex_dir")})
DEFAULTS["sky_tex_only"] = bool(DEFAULTS["sky_tex_dir"])        # with the 16K folder: only its pairs
DEFAULTS["sky_16k_v1"] = False                                     # host.py: an empty folder moved to the 16K one, once
# 2026-11-04 (addon_updates.py): each addon updated on its own; the dev app's place is the NAS test channel
# (devtools/private.json), Base has none until the launch (the maintainer: nothing public before the launch date)
DEFAULTS.update({"addon_auto_update": True, "addon_update_src": dev_private("addon_update_src"), "addon_update_at": 0})
DEFAULTS.update({"ptf_on": True, "ptf_chance": 30, "ptf_second": 20, "ptf_cite": 50, "ptf_fine": 100,   # 0.70
                 "ptf_confirm": 30})
DEFAULTS.update({"spare_on": True, "spare_min": 25, "spare_max": 50, "spare_cost_min": 0, "spare_cost_max": 0,   # 0.73.95
                 "spare_service_only": True, "pt_voice": True,
                 "scenes_glass": True,                                        # 0.74.4
                 "wx_sway": True,                                             # 0.74.25.76: the trees sway with the real wind
                 "radial_x_smart": True, "radial_usage": None,                # 0.74.8
                 "grip_on": True, "grip_warn": True, "grip_voice": True, "grip_fx": True, "grip_strength": 60,   # 0.74.0
                 "grip_wind": True, "grip_wind_min": 35, "grip_invert": False, "grip_lean": True, "grip_lean_max": 6, "grip_wear": False, "tyre_sync": False, "wash_on": False, "pw_on": True, "pw_secs": 120, "pw_floor_min": 15, "pw_floor_max": 20, "wash_truck_min": 45, "wash_truck_max": 65, "wash_rig_min": 90, "wash_rig_max": 140, "wash_truck_minutes": 20, "wash_rig_minutes": 35, "adr_course": False, "shop_at_refuel": False, "auto_off_v1": False, "shop_walk_reach": True, "adr_hint": False, "adr_fee": 350, "adr_hours": 6, "cal_forecast": True,
                 "dtruck_fuel": 8, "dtruck_damage": 60, "sleep_motel_room": True, "sleep_motel_usd": 85,   # 0.74.17
                 "knock_rest_over": 50, "parking_observed_v1": False,                      # 0.74.1: the truck debug card
                 "cal_log_on": True, **{f"cal_k_{k}": True for k in ("road", "pretrip", "job", "money", "rest", "needs",
                                                                       "weather", "cb", "game")}})   # 0.73.99     # 0.69.12: storm / tornado skies (sky_mod)   # set_open: the Settings cards shown unfolded


REV = [0]                                          # 0.74.25.35: +1 at every write (ui_state caches the page's values)


class Settings:
    def __init__(self, path: Path):
        self.path = Path(path)
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.values = {**DEFAULTS, **{k: v for k, v in data.items() if k in DEFAULTS}}
        except (OSError, ValueError):
            self.values = dict(DEFAULTS)

    def get(self, key):
        return self.values.get(key, DEFAULTS.get(key))

    def set(self, key, value):
        # 0.74.25.35: the same plain value again writes nothing (a list / dict may have been changed in place: saved)
        if (isinstance(value, (bool, int, float, str, type(None))) and key in self.values
                and type(self.values[key]) is type(value) and self.values[key] == value):
            return
        self.values[key] = value
        REV[0] += 1
        atomic_write_json(self.path, self.values)


LITERS_PER_US_GALLON = 3.785411784


def format_fuel(liters, unit: str) -> str:
    if not isinstance(liters, (int, float)):
        return "–"
    if unit == "gal":
        return f"{liters / LITERS_PER_US_GALLON:.0f} gal"
    return f"{round(liters)} l"
