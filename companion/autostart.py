"""Where the app is launched from, and the "Start with ATS" switch.

Trucker Life Core (0.4.5+) starts the program named in ``<probe folder>/autostart.txt``
when ATS activates the plugin, unless the app's mutex
``Local\\ATSDriverExpensesCompanion`` already exists. The probe folder is found
without a running game: from the probe log path the game reported earlier
(``bank.log``), from the last folder that worked, or from the Steam libraries.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ATS_FOLDER = "American Truck Simulator"
ATS_APPID = "270880"
# 0.74.24: Trucker Life Core (core_names.py); the old Trucker Life Core folder is still found until the app has moved it
PROBE_REL = Path("bin") / "win_x64" / "plugins" / "spfPlugins" / "TruckerLifeCore"
LEGACY_REL = Path("bin") / "win_x64" / "plugins" / "spfPlugins" / "SPFProbe"


def game_running() -> bool:
    import subprocess
    if sys.platform != "win32":
        return False
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq amtrucks.exe", "/NH"],
                             capture_output=True, text=True, timeout=10, creationflags=0x08000000).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return "amtrucks.exe" in out.lower()


def launch_game() -> str:
    """Start ATS through Steam (so the SPF plugin, overlay and cloud all load normally).
    Returns 'running' if it is already up, 'started' on success, or 'nosteam' if Steam could not be asked."""
    import os
    if game_running():
        return "running"
    try:
        os.startfile(f"steam://rungameid/{ATS_APPID}")  # noqa: S606 - a Steam run URL, no user input
        return "started"
    except OSError:
        return "nosteam"


def app_root() -> Path:
    """Folder holding run.bat (source) or the EXE (frozen)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def launch_target() -> Path:
    return Path(sys.executable).resolve() if getattr(sys, "frozen", False) else app_root() / "run.bat"


# 0.40.1: the app must not start inside the game's Steam job. Trucker Life Core starts start_outside_game.bat, which asks
# Task Scheduler to run this on-demand task (no trigger, runs only when asked, as the logged-on user).
TASK = "ATS Trucker Life"


def _ps(script: str) -> bool:
    import subprocess
    try:
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                           text=True, timeout=60, creationflags=0x08000000)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def task_exists() -> bool:
    return sys.platform == "win32" and _ps(f"if (Get-ScheduledTask -TaskName '{TASK}' -ErrorAction SilentlyContinue) {{ exit 0 }} else {{ exit 1 }}")


def ensure_task(run_bat: Path | None = None) -> bool:
    """(Re)register the on-demand task that starts run.bat. True when it exists afterwards."""
    if sys.platform != "win32" or getattr(sys, "frozen", False):
        return False
    bat = str(run_bat or launch_target()).replace("'", "''")
    folder = str(Path(bat).parent).replace("'", "''")
    return _ps("$a = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument ('/c \"\"' + '" + bat + "' + '\"\"') "
               f"-WorkingDirectory '{folder}'; "
               "$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries "
               "-ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew; "
               f"Register-ScheduledTask -TaskName '{TASK}' -Action $a -Settings $s "
               "-Description 'Starts ATS Trucker Life outside the game (asked by Trucker Life Core when ATS loads)' -Force | Out-Null")


def _base_exe() -> Path | None:
    """0.74.26: the dev app started by Base's Dev addon - Base's EXE (it hands over to dev while the addon is on)."""
    import os
    exe = os.environ.get("TL_BASE_EXE")
    return Path(exe) if exe and Path(exe).is_file() else None


def probe_target() -> Path:
    """What autostart.txt names: the Task Scheduler launcher for a source install, else the EXE / run.bat; Base's EXE
    for the dev app of the Dev addon."""
    if _base_exe() is not None:
        return _base_exe()
    if not getattr(sys, "frozen", False) and (app_root() / "start_outside_game.bat").is_file():
        return app_root() / "start_outside_game.bat"
    return launch_target()


def _steam_libraries() -> list[Path]:
    roots: list[Path] = []
    if sys.platform == "win32":
        try:
            import winreg
            for hive, key, name in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                                    (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath")):
                try:
                    with winreg.OpenKey(hive, key) as k:
                        roots.append(Path(winreg.QueryValueEx(k, name)[0]))
                except OSError:
                    pass
        except ImportError:
            pass
    libs: list[Path] = []
    for root in roots:
        libs.append(root)
        vdf = root / "steamapps" / "libraryfolders.vdf"
        try:
            text = vdf.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        libs += [Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', text)]
    return libs


def find_ats_dir(fallback: Path | None = None) -> Path | None:
    """The ATS install folder from the Steam libraries (first one holding base.scs)."""
    for lib in _steam_libraries():
        d = lib / "steamapps" / "common" / ATS_FOLDER
        if (d / "base.scs").is_file():
            return d
    for drive in "CDEFG":
        d = Path(f"{drive}:/SteamLibrary/steamapps/common") / ATS_FOLDER
        if (d / "base.scs").is_file():
            return d
    return fallback


def probe_dir_candidates(bank_log: str | None = None, remembered: str | None = None) -> list[Path]:
    out: list[Path] = []
    if bank_log:
        out.append(Path(bank_log).parent)
    if remembered:
        r = Path(remembered)
        out += [r.parent / "TruckerLifeCore", r] if r.name == "SPFProbe" else [r]
    for lib in _steam_libraries():
        out += [lib / "steamapps" / "common" / ATS_FOLDER / PROBE_REL, lib / "steamapps" / "common" / ATS_FOLDER / LEGACY_REL]
    for drive in "CDEFG":
        base = Path(f"{drive}:/SteamLibrary/steamapps/common") / ATS_FOLDER
        out += [base / PROBE_REL, base / LEGACY_REL]
    return out


def find_probe_dir(bank_log: str | None = None, remembered: str | None = None) -> Path | None:
    """First candidate that holds an installed core DLL (TruckerLifeCore.dll, or SPFProbe.dll before the move)."""
    seen = set()
    for d in probe_dir_candidates(bank_log, remembered):
        key = str(d).lower()
        if key in seen:
            continue
        seen.add(key)
        if (d / "TruckerLifeCore.dll").is_file() or (d / "SPFProbe.dll").is_file():
            return d
    return None


def set_autostart(probe_dir: Path, enabled: bool, target: Path | None = None) -> Path:
    f = Path(probe_dir) / "autostart.txt"
    if enabled:
        if target is None and _base_exe() is None and probe_target() != launch_target() and not ensure_task():
            target = launch_target()                       # no task possible: the old direct start
        f.write_text(str(target or probe_target()), encoding="utf-8")
    elif f.exists():
        f.unlink()
    return f


def refresh_autostart(probe_dir: Path | None) -> bool:
    """Autostart on, but pointing at another program (e.g. the EXE before the rename): point it here."""
    if not autostart_enabled(probe_dir):
        return False
    f = Path(probe_dir) / "autostart.txt"
    try:
        current = f.read_text(encoding="utf-8").strip()
    except OSError:
        return False
    if _base_exe() is not None:                  # 0.74.26: the Dev addon - ATS starts Base, Base starts dev
        if current == str(_base_exe()):
            return False
        f.write_text(str(_base_exe()), encoding="utf-8")
        return True
    if not getattr(sys, "frozen", False):
        # 0.40.1: source install, autostart on -> start through Task Scheduler (outside the game's Steam job)
        launcher = probe_target()
        if current == str(launch_target()) and launcher != launch_target() and ensure_task():
            f.write_text(str(launcher), encoding="utf-8")
            return True
        if current == str(launcher) and not task_exists():
            ensure_task()                    # the task was deleted: put it back
        return False                         # anything else is the user's own choice
    target = str(launch_target())
    if current == target:
        return False
    f.write_text(target, encoding="utf-8")
    return True


def autostart_enabled(probe_dir: Path | None) -> bool:
    return bool(probe_dir) and (Path(probe_dir) / "autostart.txt").is_file()
