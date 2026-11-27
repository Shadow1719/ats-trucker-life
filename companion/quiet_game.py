"""0.50: Quiet game - switch off the game's pop-ups that no key closes (F3 / F1 style toggles stay as they are).

Each pop-up is one undocumented console variable (ATS 1.60). The app writes it into the profiles'
config.cfg ONLY while ATS is closed (the game rewrites that file when it exits), keeps the value the player had before
the first change, and puts it back when the switch goes off or on Restore defaults. The green hint box at the bottom
is handled best by the Workshop mod "Remove Pop-Up Hints" (3385549831); g_hint here is the same idea from the config.
"""
from __future__ import annotations

import re
import shutil
from datetime import datetime
from pathlib import Path

# key: (console variable, value that silences it, i18n label key). Off by default: nothing changes until ticked.
POPUPS = {
    "tutorial": ("g_show_tutorial_hints", "0", "qg_tutorial"),
    "hints": ("g_hint", "0", "qg_hints"),
    "heavy": ("g_heavy_cargo_popup", "0", "qg_heavy"),
    "speed": ("g_hud_speed_warning", "0", "qg_speed"),
    "lane": ("g_lane_message", "0", "qg_lane"),
    "notifications": ("g_hud_notifications_keep_hidden", "1", "qg_notif"),
}
LINE = re.compile(r'^\s*uset\s+(\S+)\s+"([^"]*)"', re.M)


def profile_configs(ats_dir: Path) -> list[Path]:
    return sorted(p for d in ("profiles", "steam_profiles") for p in Path(ats_dir).glob(f"{d}/*/config.cfg"))


def read_values(text: str) -> dict[str, str]:
    return {m.group(1): m.group(2) for m in LINE.finditer(text)}


def set_value(text: str, var: str, value: str | None) -> str:
    """Set (or with None remove) one uset line, keeping everything else as it was."""
    pat = re.compile(rf'^(\s*uset\s+{re.escape(var)}\s+)"[^"]*"[^\n]*$', re.M)
    if value is None:
        return pat.sub("", text).replace("\n\n\n", "\n\n")
    if pat.search(text):
        return pat.sub(lambda m: f'{m.group(1)}"{value}"', text)
    return text.rstrip("\n") + f'\nuset {var} "{value}"\n'


def wanted(switches: dict, originals: dict) -> dict[str, str | None]:
    """The value each variable should have: the quiet one when ticked, else the player's own (None = not set)."""
    out = {}
    for key, (var, quiet, _label) in POPUPS.items():
        out[var] = quiet if switches.get(key) else originals.get(var, "__keep__")
    return {v: x for v, x in out.items() if x != "__keep__"}


# 0.74.23.39 (the maintainer 2026-10-30: "g_cam_window_block - I want it to stop you putting your head out of the window when
# it is closed. That's all."): a hidden camera variable of the game (no menu entry in 1.61, off = "0.0" by default),
# kept per profile in config_local.cfg - written like the pop-ups, only while ATS is closed.
WINDOW_BLOCK = "g_cam_window_block"


def local_configs(ats_dir: Path) -> list[Path]:
    return sorted(p for d in ("profiles", "steam_profiles") for p in Path(ats_dir).glob(f"{d}/*/config_local.cfg"))


def apply_window_block(ats_dir: Path, on: bool, backup_dir: Path | None = None) -> list[str]:
    """Closed windows stop the head on a shoulder check (on) or not (the game's default). Returns the changed profiles.
    The caller checks that ATS is NOT running."""
    value = "1.0" if on else "0.0"
    changed = []
    for cfg in local_configs(ats_dir):
        try:
            text = cfg.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if read_values(text).get(WINDOW_BLOCK) == value:
            continue
        if backup_dir is not None:
            Path(backup_dir).mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            shutil.copy2(cfg, Path(backup_dir) / f"{cfg.parent.name}_config_local_{stamp}.cfg")
        tmp = cfg.with_suffix(".tmp")
        tmp.write_text(set_value(text, WINDOW_BLOCK, value), encoding="utf-8")
        tmp.replace(cfg)
        changed.append(cfg.parent.name)
    return changed


def apply(ats_dir: Path, switches: dict, originals: dict, backup_dir: Path | None = None) -> tuple[list[str], dict]:
    """Write the config files. Returns (changed file names, originals updated with values seen before our first
    change). The caller checks that ATS is NOT running."""
    changed = []
    originals = dict(originals)
    for cfg in profile_configs(ats_dir):
        try:
            text = cfg.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        have = read_values(text)
        per = originals.setdefault(cfg.parent.name, {})
        for key, (var, _q, _l) in POPUPS.items():
            if switches.get(key) and var not in per:
                per[var] = have.get(var)                    # None: the player never had it in the file
        new = text
        for var, value in wanted(switches, per).items():
            if have.get(var) != value:
                new = set_value(new, var, value)
        if new != text:
            if backup_dir is not None:
                Path(backup_dir).mkdir(parents=True, exist_ok=True)
                stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                shutil.copy2(cfg, Path(backup_dir) / f"{cfg.parent.name}_config_{stamp}.cfg")
            tmp = cfg.with_suffix(".tmp")
            tmp.write_text(new, encoding="utf-8")
            tmp.replace(cfg)
            changed.append(cfg.parent.name)
        # a variable that is back to the player's own value no longer needs remembering
        for key, (var, _q, _l) in POPUPS.items():
            if not switches.get(key):
                per.pop(var, None)
    return changed, {k: v for k, v in originals.items() if v}
