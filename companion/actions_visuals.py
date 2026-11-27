"""0.74.26 (docs/MODULAR_BASE.md): the Settings buttons of Light & visuals (the skies: sky_ui.py since 2026-11-06) - moved out of settings_store.run_action
word for word, so an app without this mixin has none of them. Each handler returns True when the button was its own."""
from __future__ import annotations

import tkinter as tk

from . import probe_dashboard
import random
import threading
import time

from . import settings_store


class VisualsActionsMixin:
    ACTION_HANDLERS = ((973, '_act_visuals_973'), (975, '_act_visuals_975'), (981, '_act_visuals_981'), (983, '_act_visuals_983'), (985, '_act_visuals_985'), (1072, '_act_visuals_1072'),)   # the skies' 1060 / 1141: sky_ui.py

    APPLY = {"climate_live": "_apply_climate_live"}   # daylight: daylight_ui.py; 0.80.0: the season: season_ui.py

    def _apply_climate_live(self, f, key, v):         # 0.74.23.13: every slider straight into the game's climate
        self._cl_apply()

    def _act_visuals_973(self, fid, action, arg):
        if not (action == "cl_reset"):
            return False
        self._cl_reset()
        return True

    def _act_visuals_975(self, fid, action, arg):
        if not (action == "cl_status"):
            return False
        self._cl_status()
        return True

    def _act_visuals_981(self, fid, action, arg):
        if not (action == "rs_install"):
            return False
        self._rs_install()
        return True

    def _act_visuals_983(self, fid, action, arg):
        if not (action == "rs_uninstall"):
            return False
        self._rs_uninstall()
        return True

    def _act_visuals_985(self, fid, action, arg):
        if not (action == "rs_status"):
            return False
        self._rs_status()
        return True

    def _act_visuals_1072(self, fid, action, arg):
        if not (action in ("light_live_on", "light_live_off", "light_live_status", "tone_live_on", "tone_live_off")):
            return False
        s = self.settings
        status = lambda text: self.feature_status(fid, text)            # noqa: E731
        from . import probe_dashboard

        def pct(key, default, lo, hi):
            try:
                return max(lo, min(hi, int(s.get(key) if s.get(key) is not None else default))) / 100
            except (TypeError, ValueError):
                return default / 100
        if action == "light_live_on":
            # 0.74.23.12 (probe 0.8.87): every dial through SPF's climate API - the game's own sun profiles, live,
            # no hooks (the maintainer: "SPF 1.2.7 has a ton of options, you'd be an idiot not to use them"). The fill dial
            # has no climate counterpart: it stays with the old hook path (TONE / LIGHT, Debug > Graphics research).
            cmds = [f"CLIMATE set exposure={pct('light_exposure', 82, 40, 150):.2f} contrast={pct('light_contrast', 105, 50, 150):.2f} "
                    f"sat={pct('light_sat', 100, 40, 150):.2f} ambient={pct('light_ambient', 135, 50, 250):.2f} "
                    f"sun={pct('light_sun', 85, 40, 150):.2f} sky={pct('light_ambient', 135, 50, 250):.2f}", "CLIMATE on"]
        elif action == "tone_live_on":                     # the exposure / contrast dials into the tonemap's constants (hooks)
            cmds = [f"TONE set exposure={pct('light_exposure', 82, 40, 150):.2f} contrast={pct('light_contrast', 105, 50, 150):.2f}",
                    "TONE on"]
        elif action == "tone_live_off":
            cmds = ["TONE off"]
        else:
            cmds = ["CLIMATE off"] if action == "light_live_off" else ["CLIMATE status", "LIGHT status", "TONE status"]
        ok = all(probe_dashboard.send_command(c) for c in cmds)
        status(self.t("light_live_sent", c=" / ".join(cmds)) if ok else self.t("sky_no_probe"))
        return True


# 0.74.26 (docs/MODULAR_BASE.md): this addon's settings stores (the sky & weather live dials, the seasons)




# 0.74.26 (docs/MODULAR_BASE.md): this addon's Settings cards (settings_schema loads them by name, in their
# old order - a build without this module has none of them)
def cards() -> list:
    from .settings_schema import B, C, Feature, N, T
    SEASONS = ("spring", "summer", "early_autumn", "late_autumn", "winter")
    return [
        (76, # 0.74.23.13 (probe 0.8.88, SPF 1.2.7 climate API; the maintainer: "SPF has a ton of options, you'd be an idiot not to
        # use them"): the rest of the sun profile - fog, sun shafts, the sun, bloom, rain / snow, cloud shadows - live
        Feature("climate_live", "weather", "cl_card", "cl_hint", on="cl.on", on_label="cl_switch",
                fields=(N("cl.fog_density", "cl_fog_density", 0, 400, 5, "%"), N("cl.fog_color", "cl_fog_color", 20, 250, 5, "%"),
                        N("cl.sunshaft_size", "cl_sunshaft_size", 0, 400, 5, "%"),
                        N("cl.sunshaft_color", "cl_sunshaft_color", 0, 300, 5, "%"),
                        N("cl.sun_opacity", "cl_sun_opacity", 0, 200, 5, "%"), N("cl.sun_shadow", "cl_sun_shadow", 0, 200, 5, "%"),
                        N("cl.sun_color", "cl_sun_color", 20, 250, 5, "%"), N("cl.sun_halo", "cl_sun_halo", 0, 300, 5, "%"),
                        N("cl.bloom_threshold", "cl_bloom_threshold", 20, 300, 5, "%"),
                        N("cl.rain", "cl_rain", 0, 300, 5, "%"), N("cl.snow", "cl_snow", 0, 300, 5, "%"),
                        N("cl.cloud_shadow", "cl_cloud_shadow", 0, 300, 5, "%"), N("cl.sky_bottom", "cl_sky_bottom", 20, 250, 5, "%"),
                        N("cl.color_balance", "cl_color_balance", 20, 250, 5, "%")),
                actions=(("cl_reset", "cl_reset"), ("cl_status", "cl_status")), apply="climate_live", status=True,
                tags=("fog", "sun", "shafts", "bloom", "rain", "snow", "cloud", "shadow", "halo", "live", "climate", "spf"))),
        (77, # 0.74.23 (the maintainer: "the light - contrast, saturation, ambient light - very real-life-like"): the climate dials
        Feature("light_mod", "weather", "light_title", "light_hint",
                fields=(C("s.light_preset", "light_preset", ("subtle", "real", "heavy", "custom"), "light_p_"),
                        N("s.light_exposure", "light_exposure", 40, 150, 1, "%"), N("s.light_sat", "light_sat", 50, 150, 1, "%"),
                        N("s.light_contrast", "light_contrast", 50, 150, 1, "%"), N("s.light_ambient", "light_ambient", 50, 250, 5, "%"),
                        N("s.light_sun", "light_sun", 40, 150, 5, "%"),
                        # 0.74.23.6 / probe 0.8.83: the LIVE light (F4) - the same ambient / sun dials swapped into the
                        # game's sun pass at every frame, no files; plus a top fill light the engine keeps a slot for
                        N("s.light_fill", "light_fill", 0, 100, 5, "%")),
                actions=(("light_apply", "light_apply"), ("light_remove", "light_remove"),
                         ("light_live_on", "light_live_on"), ("light_live_off", "light_live_off"),
                         # 0.74.23.7 / probe 0.8.84: exposure / contrast into the game's tonemap constants, live
                         ("tone_live_on", "tone_live_on"), ("tone_live_off", "tone_live_off"),
                         ("light_live_status", "light_live_status")), mod=True, status=True,
                tags=("tonemap", "exposure", "saturation", "contrast", "ambient", "snowymoon", "photographic", "live"))),
        # (78) daylight: daylight_ui.py (Live weather & map, 2026-11-05)
        # (79) the season: season_ui.py (the Weather addon, 0.80.0)
        (100, # 0.74.23.38: ReShade - a tired driver sees a greyer, softer road (reshade_link.py, tools/reshade-addon)
        Feature("reshade", "mods", "rs_card", "rs_hint", on="s.reshade_on", on_label="rs_switch",
                fields=(N("s.reshade_strength", "rs_strength", 0, 100, 5, "%"), N("s.reshade_from", "rs_from", 30, 95, 5, "%"),
                        # 0.74.25.33: the live light through ReShade (TL_LiveLight.fx)
                        B("s.reshade_light", "rs_light"), N("s.reshade_light_strength", "rs_light_strength", 0, 100, 5, "%")),
                actions=(("rs_install", "rs_install_btn"), ("rs_uninstall", "rs_uninstall_btn"), ("rs_status", "rs_refresh")),
                status=True, tags=("reshade", "shader", "fatigue", "tired", "blur", "grey", "addon", "effect"))),
    ]
