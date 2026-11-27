"""0.74.23.29: the app's keys are only these (the maintainer 2026-10-29: "we use ONLY: F interaction, [ / ] radio prev / next,
- / = volume, I inventory - and that's about it"; "the rest are or will be in the rings" - Z and X, maybe one on C
later). Every other key of ours is taken away once: our own settings (the
phone, the rings, fleet, the Mods menu, the radio on / off), our probe's SPF keys (shop, CB reports, phone, scale) and
the keys of MotionCab, which we install (its stand / sit held PageUp - the game's window key - "consume always").
The SPF files only with the game closed (SPF writes them at exit); retried until then."""
from __future__ import annotations

import json
from pathlib import Path

KEEP = {"kitchen_key": "f", "insp_key": "f", "radio_seek_down_key": "[", "radio_seek_up_key": "]",
        "radio_vol_down_key": "-", "radio_vol_up_key": "=", "inv_key": "i", "radial_key": "z", "radial_x_key": "x",
        "phone_key_toggle": "tab"}   # 0.74.23.30: the maintainer "the phone no longer closes with Tab"
CLEAR = ("phone_key_next", "phone_key_prev", "fleet_key", "mods_menu_key")   # 0.74.23.36: R stays (the radio)


def apply_settings(settings) -> list:
    changed = []
    for k, v in KEEP.items():
        if settings.get(k) != v:
            settings.set(k, v)
            changed.append(k)
    for k in CLEAR:
        if settings.get(k) != "":
            settings.set(k, "")
            changed.append(k)
    if settings.get("shop_key") is not False:
        settings.set("shop_key", False)
        changed.append("shop_key")
    return changed


def clear_spf(path: Path) -> int:
    """Every binding in one SPF plugin's settings.json -> no key. Returns how many were taken away."""
    p = Path(path)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    n = 0
    for _group, acts in (data.get("keybinds") or {}).items():
        for _a, act in (acts or {}).items():
            for b in act.get("bindings") or []:
                if b.get("type", "keyboard") == "keyboard" and b.get("key"):
                    b["key"] = ""
                    n += 1
    if n:
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=4), encoding="utf-8")
        tmp.replace(p)
    return n


def apply_spf(probe_dir) -> dict:
    """Our core's SPF keys -> none. probe_dir = spfPlugins/TruckerLifeCore (Trucker Life Core before 0.74.24)."""
    out = {}
    if not probe_dir:
        return out
    plugins = Path(probe_dir).parent
    for name in (Path(probe_dir).name,):   # 0.74.23.36: MotionCab's keys only in SPF's own menu (it puts ours back)
        f = plugins / name / "config" / "settings.json"
        if f.is_file():
            out[name] = clear_spf(f)
    return out
