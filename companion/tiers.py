"""0.74.25.29: which Settings card belongs to the free Base app and which to a paid addon (docs/BASE_FEATURES.md,
the maintainer's decisions 2026-10-31). A dev build has everything; in a Base build a card of an addon nobody owns is hidden
and its switch is held off.

Addons: "cab_life" (life in the cab), "road" (Road & Mechanics), "career". "none" = nowhere for now (the storm skies).
Owning an addon (a per-PC licence) is not built yet: owned is empty.
"""
from __future__ import annotations

from pathlib import Path

ADDONS = ("cab_life", "road", "career")

TIER = {
    # Cab Life - the body in the cab, the 3D phone, the scenes at the window, the pump terminal, ReShade, the CB cast
    "hold": "cab_life", "window_block": "cab_life", "seat": "cab_life",
    "phone_cab": "cab_life", "phone_web": "cab_life", "knock": "cab_life", "scenes": "cab_life", "pump": "cab_life",
    "reshade": "cab_life", "cb_rage": "cab_life",
    # Road & Mechanics - flats and every mechanical problem, the wind / ice / puddles, the CB weather calls
    "flat_tyres": "road", "pt_findings": "road", "spare_tire": "road", "maint": "road", "grip": "road", "cb_wx": "road",
    # Career - bank, cargo and market, weights and docks, insurance, loyalty, the fleet
    "bank": "career", "cargo": "career", "market_day": "career", "market": "career", "overweight": "career",
    "waits": "career", "ins_premium": "career", "loyalty": "career", "fleet": "career",
    # nowhere for now (the maintainer: "the skies go nowhere for now")
    "skies": "none", "storm": "none",
}

# switches inside a Base card that belong to an addon (the cab kitchen is Cab Life)
LOCKED_KEYS = {"s.kitchen_on": "cab_life"}

# 0.74.26 (the maintainer 2026-11-02, docs/MODULAR_BASE.md): a Base build holds ONLY the Base modules (modules.py). Until the
# pruned Base build exists, these switches outside any Base card are held off too, so nothing else starts: the cab's
# points beyond the door / seat, the shop, the climb-in, the inventory and the needs ring, the
# pump terminal, our skies, the ledger, the charges, the driver's thoughts.
BASE_OFF = ("s.kitchen_on", "s.cab_points_on", "s.bunk_point_on", "s.shop_doors_on", "s.shop_menu_on", "s.cab_anim_on",
            "s.inv_on", "s.radial_on", "s.mods_menu_on", "s.fleet_overlay", "s.pump_on", "s.sky_on",
            "s.daylight_mod", "s.phone_web", "s.ledger_on", "s.live_charging", "s.driver_think",
            "s.phone_screen_mirror", "s.reshade_on", "s.reshade_light")


#  S09: the BASE_OFF keys an addon owns - free while that addon is in the app (they were forced off at
# every start even with the needs addon bought; Daylight's switch even after it moved to Live weather)
# 2026-11-05 (the maintainer on .94: "the cab camera's rotation is limited again - the same bug as last time"): the cab's
# kitchen, points, bunk point and get-up animation move the head and its look limits - in Base they stay held off as
# before .94 (the cab door / MotionCab's seat are cab_door.py's); only what does not touch the camera is freed.
BASE_OFF_OWNER = {"s.shop_doors_on": "needs", "s.shop_menu_on": "needs", "s.inv_on": "needs",
                  "s.radial_on": "needs", "s.driver_think": "needs", "s.daylight_mod": "weather",
                  # 0.80.0 (the maintainer: no cab prompts, no police lights ...): these had no owner, so a Base build held
                  # them off for good, their addon installed or not
                  "s.kitchen_on": "needs", "s.cab_points_on": "needs", "s.bunk_point_on": "needs",
                  "s.cab_anim_on": "needs", "s.pump_on": "economy", "s.ledger_on": "economy",
                  "s.live_charging": "economy", "s.sky_on": "skies", "s.phone_web": "needs"}
# retired / dropped: held off whatever is installed, never put back on (the old ReShade, the mods menu, the Fleet
# overlay, the vent phone's screen)
RETIRED_OFF = ("s.mods_menu_on", "s.fleet_overlay", "s.reshade_on", "s.reshade_light", "s.phone_screen_mirror")


def _owner_here(key: str) -> bool:
    from . import modules
    owner = BASE_OFF_OWNER.get(key)
    return owner is not None and modules.ACTIVE is not None and owner in modules.ACTIVE


def tier(fid: str) -> str:
    return TIER.get(fid, "base")


def owned() -> set:
    """The addons this PC holds a licence for (not built yet)."""
    return set()


def locked(fid: str, edition: str | None = None) -> bool:
    """True when this card is not part of this build: in a Base build, every card outside the Base modules
    (modules.py - 0.74.26: the maintainer's first release list; an addon's cards come back once it is owned)."""
    if edition is None:
        from .edition import edition as ed
        edition = ed()
    if edition != "base":
        return False
    from .modules import features_of, removable_features
    if fid in features_of("base") or fid in removable_features():
        return False                     # 0.74.26: a free addon switched off keeps its switches as they were
    t = tier(fid)
    return t == "base" or t not in owned()


def key_locked(key: str, edition: str | None = None) -> bool:
    if key not in LOCKED_KEYS and key not in BASE_OFF:
        return False
    if edition is None:
        from .edition import edition as ed
        edition = ed()
    if edition != "base":
        return False
    if key in BASE_OFF and _owner_here(key):
        return False
    return key in BASE_OFF or LOCKED_KEYS[key] not in owned()


# -- trying the Base build next to the dev one (Dev Tools > Debug) -----------------------------------------------------
# what is NOT copied into the Base test's data folder: the big media / caches / logs (the Base test does without them)
BASE_TRY_SKIP = {"driver_voices", "cb_library", "knock_audio", "sky_hd", "backups", "logs", "phone-map", "portraits",
                 "webui", "sessions", "smoke", "TruckerLifeBase"}


def base_try_prepare(nas: Path, data_dir: Path, dst: Path) -> tuple[str, Path, Path]:
    """The latest Base build from <nas>/base unpacked into <dst>/app_<version>, and a COPY of the data folder in
    <dst>/data (the real settings are never touched: a Base build holds the addons' switches off). Returns
    (version, app folder, data copy)."""
    import json
    import shutil
    import zipfile
    # OSS-09: no built-in LAN folder any more - the dev build's test folder comes from Settings > Updates or
    # devtools/private.json (updater.DEFAULT_NAS); none set = nothing to try
    if not str(nas).strip() or Path(nas) == Path("."):
        raise RuntimeError("No test folder is set (Settings > Updates > test folder).")
    nas = Path(nas)
    info = json.loads((nas / "base" / "latest.json").read_text(encoding="utf-8"))
    version = str(info["version"])
    app = dst / f"app_{version}"
    if not (app / "app" / "companion" / "ade.py").is_file():
        with zipfile.ZipFile(nas / "base" / version / "app.zip") as z:
            z.extractall(app)
    data = dst / "data"
    if data.exists():
        shutil.rmtree(data, ignore_errors=True)
    data.mkdir(parents=True, exist_ok=True)
    for p in data_dir.iterdir():
        if p.name in BASE_TRY_SKIP:
            continue
        if p.is_file():
            shutil.copy2(p, data / p.name)
        elif p.is_dir():
            shutil.copytree(p, data / p.name, dirs_exist_ok=True)
    st = data / "settings.json"                      # the copy never updates itself to a dev build
    if st.is_file():
        s = json.loads(st.read_text(encoding="utf-8"))
        s.update(update_channel="stable", update_check=False, update_auto=False)
        st.write_text(json.dumps(s, indent=1), encoding="utf-8")
    return version, app / "app", data


# 0.74.26: what a Base build turns on at its first start (its features are the point of it; changed later = kept)
BASE_FIRST_ON = ("radio_on", "wx_apply", "wx_apply_live", "map_on", "alert_on", "wx_fog", "door_exit_on", "hold_on", "radial_x_on",
                 "cam_motioncab", "cab_walk_motioncab")


def base_first_run(settings, edition: str | None = None) -> list[str]:
    """Once, in a Base build: its own features on. Returns the keys turned on."""
    if edition is None:
        from .edition import edition as ed
        edition = ed()
    if edition != "base" or settings.get("base_first_v1"):
        return []
    on = [k for k in BASE_FIRST_ON if settings.get(k) is not True]
    for k in on:
        settings.set(k, True)
    settings.set("base_first_v1", True)
    return on


def _held_keys(features, edition: str) -> list[str]:
    keys = [f.on for f in features if f.on and not f.on.startswith("sys.") and locked(f.id, edition)]
    keys += [k for k, t in LOCKED_KEYS.items() if t not in owned() and not _owner_here(k)]
    keys += [k for k in BASE_OFF if k not in keys and not _owner_here(k)]
    return keys


def restore_held_once(store, features, edition: str | None = None) -> list[str]:
    """0.80.0, in a Base build: an addon's switch held off by mistake (before 0.78.2 saved off whenever its addon was
    not loaded yet; the cab prompts / pump / ledger / skies always) goes back on - once per key (s.held_restored), the
    first start its addon is here, on by default, not retired. A switch the player turns off afterwards stays off.
    Returns the keys turned on."""
    if edition is None:
        from .edition import edition as ed
        edition = ed()
    if edition != "base":
        return []
    try:
        done = list(store.get("s.held_restored") or [])
    except Exception:  # noqa: BLE001
        return []
    from . import modules
    from .app_settings import DEFAULTS
    addon_features = {f for m in modules.MODULES if m.removable or m.tier == "paid" for f in m.features}
    cand = {f.on for f in features if f.on and f.on.startswith("s.") and f.id in addon_features}
    cand |= set(BASE_OFF) | set(LOCKED_KEYS)
    held = set(_held_keys(features, edition))
    on = []
    for k in sorted(cand - held - set(RETIRED_OFF) - set(done)):
        if DEFAULTS.get(k[2:]) is not True:
            continue
        try:
            if store.get(k) is False:
                store.set(k, True)
                on.append(k)
            done.append(k)                                # its addon is here: looked at once, never again
        except Exception:  # noqa: BLE001 - a key this build does not store
            continue
    try:
        store.set("s.held_restored", sorted(set(done)))
    except Exception:  # noqa: BLE001
        pass
    return on


def enforce(store, features, edition: str | None = None) -> list[str]:
    """At start, in a Base build: every locked card's switch (and locked key) held off. Returns the keys turned off."""
    if edition is None:
        from .edition import edition as ed
        edition = ed()
    if edition != "base":
        return []
    keys = _held_keys(features, edition)
    # 0.78.2 (the maintainer: "the app's settings are not kept at an update"): a switch held off is remembered and put back as
    # it was once its addon is here again (the paid packages come a moment after the start - before, they were
    # switched off for good)
    try:
        saved = dict(store.get("s.tier_saved") or {})
    except Exception:  # noqa: BLE001
        saved = {}
    off = []
    for k in keys:
        try:
            v = store.get(k)
            if v:
                saved.setdefault(k, v)
                store.set(k, False)
                off.append(k)
        except Exception:  # noqa: BLE001 - a key this build does not store
            continue
    for k in [k for k in saved if k not in keys]:
        try:
            store.set(k, saved.pop(k))
        except Exception:  # noqa: BLE001
            saved.pop(k, None)
    try:
        store.set("s.tier_saved", saved)
    except Exception:  # noqa: BLE001
        pass
    return off
