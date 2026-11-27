"""0.74.25.49: updates for the compiled build (Nuitka - the source hidden, the maintainer 2026-10-31).

The source install updates by copying the new .py files over the app. A compiled build is one folder of native code
(``ade_launcher.dist``: the EXE, its DLLs, the data) that cannot be patched in place while it runs, so:

* the publisher (tools/deploy/publish_test.py --compiled <dist>) puts ``compiled.zip`` next to ``app.zip`` - the dist
  WITHOUT companion/assets (507 MB of sounds / images that rarely change) plus ``tl_version.txt`` - and the assets as
  ``assets/assets-<hash>.zip`` once per change; latest.json names both with their SHA-256;
* the app (updater.install) downloads, verifies and unpacks the new dist next to the running one (``<dist>.new``),
  fetching the assets only when their hash differs from the one in its own ``companion/assets/.tl_assets``;
* a small script waits for the app to exit, moves the running dist aside, moves the new one in (the old assets folder
  comes along when the new dist has none), starts the new EXE and deletes the old folder; if a move fails, the old
  dist goes back and is started.

The data folder (%LOCALAPPDATA%\\ATSDriverExpenses) lives outside the dist and is never touched.
"""
from __future__ import annotations

import hashlib
import io
import shutil
import sys
import zipfile
from pathlib import Path

ASSETS_MARK = ".tl_assets"           # in companion/assets: the hash of the assets this dist carries
VERSION_FILE = "tl_version.txt"      # next to the EXE: the published version (the compiled ade.py has the base one)


def is_compiled() -> bool:
    """A Nuitka build: frozen (companion/ade_launcher.py sets it) but not PyInstaller (which has _MEIPASS)."""
    return bool(getattr(sys, "frozen", False)) and not getattr(sys, "_MEIPASS", None)


def dist_root() -> Path:
    return Path(sys.executable).resolve().parent


UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"


# 2026-11-05 (the maintainer: "TruckerLifeBase.exe must be TruckerLife.exe - Base was an idea that did not happen"): the EXE's
# name, then the old one. An update starts whichever the new folder holds (an app on the old name updating to the new
# one), and the renamed app moves the shortcuts and the Apps entry's icon over at its first start.
EXE_NAMES = ("TruckerLife.exe", "TruckerLifeBase.exe")


def main_exe(folder: Path, fallback: str) -> str:
    """The app's EXE in a (staged) folder: the current name, else the old one, else fallback (this process's)."""
    for name in EXE_NAMES:
        if (Path(folder) / name).is_file():
            return name
    return fallback


def retarget_shortcuts(dist: Path, exe: str) -> int:
    """The installer's shortcuts (desktop, Start menu) that start another of our EXE names in this folder -> this EXE,
    with its icon. Returns how many changed."""
    import os
    import subprocess
    dist = Path(dist)
    olds = [str(dist / n) for n in EXE_NAMES if n != exe]
    dst = str(dist / exe)
    dirs = [Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs", Path.home() / "Desktop",
            Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Desktop"]
    links = [p for d in dirs if d.is_dir() for p in d.glob("*Trucker Life*.lnk")]
    if not links or not olds:
        return 0
    q = lambda v: "'" + str(v).replace("'", "''") + "'"                  # noqa: E731
    script = (f"$w=New-Object -ComObject WScript.Shell;$n=0;$o=@({','.join(q(o) for o in olds)});"
              f"foreach($p in @({','.join(q(p) for p in links)})){{$s=$w.CreateShortcut($p);"
              f"if($o -icontains $s.TargetPath){{$s.TargetPath={q(dst)};$s.IconLocation={q(dst + ',0')};"
              f"$s.Save();$n++}}}};$n")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                           text=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return int((r.stdout or "0").strip().splitlines()[-1]) if r.returncode == 0 and r.stdout.strip() else 0
    except (OSError, subprocess.SubprocessError, ValueError):
        return 0


def sync_apps_version(dist: Path, version: str, winreg=None, exe: str | None = None) -> bool:
    """2026-11-05 (the maintainer saw 0.74.25.72 in Windows > Apps on .90): an update swaps the folder but the installer's
    entry keeps its old DisplayVersion. At start, the per-user entry whose InstallLocation is this folder gets this
    version. Returns True when it changed. Only HKCU, only our own entry, only DisplayVersion."""
    if winreg is None:
        if sys.platform != "win32":
            return False
        import winreg
    want = Path(dist).resolve()
    changed = False
    try:
        root = winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
    except OSError:
        return False
    with root:
        i = 0
        while True:
            try:
                name = winreg.EnumKey(root, i)
            except OSError:
                break
            i += 1
            try:
                with winreg.OpenKey(root, name, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
                    loc = winreg.QueryValueEx(k, "InstallLocation")[0]
                    if not loc or Path(str(loc)).resolve() != want:
                        continue
                    try:
                        now = winreg.QueryValueEx(k, "DisplayVersion")[0]
                    except OSError:
                        now = None
                    if now != version:
                        winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, version)
                        changed = True
                    if exe:                                # 2026-11-05: the EXE's new name - the Apps list's icon
                        try:
                            icon = winreg.QueryValueEx(k, "DisplayIcon")[0]
                        except OSError:
                            icon = None
                        want_icon = str(Path(dist) / exe)
                        if icon and Path(str(icon).split(",")[0].strip('"')).name != exe:
                            winreg.SetValueEx(k, "DisplayIcon", 0, winreg.REG_SZ, want_icon)
                            changed = True
            except OSError:
                continue
    return changed


def local_assets_hash(dist: Path) -> str:
    try:
        return (Path(dist) / "companion" / "assets" / ASSETS_MARK).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def assets_hash(assets: Path) -> str:
    """The assets' content hash (file names and bytes, sorted) - the publisher's side."""
    h = hashlib.sha256()
    for f in sorted(p for p in Path(assets).rglob("*") if p.is_file() and p.name != ASSETS_MARK):
        h.update(f.relative_to(assets).as_posix().encode("utf-8") + b"\0")
        with open(f, "rb") as fh:
            for block in iter(lambda: fh.read(1 << 20), b""):
                h.update(block)
    return h.hexdigest()[:16]


def verify(data: bytes, sha256: str | None) -> None:
    if not sha256 or hashlib.sha256(data).hexdigest() != sha256:
        raise RuntimeError("The download did not verify (SHA-256); nothing was changed.")


def _extract(data: bytes, into: Path) -> int:
    n = 0
    root = into.resolve()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for name in z.namelist():
            if name.endswith("/"):
                continue
            dst = (into / name).resolve()
            if root not in dst.parents:                # no path tricks out of the folder
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(z.read(name))
            n += 1
    return n


def stage(dist: Path, compiled: bytes, assets: bytes | None = None) -> tuple[Path, int]:
    """The new dist unpacked next to the running one (``<dist>.new``); with ``assets``, its own assets too.
    Returns (the staging folder, files written)."""
    dist = Path(dist)
    new = dist.with_name(dist.name + ".new")
    if new.exists():
        shutil.rmtree(new)
    new.mkdir(parents=True)
    n = _extract(compiled, new)
    if assets is not None:
        n += _extract(assets, new / "companion" / "assets")
    return new, n


def swap_script(dist: Path, new: Path, exe: str, pid: int) -> str:
    """The .cmd that swaps the folders once this process (pid) has gone, then starts the new EXE.
    SEC-06: written as UTF-8 and switched to code page 65001 first (a user name like "Ștefan" is in every path); a "%"
    in a path is doubled, else cmd expands it even inside quotes."""
    q = lambda p: str(p).replace("%", "%%")     # noqa: E731 - a path as a batch file reads it
    dist, new = Path(dist), Path(new)
    old = dist.with_name(dist.name + ".old")
    dist, new, old, exe = q(dist), q(new), q(old), q(exe)
    return "\r\n".join((
        "@echo off",
        "chcp 65001>nul",
        "rem Trucker Life: the compiled update - waits for the app to close, swaps its folder, starts it again.",
        f"rem app pid {pid}",
        f'if not exist "{new}\\{exe}" goto fail',
        f'if exist "{old}" rmdir /s /q "{old}"',
        # 0.74.25.88: no tasklist | find wait - a detached cmd gave find.exe its own console, where it hung for ever
        # (the maintainer: "se inchide si ramane cu un cmd deschis"). The folder cannot move while the app still runs from it,
        # so the move itself is the wait: retried every second, up to 2 minutes.
        "set /a tries=0",
        ":wait",
        f'move "{dist}" "{old}" >nul 2>nul && goto moved',
        "set /a tries+=1",
        "if %tries% GEQ 120 goto fail",
        '"%SystemRoot%\\System32\\ping.exe" -n 2 127.0.0.1 >nul',
        "goto wait",
        ":moved",
        f'if not exist "{new}\\companion" mkdir "{new}\\companion"',
        f'if not exist "{new}\\companion\\assets" if exist "{old}\\companion\\assets" '
        f'move "{old}\\companion\\assets" "{new}\\companion\\assets" >nul',
        f'move "{new}" "{dist}" >nul || goto back',
        f'if exist "{dist}\\{exe}" start "" "{dist}\\{exe}"',
        f'rmdir /s /q "{old}"',
        "exit /b 0",
        ":back",
        f'if not exist "{old}\\companion\\assets" if exist "{new}\\companion\\assets" '
        f'move "{new}\\companion\\assets" "{old}\\companion\\assets" >nul',
        f'move "{old}" "{dist}" >nul',
        ":fail",
        f'if exist "{dist}\\{exe}" start "" "{dist}\\{exe}"',
        "exit /b 1",
        ""))


def write_swap(data_dir: Path, dist: Path, new: Path, exe: str, pid: int) -> Path:
    p = Path(data_dir) / "compiled_update.cmd"
    p.write_bytes(swap_script(dist, new, exe, pid).encode("utf-8"))      # SEC-06: no BOM (cmd would read it)
    return p
