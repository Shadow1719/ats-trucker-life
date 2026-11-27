"""Price profiles: one percentage applied to every living expense.

The rule prices are plain US dollars. A profile scales all of them at charge
time without touching the rules, so they stay editable in PRICES & RULES:

* ``vanilla``  - the game's own economy
* ``gdc``      - GDC Logistics - Realistic Economy Mod
* ``custom``   - your own percentage

``auto`` picks ``gdc`` when that mod is in the active mods of the most recently
used ATS profile, otherwise ``vanilla``. The percentages are editable in
Settings; their defaults are a starting point, not values read from the mods
(GDC ships its economy files encrypted).
"""
from __future__ import annotations

import re
from pathlib import Path

PROFILES = ("vanilla", "gdc", "custom")
DEFAULT_PERCENT = {"vanilla": 100, "gdc": 100, "custom": 100}
MODES = ("auto",) + PROFILES
_GDC = re.compile(r"gdc\s*logistics.*economy|realistic\s+economy", re.I)


def latest_profile(ats_docs: Path) -> Path | None:
    files = [p for d in ("profiles", "steam_profiles") for p in Path(ats_docs).glob(f"{d}/*/profile.sii")]
    return max(files, key=lambda p: p.stat().st_mtime, default=None)


def active_mods(profile_sii: Path) -> list[str]:
    from .save_editor_v2 import actuator
    plain, _ = actuator._open_save(Path(profile_sii).read_bytes())  # noqa: SLF001
    return re.findall(r'active_mods\[\d+\]:\s*"([^"]*)"', plain.decode("utf-8", "replace"))


def detect(ats_docs: Path) -> tuple[str, str | None]:
    """(profile, name of the economy mod found or None)."""
    try:
        prof = latest_profile(ats_docs)
        mods = active_mods(prof) if prof else []
    except Exception:          # unreadable profile: fall back to the game's economy
        return "vanilla", None
    for m in mods:
        name = m.split("|", 1)[-1]
        if _GDC.search(name):
            return "gdc", name
    return "vanilla", None


def resolve(mode: str, percents: dict, ats_docs: Path) -> tuple[str, int, str | None]:
    """(profile used, percent, detected mod) for a Settings mode."""
    found = None
    profile = mode if mode in PROFILES and mode != "gdc" else None
    if profile is None:
        # 0.74.16 (the maintainer: "no GDC, take it out"): GDC is never used as a profile any more - "auto" is the game's
        # economy (ours on top); a GDC still in the mod list is only reported, so the player can switch it off
        _p, found = detect(ats_docs)
        profile = "vanilla" if mode != "custom" else "custom"
    pct = percents.get(profile, DEFAULT_PERCENT[profile]) if isinstance(percents, dict) else 100
    try:
        pct = max(0, int(pct))
    except (TypeError, ValueError):
        pct = 100
    return profile, pct, found
