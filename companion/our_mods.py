"""0.73.61 (the maintainer: "a Settings category for our mods - tick what the .scs should hold, then Generate; now they are
scattered"): the parts of zz_trucker_life.scs (+ the storm skies, their own file) in one list. A tick per part; one
Generate builds the ticked parts and takes the unticked ones out of the mod. Each part's own values stay on its
card (the label says where). Parts that already had an on / off switch use that same switch, so there is one truth.

PARTS: (id, part file (None = not in the bundle), tick setting, settings card id)."""
from __future__ import annotations

PARTS = (
    ("economy", "zz_trucker_life_economy.scs", "mod_economy", "econ_mod"),
    ("traffic", "zz_trucker_life_traffic.scs", "traffic_mod", "traffic_mod"),
    ("parking", "zz_trucker_life_parking.scs", "park_mod", "park_mod"),
    ("lights", "zz_trucker_life_lights.scs", "lights_mod", "lights"),
    ("rstop", "zz_trucker_life_stop.scs", "mod_rstop", "rstop"),
    ("seat", "zz_trucker_life_seat.scs", "mod_seat", "seat"),
    ("physics", "zz_trucker_life_physics.scs", "mod_physics", "physics"),
    ("daylight", "zz_trucker_life_daylight.scs", "daylight_mod", "daylight"),
    ("rain", "zz_trucker_life_weather.scs", "mod_rain", "rain_mod"),
    ("used_fleet", "zz_trucker_life_used_fleet.scs", "mod_used_fleet", "used_fleet"),
    ("cargo", "zz_trucker_life_cargo.scs", "cargo_mod", "cargo"),
    ("light", "zz_trucker_life_light.scs", "mod_light", "light_mod"),      # 0.74.23: the light (light_mod.py)
    ("smoke", "zz_trucker_life_smoke.scs", "mod_smoke", "engine_smoke"),   # 0.74.23.9: the engine smoke (smoke_mod.py)
    ("skies", None, "sky_on", "skies"),
)
NEW_TICKS = ("mod_economy", "mod_rstop", "mod_seat", "mod_physics", "mod_rain", "mod_used_fleet")


def progress_bar(done: int, total: int, width: int = 12) -> str:
    """0.74.23.10: a text bar for the Generate's status line (both UIs show plain text): ▓▓▓▓░░░░░░░░."""
    total = max(int(total), 1)
    n = min(max(int(done), 0), total)
    filled = round(width * n / total)
    return "▓" * filled + "░" * (width - filled)


def built(parts_present: set, part_file: str | None) -> bool:
    return part_file is not None and part_file in parts_present


def first_ticks(settings_get, parts_present: set) -> dict:
    """The new ticks, once: what the old Build-all did - a part already in the mod stays; stop signs / seat also when
    their preset is not the game's; the economy was always built."""
    out = {"mod_economy": True}
    for pid, f, key, _card in PARTS:
        if key in NEW_TICKS and key != "mod_economy":
            on = built(parts_present, f)
            if pid == "rstop":
                on = on or (settings_get("rstop_preset") or "game") != "game"
            if pid == "seat":
                on = on or (settings_get("seat_preset") or "game") != "game"
            out[key] = bool(on)
    return out
