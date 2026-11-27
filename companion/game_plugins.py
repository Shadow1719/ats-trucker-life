"""Our files in the game folder, on/off (0.73.85) - so ATS can be tested without the app without deleting by hand.

OFF moves what we install into <ATS>/bin/win_x64/plugins (spf-framework.dll, spfAssets/, spfPlugins/ = Trucker Life Core +
MotionCab) to <ATS>/bin/win_x64/trucker_life_off/, outside plugins/ so neither the game nor SPF scans it. ON moves
them back. Nothing is deleted; other plugins (ZeeMods audio, ...) are never touched. ATS must be closed.
Fail closed: if a target already exists on the other side, nothing is moved and the reason is returned.
"""
from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path

OURS = ("spf-framework.dll", "spfAssets", "spfPlugins")
PARK = "trucker_life_off"
MANIFEST = "moved.json"


class GamePluginsError(Exception):
    pass


def plugins_dir(ats_dir: Path | None = None, probe_dir: str | None = None) -> Path | None:
    """<ATS>/bin/win_x64/plugins, from the ATS install or from a remembered probe folder."""
    if ats_dir is None:
        from .autostart import find_ats_dir
        ats_dir = find_ats_dir()
    if ats_dir and (Path(ats_dir) / "bin" / "win_x64" / "plugins").is_dir():
        return Path(ats_dir) / "bin" / "win_x64" / "plugins"
    if probe_dir:                                    # .../plugins/spfPlugins/TruckerLifeCore
        p = Path(probe_dir).parents[1]
        if p.name == "plugins" and p.is_dir():
            return p
    return None


def park_dir(plugins: Path) -> Path:
    return Path(plugins).parent / PARK


def state(plugins: Path) -> str:
    """'on' (in plugins/), 'off' (parked), 'mixed', or 'absent' (never installed)."""
    plugins = Path(plugins)
    here = [n for n in OURS if (plugins / n).exists()]
    parked = [n for n in OURS if (park_dir(plugins) / n).exists()]
    if here and not parked:
        return "on"
    if parked and not here:
        return "off"
    if here and parked:
        return "mixed"
    return "absent"


def _move_all(src: Path, dst: Path, names: list[str]) -> list[str]:
    clash = [n for n in names if (dst / n).exists()]
    if clash:
        raise GamePluginsError(f"Already present in {dst}: {', '.join(clash)} - nothing moved.")
    dst.mkdir(parents=True, exist_ok=True)
    done = []
    try:
        for n in names:
            shutil.move(str(src / n), str(dst / n))
            done.append(n)
    except OSError as exc:                            # roll back what moved, so it is never half on / half off
        for n in reversed(done):
            try:
                shutil.move(str(dst / n), str(src / n))
            except OSError:
                pass
        raise GamePluginsError(f"Move failed ({exc}); rolled back.") from exc
    return done


def disable(plugins: Path) -> list[str]:
    """Park our files. Returns what moved ([] if already off)."""
    plugins = Path(plugins)
    names = [n for n in OURS if (plugins / n).exists()]
    if not names:
        return []
    park = park_dir(plugins)
    moved = _move_all(plugins, park, names)
    (park / MANIFEST).write_text(json.dumps({"moved": moved, "at": datetime.now().isoformat(timespec="seconds")},
                                            indent=1), encoding="utf-8")
    return moved


def enable(plugins: Path) -> list[str]:
    """Put our files back. Returns what moved ([] if already on)."""
    plugins = Path(plugins)
    park = park_dir(plugins)
    names = [n for n in OURS if (park / n).exists()]
    if not names:
        return []
    moved = _move_all(park, plugins, names)
    try:
        (park / MANIFEST).unlink(missing_ok=True)
        park.rmdir()                                  # only if now empty
    except OSError:
        pass
    return moved
