"""0.53: the app's own calendar. ATS only knows the weekday; the date here = the day the profile was created (real
date, profile.sii creation_time) + the in-game days played (game.time // 1440). Also: which profile is being played,
US holidays and the CVSA enforcement weeks (for the ledger now, for markets / pay / inspections later)."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from pathlib import Path

DAY = 1440


def _hex_name(folder: str) -> str:
    try:
        return bytes.fromhex(folder).decode("utf-8")
    except ValueError:
        return folder


def active_profile(ats_dir: Path) -> dict | None:
    """The profile played last: the one with the newest file in its save folder (or profile.sii)."""
    best, best_t = None, -1.0
    for folder in ("profiles", "steam_profiles"):
        for prof in Path(ats_dir).glob(f"{folder}/*"):
            if not (prof / "profile.sii").is_file():
                continue
            t = max([p.stat().st_mtime for p in prof.glob("save/*/game.sii")] + [(prof / "profile.sii").stat().st_mtime])
            if t > best_t:
                best, best_t = prof, t
    if best is None:
        return None
    return {"id": best.name, "name": _hex_name(best.name), "path": str(best), "created": creation_time(best)}


def creation_time(profile_dir: Path) -> int | None:
    """Unix time the profile was made (profile.sii is usually encrypted: decoded with the save container code)."""
    try:
        raw = (Path(profile_dir) / "profile.sii").read_bytes()
        try:
            from .scs_container import decode
            raw = decode(raw)[0]
        except Exception:  # noqa: BLE001 - plain text profile, or a format we cannot read
            pass
        m = re.search(rb"creation_time\s*:\s*(\d+)", raw)
        return int(m.group(1)) if m else None
    except OSError:
        return None


def date_for(created: int | None, game_time) -> date | None:
    if not created or not isinstance(game_time, (int, float)):
        return None
    made = datetime.fromtimestamp(created).date()
    # game day 0 is a Monday: start on the Monday of the creation week so the weekday matches the one ATS shows
    return made - timedelta(days=made.weekday()) + timedelta(days=int(game_time // DAY))


def _nth(year, month, weekday, n):            # n-th weekday (0 = Monday) of the month; n = -1: the last
    if n > 0:
        d = date(year, month, 1)
        return d + timedelta(days=(weekday - d.weekday()) % 7 + 7 * (n - 1))
    d = date(year, month + 1, 1) - timedelta(days=1) if month < 12 else date(year, 12, 31)
    return d - timedelta(days=(d.weekday() - weekday) % 7)


def holidays(year: int) -> dict[date, str]:
    """US federal holidays (the ones trucking feels: closed receivers, holiday pay)."""
    return {date(year, 1, 1): "New Year's Day", _nth(year, 1, 0, 3): "Martin Luther King Jr. Day",
            _nth(year, 2, 0, 3): "Presidents' Day", _nth(year, 5, 0, -1): "Memorial Day",
            date(year, 6, 19): "Juneteenth", date(year, 7, 4): "Independence Day", _nth(year, 9, 0, 1): "Labor Day",
            _nth(year, 10, 0, 2): "Columbus Day", date(year, 11, 11): "Veterans Day",
            _nth(year, 11, 3, 4): "Thanksgiving", date(year, 12, 25): "Christmas Day"}


def cvsa_weeks(year: int) -> list[tuple[date, date, str]]:
    """CVSA enforcement campaigns (the real dates move a little each year: these are the usual weeks)."""
    road = _nth(year, 5, 1, 3)                                    # International Roadcheck: Tue-Thu, mid May
    safe = _nth(year, 7, 6, 2)                                    # Operation Safe Driver Week: Sun-Sat, mid July
    brake = _nth(year, 8, 6, 4)                                   # Brake Safety Week: Sun-Sat, late August
    return [(road, road + timedelta(days=2), "CVSA International Roadcheck"),
            (safe, safe + timedelta(days=6), "Operation Safe Driver Week"),
            (brake, brake + timedelta(days=6), "CVSA Brake Safety Week")]


def events_on(d: date) -> list[str]:
    out = [holidays(d.year)[d]] if d in holidays(d.year) else []
    out += [name for a, b, name in cvsa_weeks(d.year) if a <= d <= b]
    return out


def describe(d: date | None) -> str:
    if d is None:
        return ""
    ev = events_on(d)
    return d.strftime("%a, %b %d, %Y") + (f" - {', '.join(ev)}" if ev else "")
