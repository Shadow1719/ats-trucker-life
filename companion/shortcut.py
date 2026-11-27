"""Desktop shortcut "ATS Trucker Life.lnk" (Settings > General).

Created through the WScript.Shell COM object via PowerShell, so no extra
Python package is needed. Target: the EXE when frozen, otherwise run.bat
(minimized, WindowStyle 7, so its console does not flash).
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from .autostart import app_root, launch_target

NAME = "ATS Trucker Life.lnk"
OLD_NAMES = ("ATS Driver Expenses.lnk",)


def _ps(script: str) -> str:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                       capture_output=True, text=True, timeout=30, creationflags=flags)
    if r.returncode != 0:
        raise OSError((r.stderr or r.stdout).strip() or f"powershell exit {r.returncode}")
    return r.stdout.strip()


def _q(value) -> str:
    return "'" + str(value).replace("'", "''") + "'"


_DESKTOP: list = []                                # 0.74.25.35: asked once - it was a PowerShell start every 10 s


def desktop_dir() -> Path:
    if _DESKTOP:
        return _DESKTOP[0]
    d = Path.home() / "Desktop"
    if sys.platform == "win32":
        try:
            d = Path(_ps("[Environment]::GetFolderPath('Desktop')"))
        except (OSError, subprocess.SubprocessError):
            return d                                   # not kept: asked again next time
    _DESKTOP.append(d)
    return d


def shortcut_path() -> Path:
    return desktop_dir() / NAME


def exists() -> bool:
    return shortcut_path().is_file()


def create() -> Path:
    path, target = shortcut_path(), launch_target()
    if getattr(sys, "frozen", False):
        icon = f"{target},0"                      # the EXE carries the icon
    else:
        icon = str(app_root() / "companion" / "assets" / "icon.ico")
    _ps(f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut({_q(path)});"
        f"$s.TargetPath={_q(target)};$s.WorkingDirectory={_q(app_root())};"
        f"$s.IconLocation={_q(icon)};$s.WindowStyle=7;$s.Description='ATS Trucker Life';$s.Save()")
    return path


def migrate() -> bool:
    """The app was renamed: an old desktop shortcut becomes the new one (same target). True if replaced."""
    old = [desktop_dir() / n for n in OLD_NAMES if (desktop_dir() / n).is_file()]
    if not old:
        return False
    if not exists():
        create()
    for p in old:
        p.unlink(missing_ok=True)
    return True


def remove() -> None:
    p = shortcut_path()
    if p.is_file():
        p.unlink()
