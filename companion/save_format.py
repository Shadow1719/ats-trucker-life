"""0.74.12: text saves (the maintainer's Fleet page: "ScsC payload is binary_bsii" - his saves are in the game's binary form).

Everything that reads a save (Fleet, the truck debug, the profile carry-over) needs ``uset g_save_format "2"``: the
game then writes plain text SII (still wrapped in ScsC). The app sets it in the root config.cfg - and in a profile's
own config.cfg when that one has the variable - ONLY while ATS is closed (the game rewrites config.cfg on exit), with
a backup next to it. The next save the game writes (F6 / an autosave / exit) is readable.
"""
from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

from .quiet_game import read_values, set_value

VAR, TEXT = "g_save_format", "2"


def configs(ats_dir: Path) -> list[Path]:
    root = Path(ats_dir) / "config.cfg"
    out = [root] if root.is_file() else []
    for d in ("profiles", "steam_profiles"):
        for p in Path(ats_dir).glob(f"{d}/*/config.cfg"):
            try:
                if VAR in p.read_text(encoding="utf-8", errors="replace"):
                    out.append(p)                       # a profile that sets its own value wins over the root
            except OSError:
                continue
    return out


def current(ats_dir: Path) -> str | None:
    """The value the game will use (a profile's own one first), None when not set (the game's default: binary)."""
    vals = [read_values(p.read_text(encoding="utf-8", errors="replace")).get(VAR) for p in configs(ats_dir)]
    vals = [v for v in vals if v is not None]
    return vals[-1] if vals else None


def ensure_text(ats_dir: Path) -> list[str]:
    """Set g_save_format "2" wherever it is not; the caller checks that ATS is closed. Returns the files changed."""
    changed = []
    for p in configs(ats_dir) or [Path(ats_dir) / "config.cfg"]:
        try:
            text = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""
        except OSError:
            continue
        if read_values(text).get(VAR) == TEXT:
            continue
        if p.is_file():
            shutil.copy2(p, p.with_name(p.name + ".bak-tl-" + datetime.now().strftime("%Y%m%d-%H%M%S")))
        p.write_text(set_value(text, VAR, TEXT), encoding="utf-8")
        changed.append(str(p))
    return changed
