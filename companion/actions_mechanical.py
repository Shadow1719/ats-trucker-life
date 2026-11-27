"""0.74.26 (docs/MODULAR_BASE.md): the Settings buttons of Mechanical problems (paid addon) - moved out of settings_store.run_action
word for word, so an app without this mixin has none of them. Each handler returns True when the button was its own."""
from __future__ import annotations

from . import settings_store
from dataclasses import asdict


class MechanicalActionsMixin:
    ACTION_HANDLERS = ((918, '_act_mechanical_918'), (1132, '_act_mechanical_1132'), (1137, '_act_mechanical_1137'),)

    def _act_mechanical_918(self, fid, action, arg):
        if not (action == "maint_done" and isinstance(arg, str) and hasattr(self, "maint_service")):
            return False
        self.maint_service(arg)
        return True

    def _act_mechanical_1132(self, fid, action, arg):
        if not (action == "ptf_repair_all"):
            return False
        status = lambda text: self.feature_status(fid, text)            # noqa: E731
        done = self.ptf_repair() if hasattr(self, "ptf_repair") else []
        status(self.ptf_status() if done else self.t("ptf_none"))
        return True

    def _act_mechanical_1137(self, fid, action, arg):
        if not (action == "spare_settle"):
            return False
        status = lambda text: self.feature_status(fid, text)            # noqa: E731
        if hasattr(self, "spare_settle"):
            self.spare_settle("button")
        status(self.spare_status() if hasattr(self, "spare_status") else "")
        return True

    def _surface_tick(self, d):
        """0.46 research: log the road surface when it changes and stays for 10 s (fresh / asphalt / worn /
        concrete / patched / dirty / gravel / brick). Nothing uses it yet; the log is checked against the game."""
        from .host import game_clock  # noqa: PLC0415
        if not self.surfaces:
            return
        import time as _time
        pos = d.get("truck.world.placement") or [None, None, None]
        if abs(d.get("truck.speed") or 0) < 3:
            return
        hit = self.surfaces.at(pos[0], pos[2])
        cur = f"{hit[0]} ({hit[1]})" if hit else None
        d["road.surface"] = hit[0] if hit else None
        now = d.get("game.time")
        if cur != getattr(self, "_surf_cand", None):
            self._surf_cand, self._surf_since = cur, _time.monotonic()
            return
        if cur and cur != getattr(self, "_surf_logged", None) and _time.monotonic() - self._surf_since >= 10:
            self._surf_logged = cur
            self._log(f"Road surface: {cur} (map), game {game_clock(now, 'en') if isinstance(now, (int, float)) else '?'}")

    def _surfaces_init(self):
        """0.74.26: this addon's objects (moved from DesktopApp.__init__, called from there)."""
        from .road_surface import Surfaces                            # 0.46: the surface under the truck (map data)
        self.surfaces = Surfaces.load(self.data_dir / "road_surface.json")


# 0.74.26 (docs/MODULAR_BASE.md): this addon's settings store ("maint." wear and the workshop)
def _maint_obj(a):
    if not hasattr(a, "maint"):
        a._maint_init()
    return a.maint.config


def _maint_fresh():
    from .maintenance import MaintConfig
    return MaintConfig()


def _maint_save(a, obj):
    a.maint.config = obj.clean()
    a.settings.set("maint_cfg", asdict(a.maint.config))


settings_store.obj_store("maint", _maint_obj, _maint_fresh, _maint_save)


# 0.74.26 (docs/MODULAR_BASE.md): this addon's Settings cards (settings_schema loads them by name, in their
# old order - a build without this module has none of them)
def cards() -> list:
    from .settings_schema import B, C, Feature, K, N, T
    return [
        (45, # 0.70: what a pre-trip finds - repair (pre-trip key again) or leave it (a police stop may cite it)
        Feature("pt_findings", "hours", "ptf_title", "ptf_hint", on="s.ptf_on",
                fields=(N("s.ptf_chance", "ptf_n_chance", 0, 100, 1, "%"), N("s.ptf_second", "ptf_n_second", 0, 100, 1, "%"),
                        N("s.ptf_cite", "ptf_n_cite", 0, 100, 1, "%"), N("s.ptf_fine", "ptf_n_fine", 0, 500, 10, "%"),
                        N("s.ptf_confirm", "ptf_n_confirm", 5, 120)),
                actions=(("ptf_repair_all", "ptf_repair_all"),), status=True,
                tags=("defect", "bulb", "hose", "repair", "pre-trip"))),
        (46, # 0.73.95: a bad tire on the pre-trip -> the spare, the old one repaired at a service (spare_tire.py)
        Feature("spare_tire", "hours", "spare_title", "spare_hint", on="s.spare_on",
                fields=(N("s.spare_min", "spare_n_min", 0, 240, 5, "min"), N("s.spare_max", "spare_n_max", 0, 240, 5, "min"),
                        N("s.spare_cost_min", "spare_n_cost_min", 0, 2000, 10, "$"),
                        N("s.spare_cost_max", "spare_n_cost_max", 0, 2000, 10, "$"),
                        B("s.spare_service_only", "spare_c_service")),
                actions=(("spare_settle", "spare_settle_btn"),), status=True,
                tags=("tire", "tyre", "spare", "wheel", "flat", "service", "pre-trip"))),
        (47, # 0.74.25.22: flat tyres on the road (flat_tyre.py, flat_ui.py; the core's TYRE / SND / FX)
        Feature("flat_tyres", "roads", "flat_title", "flat_hint", on="s.flat_on",
                fields=(N("s.flat_per_1000km", "flat_n_chance", 0, 50, 0.5, ""), N("s.flat_blowout_pct", "flat_n_blowout", 0, 100, 5, "%"),
                        N("s.flat_trailer_pct", "flat_n_trailer", 0, 100, 5, "%"),
                        N("s.flat_leak_min", "flat_n_leak_min", 1, 120, 1, "min"), N("s.flat_leak_max", "flat_n_leak_max", 1, 120, 1, "min"),
                        N("s.flat_pull_pct", "flat_n_pull", 0, 300, 10, "%"),
                        N("s.flat_drag_pct", "flat_n_drag", 0, 300, 10, "%"), N("s.flat_blowout_mph", "flat_n_blow_mph", 0, 80, 5, "mph"),
                        B("s.flat_sound", "flat_c_sound"),
                        B("s.flat_impact_on", "flat_c_impact"), N("s.flat_impact_pct", "flat_n_impact", 0, 100, 5, "%"),
                        N("s.flat_impact_blow_pct", "flat_n_impact_blow", 0, 100, 5, "%"),
                        B("s.tyre_sync", "flat_c_tyre_sync")),             # 2026-11-07 LAB (tyre_sync.py)
                actions=(("flat_test_blow", "flat_test_blow"), ("flat_test_leak", "flat_test_leak"), ("flat_test_end", "flat_test_end")),
                status=True, tags=("tyre", "tire", "flat", "puncture", "blowout", "spare", "wheel"))),
        (48, # 0.74.0: grip on cold days and the crosswind (road_grip.py, grip_ui.py, the probe's FX steer)
        Feature("grip", "roads", "grip_title", "grip_hint", on="s.grip_on",
                fields=(B("s.grip_warn", "grip_c_warn"), B("s.grip_voice", "grip_c_voice"), B("s.grip_fx", "grip_c_fx"),
                        N("s.grip_strength", "grip_n_strength", 0, 200, 10, "%"), B("s.grip_wind", "grip_c_wind"),
                        N("s.grip_wind_min", "grip_n_wind_min", 10, 120, 5, "km/h"), B("s.grip_invert", "grip_c_invert"),
                        B("s.grip_lean", "grip_c_lean"), N("s.grip_lean_max", "grip_n_lean_max", 1, 15, 1, "%"),
                        B("s.grip_wear", "grip_c_wear")),                   # 2026-11-07 LAB (road_grip WEAR_SLIDE)
                tags=("ice", "black ice", "frost", "snow", "slippery", "wind", "crosswind", "gust", "grip", "traction"))),
        (53, Feature("pretrip", "hours", "pretrip_title", on="duty.pretrip_enabled",
                fields=(B("duty.pretrip_stretch", "duty_c_pretrip_stretch"),
                        B("duty.pretrip_risk", "duty_c_pretrip_risk"), N("duty.pretrip_risk_pct", "duty_n_pretrip_risk_pct", 0, 100),
                        N("duty.pretrip_min", "duty_n_pretrip_min", 5, 60), N("duty.pretrip_max", "duty_n_pretrip_max", 5, 60),
                        K("duty.pretrip_key", "duty_n_pretrip_key"),
                        # 2026-11-07: the quick walk-through and its settings (window, steps, seconds, mode) are gone
                        B("s.pt_voice", "pt_voice_c"),   # 0.73.97: the driver talks on the walk
                        B("duty.walk_enter", "walk_c_enter"),
                        # 0.73.68: the inspection on foot (zones at the wheels / lights, a list, what it finds)
                        B("s.pretrip_warn", "pt_c_engine_warn"),
                        N("s.insp_secs", "insp_n_secs", 0.5, 10, 0.5, "s"), N("s.insp_radius", "insp_n_radius", 0.8, 4, 0.1, "m"),
                        N("s.insp_ttl_tires", "insp_n_ttl_tires", 1, 72, 1, "h"), N("s.insp_ttl_lights", "insp_n_ttl_lights", 1, 72, 1, "h"),
                        N("s.insp_ttl_engine", "insp_n_ttl_engine", 1, 72, 1, "h"), N("s.insp_ttl_coupling", "insp_n_ttl_coupling", 1, 72, 1, "h"),
                        N("s.insp_ttl_trailer", "insp_n_ttl_trailer", 1, 72, 1, "h"),
                        # 0.74.23.14 (the maintainer: "the check must be an ACTION in the zone, not automatic; keep the walk-past
                        # as an easy pre-check - quicker, but you may miss something"): real / easy, the action key, the
                        # miss chance, the start without the pre-trip key
                        T("s.insp_key", "insp_key"), N("s.insp_easy_miss", "insp_n_easy_miss", 0, 90, 5, "%"),
                        B("s.insp_auto_start", "insp_c_auto_start")),
                tags=("inspection", "walk-around", "on foot"))),
        (54, Feature("maint", "hours", "maint_card", "maint_hint", on="maint.enabled",
                fields=(B("maint.costs", "maint_c_costs"), B("maint.remind", "maint_c_remind"), N("maint.scale", "maint_scale", 50, 200, unit="%")),
                panel="maint", tags=("service", "oil"))),
    ]
