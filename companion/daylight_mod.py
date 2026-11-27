"""0.56: real-life daylight - the length of the day follows the app's calendar (a generated mod, the game's own file).

The game reads def/env_data.sii (unit `env.data`) once, at start. Vanilla has `day_in_year: 172` (the summer
solstice: the longest day all year) and `summer_time: 1`. The sun's height on that day drives the sun profiles of
def/climate/*/nice|bad.sii, so writing the day of the year moves sunrise / sunset. This writes:

* day_in_year    the in-game date of the app's calendar (game_calendar: profile creation + days played), NOT the
                 real date - a week of driving moves the game ahead of the real calendar; on the game's 365-day
                 scale (no leap day, see game_day)
* summer_time    1 between the 2nd Sunday of March and the 1st Sunday of November (US / Canada rule), else 0

`lamps_on_elevation` stays as the game's file has it; `thunderstorm_probability` is the game's, the climate's share of
storms for the month and place (default "real"), or the player's value. Base = the game's def.scs only
(another mod's file is never copied). Output: zz_trucker_life_daylight.scs, ABOVE any other day / night mod (e.g.
Workshop 1247532088 "Actual Day-/Night times"). The game reads it at start, so it is rewritten while ATS is closed.

Also the season hint: which seasonal graphics mod (Grimes: Spring, Early / Late Autumn, Frosty) fits the in-game
date, and which one game.log says is active. A hint only - the app never switches mods.

    python -m companion.daylight_mod --date 2026-12-20 [--dry-run]
"""
from __future__ import annotations

from . import res  # 0.80.0: the Framework's / the addons' own files (res.find)
import argparse
import json
import sys
import zipfile
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from companion.game_files import ATS, MODS, Source  # noqa: E402 - 2026-11-05: their homes (Live weather has no economy)
from companion.sii_text import get_key, set_key  # noqa: E402

OUT_NAME = "zz_trucker_life_daylight.scs"
ENV = "def/env_data.sii"
WORKSHOP_DAYNIGHT = "1247532088"


def dst(d: date) -> bool:
    """US / Canada summer time: from the 2nd Sunday of March to the 1st Sunday of November."""
    mar1, nov1 = date(d.year, 3, 1), date(d.year, 11, 1)
    start = mar1 + timedelta(days=(6 - mar1.weekday()) % 7 + 7)
    end = nov1 + timedelta(days=(6 - nov1.weekday()) % 7)
    return start <= d < end


def game_day(d: date) -> int:
    """The day of the year on the game's 365-day scale. The game's own file names day 172 the summer solstice
    (21 June of a common year) and has no leap day, so in a leap year 1 Mar - 31 Dec are one ordinal lower
    (20 Dec 2028 = ordinal 355 -> 354, the same sun as 20 Dec 2026) and 29 Feb is written as 28 Feb (59).
    Never 366."""
    n = d.timetuple().tm_yday
    leap = d.year % 4 == 0 and (d.year % 100 != 0 or d.year % 400 == 0)
    return n - 1 if leap and n >= 60 else n


def values_for(d: date) -> dict:
    return {"day_in_year": game_day(d), "summer_time": 1 if dst(d) else 0}


# thunderstorm_probability: the game's share of bad weather that comes as a thunderstorm (vanilla 0.37 all year,
# Workshop 1247532088 0.15). "real" = the share of the wet days that have thunder in the climate normals
# of the zone where the truck last was, for the in-game month: summer storms on the plains, almost none in winter.
STORM_LIMITS = (0.0, 1.0)


def storm_share(zone_row: list[float]) -> float:
    """Thunder days / rain days (wet days that are not snow days) of one zone-month row of climate.json."""
    from companion.weather import I
    rain_days = zone_row[I["wet"]] - zone_row[I["snow"]]
    if rain_days <= 0.05:
        return 0.0
    return round(max(0.0, min(1.0, zone_row[I["thunder"]] / rain_days)), 2)


def storm_for(d: date, mode: str = "real", custom=None, state: str | None = None, city: str | None = None,
              climate=None) -> tuple[float | None, str]:
    """(value to write or None = keep the game's, why). real without a known place = the game's value."""
    if mode == "custom":
        try:
            lo, hi = STORM_LIMITS
            return round(max(lo, min(hi, float(custom))), 2), "your value"
        except (TypeError, ValueError):
            return None, "custom value not a number - the game's"
    if mode != "real":
        return None, "the game's"
    if not state:
        return None, "place not known yet - the game's"
    from companion.weather import Climate
    climate = climate or Climate()
    zone = climate.zone_for(state, city)
    if zone is None:
        return None, f"no climate data for {state} - the game's"
    return storm_share(climate.month(zone, d.month)), f"climate {zone}, month {d.month}"


def build(d: date, base_text: str | None = None, storm: float | None = None) -> tuple[str, dict]:
    text = base_text if base_text is not None else (Source(ATS / "def.scs").read(ENV) or "")
    if not text:
        raise RuntimeError("no def/env_data.sii in def.scs (game folder?)")
    want = values_for(d)
    if storm is not None:
        want["thunderstorm_probability"] = storm
    rep = {"date": d.isoformat(), "changed": {}, "missing": []}
    for key, val in want.items():
        old = get_key(text, key)
        if old is None:
            rep["missing"].append(key)                  # never invent a key the game's file does not have
            continue
        text, n = set_key(text, key, val)
        old = old.split("/")[0].strip()
        if n and old != f"{val}":
            rep["changed"][key] = f"{old} -> {val}"
    if "day_in_year" in rep["missing"]:
        raise RuntimeError("day_in_year is not in the game's env_data.sii - nothing to change")
    return text, rep


def other_daylight_mods(mods: Path = MODS, ats: Path = ATS) -> list[str]:
    """Names of other mods that ship their own env_data.sii (they must be BELOW ours or off). Read-only, names only."""
    from companion.physics_mod import workshop_dirs
    found = []
    cands = sorted(mods.glob("*.scs")) + sorted(mods.glob("*.zip")) if mods.is_dir() else []
    def label(p: Path, w: Path | None) -> str:          # the Workshop item id, not the 270880 root / a version folder
        return f"Workshop {p.relative_to(w).parts[0]}" if w is not None else p.name

    roots: list[tuple[Path, Path | None]] = [(p, None) for p in cands]
    for w in workshop_dirs(ats):
        roots += [(p, w) for p in sorted(w.rglob("*.scs")) + sorted(w.rglob("*.zip"))]
        for p in w.rglob("env_data.sii"):                # unpacked Workshop item (e.g. 1247532088: latest/def/...)
            if p.as_posix().lower().endswith(ENV):
                found.append(label(p, w))
    for p, w in roots:
        if p.name.lower().startswith("zz_trucker_life"):
            continue
        try:
            if Source(p).read(ENV):
                found.append(label(p, w))
        except Exception:  # noqa: BLE001 - unreadable archive: not ours to judge
            continue
    return sorted(set(found))


MOD_ICON = res.find("assets", "mod_icon.jpg")
MANIFEST = """SiiNunit
{
mod_package : .package_name
{
	package_version: "1.0"
	display_name: "ATS Trucker Life - Real daylight"
	author: "ATS Trucker Life"
	icon: "mod_icon.jpg"
	category[]: "other"
	description_file: "description.txt"
	mp_mod_optional: true
}
}
"""


def write(text: str, rep: dict, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        if MOD_ICON.is_file():
            z.write(MOD_ICON, "mod_icon.jpg")
        z.writestr("manifest.sii", MANIFEST)
        z.writestr("description.txt", f"Generated by ATS Trucker Life for the in-game date {rep['date']}.\n"
                                      "Put it ABOVE any other day / night mod in the Mod Manager.\n"
                                      + json.dumps(rep["changed"], indent=1))
        z.writestr(ENV, text)
    from companion.mod_sources import replace_file
    replace_file(tmp, out)
    from companion.mod_bundle import written
    return written(out)


def remove(mods: Path = MODS) -> bool:
    from companion.mod_bundle import removed           # 0.69: one bundle (mod_bundle.py)
    return removed(mods, OUT_NAME)


def apply(d: date, mods: Path = MODS, base_text: str | None = None, storm: float | None = None):
    text, rep = build(d, base_text, storm)
    return write(text, rep, _part(mods)), rep


# --- season hint ----------------------------------------------------------------------------------------------------
# (season, first day "MM-DD", keywords of the mod package names that show it). Summer = no seasonal mod (vanilla).
SEASONS = (
    ("spring", "03-15", "spring"),
    ("summer", "06-01", "summer"),
    ("early_autumn", "09-15", "early_autumn, early autumn"),
    ("late_autumn", "11-01", "late_autumn, late autumn"),
    ("winter", "12-15", "frosty, winter"),
)
SEASON_MODS = {"spring": "Grimes Spring", "summer": "no seasonal mod (the game's summer)",
               "early_autumn": "Grimes Early Autumn", "late_autumn": "Grimes Late Autumn", "winter": "Grimes Frosty"}


def _mmdd(v: str) -> tuple[int, int] | None:
    try:
        m, d = (int(x) for x in str(v).strip().split("-"))
        date(2001, m, d)
        return m, d
    except (TypeError, ValueError):
        return None


def table(custom: dict | None = None) -> list[tuple[str, tuple[int, int], list[str]]]:
    """SEASONS with the player's start dates / keywords ({season: {"start": "MM-DD", "keys": "a, b"}}), sorted."""
    out = []
    for name, start, keys in SEASONS:
        c = (custom or {}).get(name) or {}
        md = _mmdd(c.get("start")) or _mmdd(start)
        kw = [k.strip().lower() for k in str(c.get("keys") or keys).split(",") if k.strip()]
        out.append((name, md, kw))
    return sorted(out, key=lambda r: r[1])


def season_for(d: date, custom: dict | None = None) -> str:
    rows = table(custom)
    cur = rows[-1][0]                              # before the first start of the year: the last season of last year
    for name, (m, dd), _ in rows:
        if (d.month, d.day) >= (m, dd):
            cur = name
    return cur


def active_seasons(active: set[str] | None, custom: dict | None = None) -> list[str]:
    """Seasons whose mod game.log lists as active (by keyword in the package name). [] = none / unknown."""
    names = [a.replace("_", " ") for a in (active or ())]
    out = []
    for season, _, keys in table(custom):
        if season != "summer" and any(k.replace("_", " ") in n for k in keys for n in names):
            out.append(season)
    return out


def season_hint(d: date, active: set[str] | None, custom: dict | None = None) -> dict:
    """{"season", "want", "active": [...], "ok": bool, "next": (season, date)}: ok = the active mods fit the date."""
    want = season_for(d, custom)
    act = active_seasons(active, custom)
    ok = act == [want] or (want == "summer" and not act)
    rows = table(custom)
    nxt = None
    for name, (m, dd), _ in rows:
        for y in (d.year, d.year + 1):
            when = date(y, m, dd)
            if when > d and name != want and (nxt is None or when < nxt[1]):
                nxt = (name, when)
    return {"season": want, "want": SEASON_MODS[want], "active": act, "ok": ok, "next": nxt,
            "known": active is not None}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=date.today().isoformat(), help="in-game date YYYY-MM-DD")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    d = date.fromisoformat(a.date)
    if a.dry_run:
        print(json.dumps(build(d)[1], indent=1))
        return 0
    path, rep = apply(d)
    print(json.dumps(rep, indent=1), path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


def _part(mods: Path = MODS) -> Path:
    from companion.mod_bundle import part
    return part(mods, OUT_NAME)
