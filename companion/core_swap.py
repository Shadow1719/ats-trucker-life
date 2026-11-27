"""0.74.26 (docs/MODULAR_BASE.md "Base next to dev on the same PC"): the game holds ONE Trucker Life Core. Whichever app
starts puts its own core in - only while ATS is closed (the game holds the DLL); the core it replaces is kept outside
the game (plugin-backup, one slot per app: TruckerLifeCore.<owner>.dll) and comes back when that app starts again.
core_owner.json next to the DLL says whose core is in; a core without it is the dev app's (it was there first).
autostart.txt (which program the core starts with ATS) goes with its core: kept and given back the same way.

Base ships its core inside the app (companion/core/TruckerLifeCore.dll, the -DTL_BASE build). The dev app keeps its
core up to date itself (its updates install it), so it takes its kept one back first; the copy in the Dev addon's
package (the full core) is used only when none was kept - and it never replaces a dev core already in the game."""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Callable

from .core_names import CORE_DLL

OWNER_FILE = "core_owner.json"
AUTOSTART = "autostart.txt"
SHIPPED = Path(__file__).resolve().parent / "core" / CORE_DLL       # Base: the core inside the app


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def slot(owner: str, backup: Path | None = None) -> Path:
    if backup is None:
        from .plugin_housekeeping import backup_dir
        backup = backup_dir()
    return Path(backup) / f"{Path(CORE_DLL).stem}.{owner}.dll"


def slot_autostart(owner: str, backup: Path | None = None) -> Path:
    return slot(owner, backup).with_suffix(".autostart.txt")


def slot_record(owner: str, backup: Path | None = None) -> Path:
    return slot(owner, backup).with_suffix(".json")


def kept_ok(owner: str, backup: Path | None = None) -> bool:
    """SEC-13: the kept core is the file that was kept (its SHA-256 recorded by _keep); one changed since is never put
    back into the game. 2026-11-03 (found on a source checkout): a core kept by a build from before the record (no record
    file at all - Base 0.74.25 .. .64) still goes back, once: refusing it left the game with no core and the start
    with ATS pointing at the uninstalled app. A record that exists and does not match is refused, as before."""
    kept = slot(owner, backup)
    rec = slot_record(owner, backup)
    if kept.is_file() and not rec.exists():
        return True                                   # legacy keep (no record ever written)
    try:
        want = json.loads(rec.read_text(encoding="utf-8")).get("sha256")
        return bool(want) and kept.is_file() and sha256(kept) == want
    except (OSError, ValueError, AttributeError):
        return False


def _keep(folder: Path, who: str, backup: Path | None) -> Path:
    keep = slot(who, backup)
    keep.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(folder / CORE_DLL, keep)
    slot_record(who, backup).write_text(json.dumps({"sha256": sha256(keep)}), encoding="utf-8")
    auto, kept = folder / AUTOSTART, slot_autostart(who, backup)
    if auto.is_file():
        shutil.copyfile(auto, kept)
    elif kept.is_file():
        kept.unlink()
    return keep


def _give_back_autostart(folder: Path, owner: str, backup: Path | None) -> None:
    kept = slot_autostart(owner, backup)
    if kept.is_file():
        shutil.copyfile(kept, folder / AUTOSTART)


def read_owner(folder: Path) -> dict:
    try:
        d = json.loads((Path(folder) / OWNER_FILE).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _put(src: Path, folder: Path, owner: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    cur = folder / CORE_DLL
    tmp = cur.with_suffix(".new")
    shutil.copyfile(src, tmp)
    tmp.replace(cur)
    (folder / OWNER_FILE).write_text(json.dumps({"owner": owner, "sha256": sha256(cur)}), encoding="utf-8")


def ensure(folder: Path, owner: str, own: Path | None, ats_running: Callable[[], bool] = lambda: False,
           log: Callable[[str], None] = lambda m: None, backup: Path | None = None, kept_first: bool = False) -> str | None:
    """Our core into the game's core folder (owner "base" / "dev"; own = the DLL this app ships). kept_first (dev):
    the core kept when the other app took over wins over own, and a core of ours already in is never replaced.
    Returns what was done, None when nothing had to change (or ATS runs - asked again later)."""
    folder = Path(folder)
    cur = folder / CORE_DLL
    own = Path(own) if own is not None and Path(own).is_file() else None
    who = read_owner(folder).get("owner") or ("dev" if cur.is_file() else None)
    if who == owner and (own is None or kept_first or (cur.is_file() and sha256(cur) == sha256(own))):
        return None
    if who != owner:
        kept = slot(owner, backup)
        good = kept.is_file() and kept_ok(owner, backup)
        if kept.is_file() and not good:
            log(f"Core: the kept {owner} core ({kept.name}) does not match what was kept - not used")
        src = kept if (kept_first or own is None) and good else own
        if src is None or not src.is_file():
            return None                                  # nothing of ours to put in: what is there stays
    else:
        src = own                                        # ours, an older build of it
    if ats_running():
        return None
    if who and who != owner and cur.is_file():
        keep = _keep(folder, who, backup)
        log(f"Core: the {who} app's core kept outside the game ({keep.name})")
    _put(src, folder, owner)
    if who != owner:
        _give_back_autostart(folder, owner, backup)
    what = f"Core: the {owner} app's core in the game" + ("" if who in (None, owner) else f" (was the {who} app's)")
    log(what)
    return what


def release(folder: Path, owner: str, ats_running: Callable[[], bool] = lambda: False,
            log: Callable[[str], None] = lambda m: None, backup: Path | None = None) -> str | None:
    """Uninstalling one app: when ITS core is in the game, the other app's kept core goes back in; with none kept, our
    core and its mark leave the game. Another app's core is never touched. None = nothing done (or ATS runs)."""
    folder = Path(folder)
    mark = read_owner(folder)
    if mark.get("owner") != owner or ats_running():
        return None
    other = next((o for o in ("dev", "base") if o != owner and kept_ok(o, backup)), None)    # SEC-13
    if other:
        _put(slot(other, backup), folder, other)
        _give_back_autostart(folder, other, backup)
        what = f"Core: the {other} app's core back in the game"
    else:
        for f in (folder / CORE_DLL, folder / OWNER_FILE):
            if f.is_file():
                f.unlink()
        for o in ("dev", "base"):                    # the start with ATS never left on the uninstalled app
            if o != owner and slot_autostart(o, backup).is_file():
                _give_back_autostart(folder, o, backup)
                break
        what = f"Core: the {owner} app's core out of the game"
    log(what)
    return what
