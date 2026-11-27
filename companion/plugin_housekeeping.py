"""0.73.78: a clean plugin folder (the maintainer: "the probe must be packaged nicely; right now it's a mess in x64; we must
look professional").

Our folder in the game is ``<game>/bin/win_x64/plugins/spfPlugins/TruckerLifeCore`` (SPFProbe up to 0.74.23) and should
hold only: TruckerLifeCore.dll · autostart.txt · config/ · logs/ · components.json
Nothing else: no backups next to the DLL, no stray log at the root. Every file we replace is kept in ONE place
outside the game, ``%LOCALAPPDATA%/ATS-Trucker-Life/plugin-backup``, so SPF can never load an old copy and the game
folder stays tidy. We only ever touch our own files; SPF, MotionCab and other plugins are never moved or deleted."""
from __future__ import annotations

import os
import shutil
from datetime import datetime
from pathlib import Path

MARK = "trucker_life_components.json"          # the old place: loose at the plugins root
MARK_NEW = "components.json"                    # the new place: inside our own core folder


def backup_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    d = Path(base) / "ATS-Trucker-Life" / "plugin-backup"
    d.mkdir(parents=True, exist_ok=True)
    return d


def stash(path: Path, stamp: str | None = None) -> Path | None:
    """Keep the current file as a backup OUTSIDE the game folder; return where it went (None if there was nothing)."""
    path = Path(path)
    if not path.is_file():
        return None
    stamp = stamp or datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = backup_dir() / f"{path.name}.bak-{stamp}"
    shutil.copy2(path, dest)
    return dest


def probe_folder(plugins_dir: Path) -> Path:
    from .core_names import core_folder
    return core_folder(plugins_dir)


def migrate_core(plugins_dir: Path, ats_running=lambda: False, log=lambda m: None) -> list[str]:
    """0.74.24: an old spfPlugins/SPFProbe folder becomes spfPlugins/TruckerLifeCore - with ATS closed (the game holds
    the DLL). Keeps everything: the DLL (renamed), autostart.txt, components.json, config/settings.json (SPF's keys
    renamed from "SPFProbe.<group>" to "TruckerLifeCore.<group>") and logs/; SPF's on / off for the plugin follows in
    framework_settings.json. When both folders exist the new one wins and the old one is moved out of the game
    (backup), so SPF never loads two cores. Returns what was done."""
    import json
    from .core_names import CORE, CORE_DLL, LEGACY, LEGACY_DLL
    plugins = Path(plugins_dir)
    old, new = plugins / "spfPlugins" / LEGACY, plugins / "spfPlugins" / CORE
    done: list[str] = []
    if not old.is_dir() or ats_running():
        return done
    try:
        if not new.exists():
            old.rename(new)
            done.append(f"moved spfPlugins/{LEGACY} to spfPlugins/{CORE}")
        else:                                                   # both: keep the new, the old goes out of the game
            for f in ("autostart.txt", MARK_NEW, "config/settings.json"):
                if (old / f).is_file() and not (new / f).is_file():
                    (new / f).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(old / f, new / f)
            dest = backup_dir() / f"{LEGACY}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
            shutil.move(str(old), str(dest))
            done.append(f"the old spfPlugins/{LEGACY} moved out to {dest}")
        if (new / LEGACY_DLL).is_file():
            if (new / CORE_DLL).is_file():
                stash(new / LEGACY_DLL)
                (new / LEGACY_DLL).unlink()
            else:
                (new / LEGACY_DLL).rename(new / CORE_DLL)
            done.append(f"{LEGACY_DLL} -> {CORE_DLL}")
        cfg = new / "config" / "settings.json"
        if cfg.is_file():
            data = json.loads(cfg.read_text(encoding="utf-8"))
            kb = data.get("keybinds") or {}
            moved = {k: v for k, v in kb.items() if k.startswith(LEGACY + ".")}
            if moved:
                for k, v in moved.items():
                    kb.setdefault(CORE + k[len(LEGACY):], v)
                    del kb[k]
                stash(cfg)
                cfg.write_text(json.dumps(data, indent=4), encoding="utf-8")
                done.append(f"{len(moved)} key group(s) renamed for SPF")
        fw = plugins / "spfAssets" / "config" / "framework_settings.json"
        if fw.is_file():
            data = json.loads(fw.read_text(encoding="utf-8"))
            states = (data.get("settings") or {}).get("plugin_states")
            if isinstance(states, dict) and LEGACY in states:
                states.setdefault(CORE, states[LEGACY])
                del states[LEGACY]
                stash(fw)
                fw.write_text(json.dumps(data, indent=4), encoding="utf-8")
                done.append("SPF's on / off follows the new name")
    except (OSError, ValueError) as e:
        log(f"core rename: not finished ({e}) - tried again later")
    if done:
        log("core rename: " + "; ".join(done))
    return done


def tidy(plugins_dir: Path, log=lambda m: None) -> list[str]:
    """Move our leftovers out of the game folder and keep our folder clean. Returns what was done."""
    plugins = Path(plugins_dir)
    probe = probe_folder(plugins)
    done: list[str] = []
    if not probe.is_dir():
        return done

    def move_out(f: Path):
        try:
            shutil.move(str(f), str(backup_dir() / f.name))
            done.append(f"moved out: {f.name}")
        except OSError as e:
            log(f"housekeeping: cannot move {f.name}: {e}")

    # 1. our backups left next to the DLLs (both our probe folder and the framework at the plugins root)
    for f in probe.glob("*.bak-*"):
        move_out(f)
    for f in probe.glob("*.bak"):
        move_out(f)
    for f in plugins.glob("spf-framework.dll.bak*"):          # created by our component installer before 0.73.78
        move_out(f)

    # 2. an old log at the probe root (probes before 0.8.70 wrote it there): its text goes to logs/ - never deleted
    #    (0.74.21: deleting it left the maintainer with an empty log and a diagnostic zip without it)
    from .core_names import CORE_LOG, LEGACY_LOG
    for name in (LEGACY_LOG, CORE_LOG):
        root_log = probe / name
        if not root_log.is_file():
            continue
        (probe / "logs").mkdir(exist_ok=True)
        try:
            with open(root_log, "rb") as src, open(probe / "logs" / name, "ab") as dst:
                shutil.copyfileobj(src, dst)
            root_log.unlink()
            done.append(f"moved the old {name} from the folder root into logs/")
        except OSError as e:
            log(f"housekeeping: the old log stays at the root for now: {e}")

    # 3. the components marker: from the plugins root into our own folder
    old = plugins / MARK
    new = probe / MARK_NEW
    if old.is_file() and not new.is_file():
        try:
            shutil.move(str(old), str(new))
            done.append(f"moved {MARK} into the probe folder as {MARK_NEW}")
        except OSError as e:
            log(f"housekeeping: cannot move the marker: {e}")
    elif old.is_file() and new.is_file():
        old.unlink(missing_ok=True)                           # the new one wins; drop the duplicate

    if done:
        log("housekeeping: " + "; ".join(done))
    return done
