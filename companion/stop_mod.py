"""0.56: the "California stop" - how AI traffic stops at stop signs (a generated mod, the game's own file).

def/world/traffic_rules.sii, unit `traffic_rule.stop` (rule "stop"), two numbers:

* num_params[0]  block time: how long a car waits after it counts as stopped (s)          game 0.5   rolling 1.0
* num_params[1]  stop speed: under this speed the car counts as stopped (m/s)            game 0.5   rolling 5.0

Game = a full stop (under 1.8 km/h), then 0.5 s. "Rolling" = the values of Workshop 3032249211 "California Stop"
(read in round 2, 2026-10-14): under 18 km/h / 11 mph counts as stopped, then 1 s - cars roll through stop signs
like real drivers do. That mod ships a copy of the whole file per game version; this one changes only that unit in
the player's own file (the other 129 units stay as the game has them, whatever the version).

Base = the game's archives only (another mod's file is never copied). Output: zz_trucker_life_stop.scs, ABOVE any other
mod that replaces def/world/traffic_rules.sii. Preset "game" writes nothing (the mod is removed).

    python -m companion.stop_mod [--preset rolling|custom] [--dry-run]
"""
from __future__ import annotations

from . import res  # 0.80.0: the Framework's / the addons' own files (res.find)
import argparse
import json
import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from companion.game_files import ATS, MODS, Source  # noqa: E402 - 2026-11-06: not through economy_mod

OUT_NAME = "zz_trucker_life_stop.scs"
RULES = "def/world/traffic_rules.sii"
UNIT = "traffic_rule.stop"
KEYS = ("wait_s", "stop_speed_ms")
PRESETS = {"game": {"wait_s": 0.5, "stop_speed_ms": 0.5}, "rolling": {"wait_s": 1.0, "stop_speed_ms": 5.0}}
LIMITS = {"wait_s": (0.0, 3.0), "stop_speed_ms": (0.2, 8.0)}      # 8 m/s = 29 km/h: past that it is not a stop
WORKSHOP_CALI_STOP = "3032249211"


def values_for(preset: str, custom: dict | None = None) -> dict:
    if preset in PRESETS:
        return dict(PRESETS[preset])
    out = dict(PRESETS["rolling"])
    for k, v in (custom or {}).items():
        if k in out:
            try:
                lo, hi = LIMITS[k]
                out[k] = round(max(lo, min(hi, float(v))), 2)
            except (TypeError, ValueError):
                pass
    return out


def base_text(ats: Path = ATS) -> tuple[str, str]:
    from companion.traffic_mod import game_text
    return game_text(RULES, ats)


def build(preset: str = "rolling", custom: dict | None = None, base: tuple[str, str] | None = None) -> tuple[str, dict]:
    name, text = base or base_text()
    m = re.search(rf"^[ \t]*traffic_rule_data\s*:\s*{re.escape(UNIT)}\s*\{{", text, re.M)
    if not m:
        raise RuntimeError(f"{UNIT} not in {name} - nothing to change")
    end = text.find("\n}", m.end())
    body = text[m.end():end]
    if not re.search(r'rule:\s*"stop"', body):
        raise RuntimeError(f"{UNIT} is not a stop rule in {name}")
    lines = list(re.finditer(r"^(\s*num_params\[\]\s*:\s*)([-\d.]+)", body, re.M))
    if len(lines) < 2:
        raise RuntimeError(f"{UNIT} has {len(lines)} num_params in {name} (2 expected)")
    want = values_for(preset, custom)
    rep = {"preset": preset, "base": name, "changed": {}}
    new_body, last = [], 0
    for mm, key in zip(lines[:2], KEYS):
        v = want[key]
        s = f"{v:.1f}" if round(v, 1) == v else f"{v:g}"         # like the game writes them: 0.5, 1.0, 5.0
        new_body += [body[last:mm.start(2)], s]
        if float(mm.group(2)) != v:
            rep["changed"][key] = f"{mm.group(2)} -> {s}"
        last = mm.end(2)
    body = "".join(new_body) + body[last:]
    return text[:m.end()] + body + text[end:], rep


def other_mods(mods: Path = MODS, ats: Path = ATS) -> list[str]:
    """Other mods that replace def/world/traffic_rules.sii (they must be off or BELOW ours). Names only."""
    from companion.physics_mod import workshop_dirs
    found = []
    roots: list[tuple[Path, Path | None]] = [(p, None) for p in (sorted(mods.glob("*.scs")) + sorted(mods.glob("*.zip"))
                                                                  if mods.is_dir() else [])]
    for w in workshop_dirs(ats):
        roots += [(p, w) for p in sorted(w.rglob("*.scs")) + sorted(w.rglob("*.zip"))]
        for p in w.rglob("traffic_rules.sii"):           # unpacked (California Stop: <version>_content/def/world/...)
            if p.as_posix().lower().endswith(RULES):
                found.append(f"Workshop {p.relative_to(w).parts[0]}")
    for p, w in roots:
        if p.name.lower().startswith("zz_trucker_life"):
            continue
        try:
            if Source(p).read(RULES):
                found.append(f"Workshop {p.relative_to(w).parts[0]}" if w is not None else p.name)
        except Exception:  # noqa: BLE001 - unreadable archive
            continue
    return sorted(set(found))


MOD_ICON = res.find("assets", "mod_icon.jpg")
MANIFEST = """SiiNunit
{{
mod_package : .package_name
{{
	package_version: "1.0"
	display_name: "ATS Trucker Life - Stop signs ({preset})"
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
        z.writestr("manifest.sii", MANIFEST.format(preset={"rolling": "rolling stop"}.get(rep["preset"], "custom")))
        z.writestr("description.txt", f"Generated by ATS Trucker Life on top of: {rep['base']}\n"
                                      "Put it ABOVE any other mod that replaces def/world/traffic_rules.sii.\n"
                                      + json.dumps(rep["changed"], indent=1))
        z.writestr(RULES, text)
    from companion.mod_sources import replace_file
    replace_file(tmp, out)
    from companion.mod_bundle import written
    return written(out)


def remove(mods: Path = MODS) -> bool:
    from companion.mod_bundle import removed           # 0.69: one bundle (mod_bundle.py)
    return removed(mods, OUT_NAME)


def apply(preset: str, custom: dict | None = None, mods: Path = MODS, base: tuple[str, str] | None = None):
    """The Settings button: "game" removes our mod, anything else (re)writes it. Returns (path|None, rep)."""
    if preset == "game":
        return None, {"preset": "game", "removed": remove(mods)}
    text, rep = build(preset, custom, base)
    return write(text, rep, _part(mods)), rep


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--preset", choices=("game", "rolling", "custom"), default="rolling")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if a.dry_run:
        print(json.dumps(build(a.preset)[1], indent=1))
        return 0
    path, rep = apply(a.preset)
    print(json.dumps(rep, indent=1), path or "")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


def _part(mods: Path = MODS) -> Path:
    from companion.mod_bundle import part
    return part(mods, OUT_NAME)
