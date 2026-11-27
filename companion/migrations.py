"""2026-11-10 (refactor, out of host.py's __init__): the one-time settings migrations run at every start (each guarded
by its own *_v1 flag, so it runs once per PC). Returns True when the 16K skies must be rebuilt (host's
_sky_16k_rebuild)."""
from __future__ import annotations


def startup_migrations(settings) -> bool:
    rebuild = False
    if not settings.get("wx_live_on_v1"):
        # 0.79.2 (the maintainer 2026-11-06: "default ON"): the live weather reaches the game, turned on once for everybody
        # (it was log-only: "no rain under a huge radar cloud"); Settings > Weather in game can turn it off again
        settings.set("wx_apply_live", True)
        settings.set("wx_live_on_v1", True)
    if not settings.get("wx_live_default_v1"):
        # 0.63.2 (the player's call): LIVE weather is the default, so the radar map opens out of the box
        settings.set("wx_source", "live")
        settings.set("wx_live_default_v1", True)
    if not settings.get("sky_16k_v1"):
        # 0.74.25.77 (the maintainer: "I gave you 16K upscales, you said they were in"): the dev app moves an empty sky
        # folder to the 16K one (devtools/private.json); the storm skies are rebuilt with ATS closed
        from .app_settings import DEFAULTS as _D
        if _D.get("sky_tex_dir") and not (settings.get("sky_tex_dir") or "").strip():
            settings.set("sky_tex_dir", _D["sky_tex_dir"])
            settings.set("sky_tex_only", True)
            rebuild = True
        settings.set("sky_16k_v1", True)
    if not settings.get("auto_off_v1"):
        # 2026-11-08 (the maintainer: "nu e ok sa faca toate astea de unul singur. acum avem picoare si radial")
        for k in ("shop_at_parking", "shop_after_sleep", "insp_auto_start"):
            settings.set(k, False)
        settings.set("auto_off_v1", True)
    if not settings.get("walk_world_v1"):
        # 2026-11-09 (the maintainer: "o zona mai mare on foot. dublu decat e acum. daca e posibil chiar tripul" and "coliziune
        # cu restul obiectelor. trec prin masini si prin cladiri"): the walk on the game's own ground with its walls
        # (core W3, off since 0.74.24.2) turned on once - it is what lets the walk go past 25 m; switch in the walk card
        raw = dict(settings.get("duty_cfg") or {})
        raw["walk_physics"] = True
        if float(raw.get("walk_radius") or 0) < 75:
            raw["walk_radius"] = 75.0
        settings.set("duty_cfg", raw)
        settings.set("walk_world_v1", True)
    if not settings.get("cb_rage_range_v1"):
        # 2026-11-10 (the maintainer: "am fost certat chiar daca nu am gresit cu nimic"): the road-rage chance is now the top of
        # a range drawn per event (a third of it .. it); the old presets' fixed 50 / 70 / 85 % move to 15 / 30 / 45
        old = settings.get("cb_cutoff_chance")
        if old in (50, 70, 85):
            settings.set("cb_cutoff_chance", {50: 15, 70: 30, 85: 45}[old])
        settings.set("cb_rage_range_v1", True)
    if settings.get("ui_skin") == "v5":
        settings.set("ui_skin", "v6")       # 0.73.80: v5 retired - everyone moves to the v6 web skin
    return rebuild
