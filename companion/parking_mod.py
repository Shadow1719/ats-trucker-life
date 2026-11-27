"""0.43: busy truck stops in the game itself - a small mod generated from the player's own game files.

The game fills parking places from unit/hookup/parked_vehicle.sii: every kind of place (truck only, truck with
trailer, day / night, rear aligned, ...) is a `parked_vehicle` unit, and the map decides per place which kind it
is. `probability_day` / `probability_night` say how likely a place is taken; the game rolls for every place.

This generator copies the game's own file (so every unit of 1.60 and of the player's DLCs is there - older
Workshop mods built on 1.46 miss 14 of them) and changes only the truck units:

* `*.day` units:   probability_day   = the day occupancy of the app's truck-stop curve at the slider value
* `*.night` units: probability_night = the night occupancy
* the other truck units (the "always" ones): both, and always_visible false (as Dynamic Truck Parking does),
  so they are not always taken either.

Events, dealers, company yards and the parked trucks with a driver in the cab stay as they are. The game only
knows day and night, so all truck stops are equally likely to be full at the same hour - the app uses the same
numbers, so its "lot full" message and the game agree on the odds.

Output: Documents/American Truck Simulator/mod/zz_trucker_life_parking.scs. It is generated on the player's PC from
the player's own files and never distributed.

    python -m companion.parking_mod [--busy 50] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from companion.game_files import ATS, MODS, Source  # noqa: E402
from companion.parking import curve_value  # noqa: E402

OUT_NAME = "zz_trucker_life_parking.scs"
PARKED = "unit/hookup/parked_vehicle.sii"
TRUCK_UNIT = re.compile(r"^truck(_only|_trlr|_ra)?(\.cheap)?\.")
SKIP = ("event", "a_cab", "brand", "company")
DAY_HOURS = range(9, 18)                 # what "day" means for the averages (the game's own switch is unknown)
NIGHT_HOURS = (21, 22, 23, 0, 1, 2, 3, 4, 5)


def probabilities(busy: int) -> tuple[float, float]:
    """(day, night) chance that a truck place is taken: the app's truck-stop curve (weekdays), scaled by the
    same slider as the app's own lot decision (see Parking.occupancy)."""
    scale = 0.5 + max(0, min(100, int(busy))) / 100
    day = sum(curve_value("truck_stop", h, False) for h in DAY_HOURS) / len(DAY_HOURS)
    night = sum(curve_value("truck_stop", h, False) for h in NIGHT_HOURS) / len(NIGHT_HOURS)
    clamp = lambda v: round(max(0.0, min(1.0, v * scale / 100)), 2)  # noqa: E731
    return clamp(day), clamp(night)


from companion.game_files import game_archives  # noqa: E402,F401 - 0.74.26: moved to game_files, still importable here


def base_text(ats: Path = ATS) -> tuple[str, str]:
    """0.46.1: the file as the game sees it WITH the active mods (every unit any of them defines), not the game's
    own copy - a map mod's parked-vehicle kinds must survive our override (crash on quick job, 2026-10-11)."""
    from companion.mod_sources import effective
    name, text, _rep = effective(PARKED, ats, MODS, own=(OUT_NAME,))
    return name, text


def other_mods(mods: Path = MODS, ats: Path = ATS) -> list[str]:
    """Other mods that replace the same file (they must be off or BELOW ours in the Mod Manager)."""
    from companion.physics_mod import workshop_dirs
    cands = (sorted(mods.glob("*.scs")) + sorted(mods.glob("*.zip"))) if mods.is_dir() else []
    for w in workshop_dirs(ats):
        cands += sorted(w.rglob("*.scs")) + sorted(w.rglob("*.zip"))
    found = []
    for p in cands:
        if p.name.lower().startswith("zz_trucker_life"):
            continue
        try:
            if Source(p).read(PARKED):
                found.append(f"{p.parent.name}/{p.name}")
        except Exception:  # noqa: BLE001
            continue
    return found


def _set(body: str, key: str, value: str) -> str:
    """Set `key: value` inside one unit body (replace it, or add it before the closing brace)."""
    pat = re.compile(rf"^([ \t]*){re.escape(key)}\s*:.*$", re.M)
    if pat.search(body):
        return pat.sub(lambda m: f"{m.group(1)}{key}: {value}", body, count=1)
    return body.rstrip() + f"\n\t{key}: {value}\n"


def build(busy: int = 50, base: tuple[str, str] | None = None) -> tuple[str, dict]:
    name, text = base or base_text()
    from companion.mod_sources import units
    before = set(units(text))
    day, night = probabilities(busy)
    rep = {"busy": int(busy), "day": day, "night": night, "base": name, "units": []}

    def edit(m: re.Match) -> str:
        unit, body = m.group(2), m.group(3)
        if not TRUCK_UNIT.match(unit) or any(s in unit.split(".") for s in SKIP):
            return m.group(0)
        if unit.endswith(".day"):
            body = _set(body, "probability_day", f"{day}")
        elif unit.endswith(".night"):
            body = _set(body, "probability_night", f"{night}")
        else:
            body = _set(_set(_set(body, "probability_day", f"{day}"), "probability_night", f"{night}"),
                        "always_visible", "false")
        rep["units"].append(unit)
        return f"{m.group(1)}{body}\n}}"
    out = re.sub(r"(parked_vehicle\s*:\s*([\w.]+)[^{]*?\{)(.*?)\n\}", edit, text, flags=re.S)
    lost = before - set(units(out))
    if lost:                                                     # fail closed: never write a file that drops units
        raise RuntimeError(f"parking mod would drop {len(lost)} units ({', '.join(sorted(lost)[:5])})")
    return out, rep


MOD_ICON = Path(__file__).resolve().parent / "assets" / "mod_icon.jpg"   # 0.55.5: the Trucker Life logo

MANIFEST = """SiiNunit
{{
mod_package : .package_name
{{
	package_version: "1.0"
	display_name: "ATS Trucker Life - Busy truck stops ({busy}%)"
	author: "ATS Trucker Life"
	icon: "mod_icon.jpg"
	category[]: "ai_traffic"
	description_file: "description.txt"
}}
}}
"""


def write(text: str, rep: dict, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        if MOD_ICON.is_file():
            z.write(MOD_ICON, "mod_icon.jpg")
        z.writestr("manifest.sii", MANIFEST.format(busy=rep["busy"]))
        z.writestr("description.txt", f"Generated by ATS Trucker Life from the game's own {PARKED} ({rep['base']}).\n"
                                      f"Truck places taken: day {rep['day']:.0%}, night {rep['night']:.0%}.\n"
                                      "Keep it ABOVE other parked-vehicle mods in the Mod Manager.\n"
                                      + json.dumps({k: v for k, v in rep.items() if k != "units"}))
        z.writestr(PARKED, text)
    from companion.mod_sources import replace_file
    replace_file(tmp, out)                       # 0.47.3: retries while the old file is in use
    from companion.mod_bundle import written
    return written(out)


def built_busy(mods: Path = MODS) -> int | None:
    """The slider value the mod in the mod folder was built with (None = not there / unreadable)."""
    f = _part(mods)
    try:
        with zipfile.ZipFile(f) as z:
            m = re.search(r'Busy truck stops \((\d+)%\)', z.read("manifest.sii").decode("utf-8", "replace"))
        return int(m.group(1)) if m else None
    except (OSError, zipfile.BadZipFile, KeyError):
        return None


def remove(mods: Path = MODS) -> bool:
    from companion.mod_bundle import removed           # 0.69: one bundle (mod_bundle.py)
    return removed(mods, OUT_NAME)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--busy", type=int, default=50)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    text, rep = build(a.busy)
    print(json.dumps({**rep, "units": len(rep["units"]), "other_mods": other_mods()}, indent=1))
    if not a.dry_run:
        print("written", write(text, rep, MODS / OUT_NAME))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


def _part(mods: Path = MODS) -> Path:
    from companion.mod_bundle import part
    return part(mods, OUT_NAME)
