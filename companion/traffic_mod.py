"""0.44: room for real rush hours - a small traffic mod generated from the player's own game files.

The game never has more than `max_vehicle_count` AI vehicles around the player (def/traffic_data.sii, vanilla 50),
and every spawn rule in def/world/traffic_rules_spawn.sui has its own "count limit" per hour. The app's rush hour
(g_traffic by the hour, see traffic.py) raises how often vehicles spawn, but it runs into those ceilings, so
5 PM on the interstate never looks like 5 PM.

This generator copies the game's two files and changes only the ceilings:

* traffic_data.sii:        max_vehicle_count = the slider (50-500)
* traffic_rules_spawn.sui: every "count limit" of the road density rules x (slider / 50), never above the slider

Spawn frequencies, the hours, trains and trams stay as the game has them; the hourly shape is still the app's
g_traffic schedule. More AI costs CPU: 200-250 is a reasonable first try on a Ryzen 5 7600.

Output: Documents/American Truck Simulator/mod/zz_trucker_life_traffic.scs, generated on the player's PC from the
player's own files and never distributed.

    python -m companion.traffic_mod [--max 250] [--dry-run]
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
from companion.sii_text import get_key, set_key  # noqa: E402

OUT_NAME = "zz_trucker_life_traffic.scs"
DATA = "def/traffic_data.sii"
SPAWN = "def/world/traffic_rules_spawn.sui"
VANILLA_MAX = 50
# 0.74.23.41 (an audit): only the ordinary car / truck / bus rules grow with the cap. Custom (field / walk road,
# slow), depot (context), police / medical / fire spawns keep the game's own policy
SKIP_KINDS = ("train", "tram", "_custom", "context", "police", "medical", "fire")


def game_text(path: str, ats: Path = ATS) -> tuple[str, str]:
    from companion.parking_mod import game_archives
    got = None
    for p in game_archives(ats):
        try:
            t = Source(p).read(path)
        except Exception:  # noqa: BLE001 - unreadable archive
            continue
        if t:
            got = (p.name, t)
    if not got:
        raise RuntimeError(f"{path} not found in the game archives ({ats})")
    return got


def other_mods(mods: Path = MODS, ats: Path = ATS) -> list[str]:
    """Other mods that replace one of the two files (they must be off or BELOW ours in the Mod Manager)."""
    from companion.physics_mod import workshop_dirs
    cands = (sorted(mods.glob("*.scs")) + sorted(mods.glob("*.zip"))) if mods.is_dir() else []
    for w in workshop_dirs(ats):
        cands += sorted(w.rglob("*.scs")) + sorted(w.rglob("*.zip"))
    found = []
    for p in cands:
        if p.name.lower().startswith("zz_trucker_life"):
            continue
        try:
            s = Source(p)
            if s.read(DATA) or s.read(SPAWN):
                found.append(f"{p.parent.name}/{p.name}")
        except Exception:  # noqa: BLE001
            continue
    for w in workshop_dirs(ats):                       # unpacked Workshop mods (e.g. Real Traffic Density)
        for d in sorted(w.glob("*/*")):
            if d.is_dir() and ((d / DATA).is_file() or (d / SPAWN).is_file()) and f"workshop {d.parent.name}" not in found:
                found.append(f"workshop {d.parent.name}")       # one line per mod, not per game version folder
    return found


def scale_spawn(text: str, cap: int, base_max: int = VANILLA_MAX) -> tuple[str, list[str]]:
    """Multiply the count limits of the road density rules by cap / base_max (at most cap, never down)."""
    k = max(1.0, cap / max(1, base_max))
    changed = []
    # T01: a rule another rule pulls in (additional_rules[]) carries that rule's policy - the game's s_cust_r keeps
    # s_truck_r at ONE vehicle "until vehicles are able to avoid each other at narrow (field/walk) roads"
    shared = set(re.findall(r"additional_rules\[\]\s*:\s*([\w.]+)", text))

    def unit(m: re.Match) -> str:
        name, body = m.group(1), m.group(2)
        kinds = " ".join(re.findall(r'str_params\[\]\s*:\s*"([^"]*)"', body))
        if 'rule: "density"' not in body.replace("rule:\t", "rule: ") or any(s in kinds for s in SKIP_KINDS) \
                or name in shared or "exclusive" in kinds:
            return m.group(0)
        lines = body.split("\n")
        nums = [i for i, line in enumerate(lines) if re.match(r"\s*num_params\[\]\s*:", line)]
        if not nums or len(nums) % 3:
            return m.group(0)
        for j in range(2, len(nums), 3):                      # (hour, frequency, count limit) triplets
            i = nums[j]
            mm = re.match(r"(\s*num_params\[\]\s*:\s*)([0-9.]+)(.*)$", lines[i])
            if not mm:
                return m.group(0)
            old = float(mm.group(2))
            new = 0 if old == 0 else min(cap, max(1, round(old * k)))     # T01: none stays none
            lines[i] = f"{mm.group(1)}{new}{mm.group(3)}"
        changed.append(name)
        return f"traffic_rule_data : {name}\n{{" + "\n".join(lines) + "}"
    out = re.sub(r"traffic_rule_data\s*:\s*([\w.]+)[^{]*?\{(.*?)\}", unit, text, flags=re.S)
    return out, changed


# 0.64: the hours by road type (the player's call: rush hour near the cities, more trucks at night, more traffic by
# day). The game already splits its spawn rules into urban / highway / truck ones, each with a few (hour, frequency,
# count limit) points; we give them a day shape. Values x the rule's own daytime value. Max 6 points, like the
# game's own files use 3-4 (we do not know if it reads more). The weekday / weekend difference stays in the app
# (g_traffic), because a mod cannot know the day.
PROFILES = {
    "urban": [(0, 0.3), (6, 0.9), (7, 1.6), (9, 0.9), (16, 1.6), (19, 0.6)],        # commute peaks in the cities
    "road": [(0, 0.35), (6, 1.0), (7, 1.5), (9, 1.1), (16, 1.6), (19, 0.7)],         # 0.65.3: busy peaks out of town too
    "truck": [(0, 2.0), (5, 1.4), (9, 0.9), (18, 1.1), (22, 2.0)],                   # long-haul trucks: the night
    "urban_truck": [(0, 0.2), (6, 1.2), (12, 1.0), (18, 0.5)],                       # deliveries: business hours
}
# 2026-11-10 ("runtime curve mode"): the car rules are FLAT (the rule's daytime value at every hour) and
# the app's g_traffic carries the whole real curve (FHWA 2023), the day and the weather. g_traffic reaches the truck
# rules too, so they hold the research truck count over that car curve (traffic.truck_profile): fewer trucks at night.
# (0.73.17-0.82: the car rules held 6 steps of the curve and the trucks 2x at night - the opposite of the research.)
from companion.traffic import truck_profile as _trucks  # noqa: E402

PROFILES["urban"] = [(0, 1.0)]
PROFILES["road"] = [(0, 1.0)]
PROFILES["truck"] = _trucks("road")
PROFILES["urban_truck"] = _trucks("urban")
# in every shaped line: the app reads it to know the bundle is the flat one (an older "(ATS Trucker Life)" one is not)
FLAT_MARK = "(ATS Trucker Life flat)"
RULE_PROFILE = {
    "traffic_rule.s_car_u": "urban", "traffic_rule.s_car_uh": "urban", "traffic_rule.s_car_c_u": "urban",
    "traffic_rule.s_car_cs_u": "urban", "traffic_rule.s_car_h": "road", "traffic_rule.s_car_l": "road",
    "traffic_rule.s_truck_h": "truck", "traffic_rule.s_truck_l": "truck", "traffic_rule.s_truck_d_l": "truck",
    "traffic_rule.s_truck_u": "urban_truck", "traffic_rule.s_trl_u": "urban_truck",
    "traffic_rule.s_trm_u": "urban_truck", "traffic_rule.s_trh_u": "urban_truck",
}
SHAPE = {"mild": 0.5, "normal": 1.0, "strong": 1.5}
REACH_KEYS = ("spawn_distance_forward", "spawn_distance_backward", "remove_distance_forward", "remove_distance_backward")


def shape_spawn(text: str, strength: str = "normal") -> tuple[str, list[str]]:
    """Give the urban / highway / truck density rules our day shape (after scale_spawn: counts already raised)."""
    s = SHAPE.get(strength, 1.0)
    shaped = []

    def unit(m: re.Match) -> str:
        name, body = m.group(1), m.group(2)
        prof = RULE_PROFILE.get(name)
        if not prof:
            return m.group(0)
        lines = body.split("\n")
        idx = [i for i, line in enumerate(lines) if re.match(r"\s*num_params\[\]\s*:", line)]
        vals = []
        for i in idx:
            mm = re.match(r"\s*num_params\[\]\s*:\s*([0-9.]+)", lines[i])
            if not mm:
                return m.group(0)
            vals.append(float(mm.group(1)))
        if not vals or len(vals) % 3:
            return m.group(0)
        trip = [vals[k:k + 3] for k in range(0, len(vals), 3)]
        day = next((t for t in trip if 6 <= t[0] <= 16), trip[0])      # the rule's own daytime value
        new = []
        for hour, f in PROFILES[prof]:
            k = max(0.1, 1.0 + (f - 1.0) * s)
            new += [f"\tnum_params[]: {hour:.1f}\t# {hour:02d}:00 {FLAT_MARK}",
                    f"\tnum_params[]: {round(day[1] * k, 3):g}\t# frequency",
                    f"\tnum_params[]: {max(1, round(day[2] * k))}\t# count limit"]
        drop = set(idx)
        out = [line for i, line in enumerate(lines) if i not in drop]
        out[idx[0]:idx[0]] = new
        shaped.append(name)
        return f"traffic_rule_data : {name}\n{{" + "\n".join(out) + "}"
    out = re.sub(r"traffic_rule_data\s*:\s*([\w.]+)[^{]*?\{(.*?)\}", unit, text, flags=re.S)
    return out, shaped


def drivers(reckless: int = 50, spread: int = 50) -> dict:
    """0.45: the drivers' mix, from two sliders (reckless 50 = the game's own drivers).

    Every AI driver already gets its own safety and patience factor and its own preferred speed when it spawns;
    these documented traffic_data attributes shift / widen the whole population:
    * ai_safety_modifier   <-1;1>  low = short gaps, abrupt braking, lights on late
    * ai_patience_modifier <-1;1>  low = overtakes more, horns sooner, waits less when yielding
    * ai_speed_coef_preferred (min, max)  x the speed limit: the slow ones and the leadfoots
    * ai_speed_coef_wetness / _fog (min, max)  how much they slow down in rain / fog (reckless ones: less)
    """
    r = (max(0, min(100, int(reckless))) - 50) / 50          # -1 careful .. 1 reckless
    w = max(0, min(100, int(spread))) / 100                  # 0 narrow .. 1 wide
    rnd = lambda v: round(v, 2) + 0.0  # noqa: E731 - never "-0.0"
    return {
        "ai_safety_modifier": rnd(-0.6 * r),
        "ai_patience_modifier": rnd(-0.5 * r),
        "ai_speed_coef_preferred": (rnd(1.0 - 0.16 * w), rnd(1.12 + 0.22 * w)),
        "ai_speed_coef_wetness": (rnd(0.85 + 0.1 * max(0.0, r)), rnd(0.95 + 0.04 * max(0.0, r))),
        "ai_speed_coef_fog": (rnd(0.80 + 0.12 * max(0.0, r)), rnd(0.90 + 0.08 * max(0.0, r))),
    }


def put_key(text: str, key: str, value) -> str:
    """Set an attribute of the traffic_data unit: replace an active line, else add it before the unit's brace."""
    v = f"({value[0]}, {value[1]})" if isinstance(value, tuple) else f"{value}"
    pat = re.compile(rf"^([ \t]*){re.escape(key)}\s*:[^#\n]*", re.M)
    if pat.search(text):                             # 0.64: keep a space before a trailing "# comment"
        return pat.sub(lambda m: f"{m.group(1)}{key}: {v}" + (" " if text[m.end():m.end() + 1] == "#" else ""),
                       text, count=1)
    m = re.search(r"traffic_data\s*:\s*[\w.]+\s*\{", text)
    end = text.find("\n}", m.end()) if m else -1
    if end < 0:
        raise RuntimeError("traffic_data unit not found")
    return text[:end] + f"\n\t{key}: {v}\t# ATS Trucker Life" + text[end:]


def build(cap: int = 250, data: tuple[str, str] | None = None, spawn: tuple[str, str] | None = None,
          reckless: int | None = None, spread: int | None = None, shape: str | None = None,
          reach: int = 100) -> tuple[dict, dict]:
    """shape: None = the game's own hours, else "mild" / "normal" / "strong" (0.64); reach: spawn window in %."""
    cap = max(VANILLA_MAX, min(500, int(cap)))
    from companion.mod_sources import effective, units
    if data is None:                                 # 0.46.1: the files as the game sees them WITH the active mods
        dname, dtext, _r = effective(DATA, own=(OUT_NAME,))
    else:
        dname, dtext = data
    if spawn is None:
        sname, stext, _r = effective(SPAWN, own=(OUT_NAME,))
    else:
        sname, stext = spawn
    before = set(units(dtext)), set(units(stext))
    old = get_key(dtext, "max_vehicle_count")
    dtext, n = set_key(dtext, "max_vehicle_count", cap)
    if not n:
        raise RuntimeError("max_vehicle_count not found in traffic_data.sii")
    # 0.74.23.41 (an audit): 50 / 50 = the game's drivers = these keys NOT written (the source's own values
    # stay - our "neutral" numbers were never proven to be the game's compiled defaults)
    keep = reckless is None or spread is None or (int(reckless), int(spread)) == (50, 50)
    mix = {} if keep else drivers(reckless, spread)
    for key, value in mix.items():
        dtext = put_key(dtext, key, value)
    try:
        base_max = int(float(old)) if old is not None else VANILLA_MAX
    except ValueError:
        base_max = VANILLA_MAX
    stext, rules = scale_spawn(stext, cap, base_max)
    shaped = []
    if shape:
        stext, shaped = shape_spawn(stext, shape)
    reach = max(100, min(200, int(reach)))
    if reach != 100:                                 # 0.64: a wider window = more of the AI is on screen
        for key in REACH_KEYS:
            try:
                dtext = put_key(dtext, key, round(float(get_key(dtext, key)) * reach / 100, 1))
            except (TypeError, ValueError):
                continue
    lost = (before[0] - set(units(dtext))) | (before[1] - set(units(stext)))
    if lost:                                         # fail closed: never write a file that drops units
        raise RuntimeError(f"traffic mod would drop {len(lost)} units ({', '.join(sorted(lost)[:5])})")
    sig = (f"{cap}" + (f"/r{int(reckless)}/s{int(spread)}" if mix else "") + (f"/h{shape}" if shape else "")
           + (f"/d{reach}" if reach != 100 else ""))
    rep = {"max": cap, "old_max": old, "base": f"{dname} / {sname}", "rules": rules, "drivers": mix, "sig": sig,
           "shaped": shaped, "reach": reach}
    return {DATA: dtext, SPAWN: stext}, rep


MOD_ICON = Path(__file__).resolve().parent / "assets" / "mod_icon.jpg"   # 0.55.5: the Trucker Life logo

MANIFEST = """SiiNunit
{{
mod_package : .package_name
{{
	package_version: "1.0"
	display_name: "ATS Trucker Life - Traffic room ({cap} vehicles)"
	author: "ATS Trucker Life"
	icon: "mod_icon.jpg"
	category[]: "ai_traffic"
	description_file: "description.txt"
}}
}}
"""


def write(files: dict, rep: dict, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        if MOD_ICON.is_file():
            z.write(MOD_ICON, "mod_icon.jpg")
        z.writestr("manifest.sii", MANIFEST.format(cap=rep["max"]))
        z.writestr("description.txt", f"Generated by ATS Trucker Life from the game's own files ({rep['base']}).\n"
                                      f"Up to {rep['max']} AI vehicles (game: {rep['old_max']}); "
                                      f"{len(rep['rules'])} spawn rules allow proportionally more.\n"
                                      + (f"Drivers: {json.dumps(rep['drivers'])}\n" if rep.get("drivers") else "")
                                      + "Keep it ABOVE other traffic density mods in the Mod Manager.\n"
                                      + f"sig: {rep.get('sig', rep['max'])}\n")
        for path, text in files.items():
            z.writestr(path, text)
    from companion.mod_sources import replace_file
    replace_file(tmp, out)                       # 0.47.3: retries while the old file is in use
    from companion.mod_bundle import written
    return written(out)


def built_max(mods: Path = MODS) -> int | None:
    try:
        with zipfile.ZipFile(_part(mods)) as z:
            m = re.search(r"Traffic room \((\d+) vehicles\)", z.read("manifest.sii").decode("utf-8", "replace"))
        return int(m.group(1)) if m else None
    except (OSError, zipfile.BadZipFile, KeyError):
        return None


def built_sig(mods: Path = MODS) -> str | None:
    """What the mod in the mod folder was built with ("250/r50/s50"); None = not there / unreadable."""
    try:
        with zipfile.ZipFile(_part(mods)) as z:
            m = re.search(r"^sig: (\S+)", z.read("description.txt").decode("utf-8", "replace"), re.M)
        return m.group(1) if m else None
    except (OSError, zipfile.BadZipFile, KeyError):
        return None


def remove(mods: Path = MODS) -> bool:
    from companion.mod_bundle import removed           # 0.69: one bundle (mod_bundle.py)
    return removed(mods, OUT_NAME)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max", type=int, default=250)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    files, rep = build(a.max)
    print(json.dumps({**rep, "rules": len(rep["rules"]), "other_mods": other_mods()}, indent=1))
    if not a.dry_run:
        print("written", write(files, rep, MODS / OUT_NAME))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


def _part(mods: Path = MODS) -> Path:
    from companion.mod_bundle import part
    return part(mods, OUT_NAME)
