"""0.74.2: what the installer runs after copying the files (tools/installer/TruckerLife.iss), with the app's own Python:

    runtime\\python.exe -m companion.install_setup install --dir <install folder> --channel test|stable [--nas <path>]
                                                           [--probe <TruckerLifeCore.dll>]
    runtime\\python.exe -m companion.install_setup uninstall --dir <install folder> [--game-files] [--data]

install: the update channel into the app's settings (only keys not set yet - an existing setup is not overwritten);
then a NEWER build than the one inside the installer is fetched from that channel and put over the app (the app's own
updater, so it is the same as every later update); the probe goes into the game (SPF and MotionCab follow at the
app's first start, from their authors' releases, as always). Never while ATS runs: the probe then waits for the app.
uninstall: optionally our files out of the game (only what install.json / the components mark say we put there) and
the app's data folder. Every step is written to <install folder>\\install.log; nothing here may stop the installer.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import time
from pathlib import Path


class Log:
    def __init__(self, folder: Path):
        self.f = Path(folder) / "install.log"

    def __call__(self, msg: str) -> None:
        line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
        print(line, flush=True)
        try:
            with self.f.open("a", encoding="utf-8") as h:
                h.write(line + "\n")
        except OSError:
            pass


def data_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "ATSDriverExpenses"


def app_version(app: Path) -> str:
    m = re.search(r'^VERSION = "([^"]+)"', (app / "companion" / "ade.py").read_text(encoding="utf-8"), re.M)
    return m.group(1) if m else "0"


def channel_settings(channel: str, nas: str | None, log) -> None:
    """The update channel - only where the player has not chosen one already."""
    f = data_dir() / "settings.json"
    try:
        st = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    except (OSError, ValueError):
        log("settings.json unreadable: left as it is")
        return
    want = {"update_channel": channel, "update_check": True}
    if channel == "test" and nas and "update_channel" not in st:    # the NAS only with the channel WE set
        want["update_nas_path"] = nas
    added = {k: v for k, v in want.items() if k not in st}
    if not added:
        log("update channel already set: kept")
        return
    st.update(added)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)
    log(f"settings: {added}")


def place_probe(probe: Path | None, log) -> Path | None:
    from .autostart import PROBE_REL, find_ats_dir, game_running
    ats = find_ats_dir()
    if ats is None:
        log("ATS not found in the Steam libraries: the probe is installed by the app once the game is found")
        return None
    pdir = ats / PROBE_REL
    if probe is None or not Path(probe).is_file():
        return pdir
    if game_running():
        log("ATS is running: the probe is not touched now (the app installs it after the game is closed)")
        return pdir
    pdir.mkdir(parents=True, exist_ok=True)
    from .plugin_housekeeping import migrate_core
    migrate_core(Path(pdir).parents[1], log=log)             # 0.74.24: an old SPFProbe folder becomes ours first
    cur = pdir / "TruckerLifeCore.dll"
    if cur.is_file():
        from .plugin_housekeeping import stash
        stash(cur)                                            # kept outside the game folder
    shutil.copyfile(probe, cur)
    log(f"probe -> {cur}")
    return pdir


def newer_build(app: Path, channel: str, nas: str | None, log) -> None:
    from . import updater
    local = (nas or updater.DEFAULT_NAS) if channel == "test" else None
    try:
        u = updater.Updater(app, data_dir(), app_version(app), local_dir=local)
        rel = u.latest()
    except Exception as e:  # noqa: BLE001 - offline / NAS not reachable: the build in the installer stays
        log(f"update check: not reachable ({type(e).__name__}: {e}) - installed the build inside the installer")
        return
    if not rel:
        log(f"update check: {app_version(app)} is the newest")
        return
    try:
        done = u.install(rel)
        log(f"update check: installed the newer {rel['version']} ({done['files']} files, probe: {done['probe']})")
    except Exception as e:  # noqa: BLE001
        log(f"update check: {rel['version']} found but not installed ({e}) - the app offers it at its start")


def install(a, log) -> int:
    root = Path(a.dir)
    app = root / "app"
    log(f"install into {root}, channel {a.channel}, build {app_version(app)}")
    channel_settings(a.channel, a.nas, log)
    place_probe(Path(a.probe) if a.probe else None, log)
    mark = root / "install.json"                      # first: the updater keeps its backups inside an installed copy
    mark.write_text(json.dumps({"version": app_version(app), "channel": a.channel,
                                "installed": time.strftime("%Y-%m-%d %H:%M")}, indent=1), encoding="utf-8")
    newer_build(app, a.channel, a.nas, log)
    info = json.loads(mark.read_text(encoding="utf-8"))
    info["version"] = app_version(app)                 # the newer build, if one came
    mark.write_text(json.dumps(info, indent=1), encoding="utf-8")
    log("done")
    return 0


def uninstall(a, log) -> int:
    if a.game_files:
        from .autostart import PROBE_REL, find_ats_dir, game_running
        ats = find_ats_dir()
        if ats is not None and not game_running():
            plugins = ats / PROBE_REL.parent.parent                    # bin/win_x64/plugins
            from .plugin_housekeeping import MARK_NEW
            from .spf_components import MARK
            mark = {}
            from .autostart import LEGACY_REL
            for f in (ats / PROBE_REL / MARK_NEW, ats / LEGACY_REL / MARK_NEW, plugins / MARK):       # what the app's component installer put there
                try:
                    mark = json.loads(f.read_text(encoding="utf-8"))
                    break
                except (OSError, ValueError):
                    continue
            (plugins / MARK).unlink(missing_ok=True)
            gone = []
            for p in [ats / PROBE_REL, ats / LEGACY_REL] + ([plugins / "spfPlugins" / "MotionCab"] if "motioncab" in mark else []):
                if p.exists():
                    shutil.rmtree(p, ignore_errors=True)
                    gone.append(p.name)
            if "spf" in mark:                                          # the framework only if WE put it there
                for p in (plugins / "spf-framework.dll", plugins / "spfAssets"):
                    if p.is_dir():
                        shutil.rmtree(p, ignore_errors=True)
                    elif p.exists():
                        p.unlink()
                    gone.append(p.name)
            log(f"game files removed: {gone or 'none'}")
        else:
            log("game files: ATS not found or running - left in place")
    if a.data:
        shutil.rmtree(data_dir(), ignore_errors=True)
        log(f"data folder removed: {data_dir()}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="install_setup")
    ap.add_argument("what", choices=("install", "uninstall"))
    ap.add_argument("--dir", required=True)
    ap.add_argument("--channel", choices=("test", "stable"), default="stable")
    ap.add_argument("--nas")
    ap.add_argument("--probe")
    ap.add_argument("--game-files", action="store_true")
    ap.add_argument("--data", action="store_true")
    a = ap.parse_args(argv)
    log = Log(Path(a.dir))
    try:
        return install(a, log) if a.what == "install" else uninstall(a, log)
    except Exception as e:  # noqa: BLE001 - never fail the installer: the app repairs what is missing at its start
        log(f"error: {type(e).__name__}: {e}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
