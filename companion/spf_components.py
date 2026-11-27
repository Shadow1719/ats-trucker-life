"""0.73.31: parts of the game's plugin folder the app keeps in place, like the probe (the maintainer: MotionCab built in).

* SPF framework 1.2.7 (TrackAndTruckDevs/SPF-Framework; 0.74.20, was 1.2.5) - its economy API is the bank (ATS 1.61.3
  broke the probe's memory search); 1.2.6 / 1.2.7 only APPENDED functions to the 1.2.5 tables (checked header by header),
  so the probe built on the 1.2.5 headers runs on it, and uses the bank only after asking the framework its version;
* MotionCab 1.2.0 (aefly/motioncab, GPL-3.0, unmodified; built on SPF 1.2.6) - the driver's head in the cab; switch
  ``cam_motioncab``.
Each comes from its author's own GitHub release, pinned by version and SHA-256 (a different file is refused), cached in
<data>/components. Only while ATS is closed. Replaced files are kept as ``.bak-<stamp>``; MotionCab switched off is
moved to <data>/components/MotionCab.parked (its own settings with it) and comes back from there when switched on.
What is installed is written to <plugins>/trucker_life_components.json.
Order: the framework only once the probe is one that knows it (0.8.68+: it names "1.2.7" - an older probe would
still search the memory for the bank); MotionCab only on the new framework.
"""
from __future__ import annotations

import hashlib
import io
import json
import shutil
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

COMPONENTS = {
    "spf": {"version": "1.2.7", "sha256": "7991e36362a52fd3d63db1aa0a66bd69485b3df2a4b16bbeeb73c89244e1556b",
            "url": "https://github.com/TrackAndTruckDevs/SPF-Framework/releases/download/v1.2.7/spf-framework_v1.2.7.zip",
            "strip": ""},
    "motioncab": {"version": "1.2.0", "sha256": "2f3a96640ccdf668d73f7adacf3e57781c60d062d0acb73b031490da0f1f00d7",
                  "url": "https://github.com/aefly/motioncab/releases/download/v1.2.0/motioncab-1.2.0.zip",
                  "strip": "plugins/", "folder": "spfPlugins/MotionCab"},
}
MARK = "trucker_life_components.json"
# SEC-04: what never comes back from MotionCab.parked (only the pinned zip brings code into the game)
CODE_SUFFIXES = {".dll", ".exe", ".asi", ".pyd", ".py", ".bat", ".cmd", ".ps1", ".vbs", ".com", ".scr", ".sys", ".ocx"}
SPF_SETTINGS = Path("spfAssets") / "config" / "framework_settings.json"   # settings.plugin_states.<name>.enabled


def _download(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "trucker-life-companion"})
    with urllib.request.urlopen(req, timeout=120) as r:  # noqa: S310 - fixed https URLs above
        return r.read()


class Components:
    def __init__(self, plugins_dir: Path, data_dir: Path, game_running: Callable[[], bool],
                 fetch: Callable[[str], bytes] = _download, log: Callable[[str], None] = lambda m: None):
        self.plugins = Path(plugins_dir)
        self.cache = Path(data_dir) / "components"
        self.game_running, self.fetch, self.log = game_running, fetch, log

    # -- what is there ---------------------------------------------------------------------------------------------
    def _mark_file(self) -> Path:
        from .plugin_housekeeping import MARK_NEW
        from .core_names import core_folder
        new = core_folder(self.plugins) / MARK_NEW
        old = self.plugins / MARK
        return new if (new.is_file() or not old.is_file()) else old

    def installed(self) -> dict:
        try:
            return json.loads(self._mark_file().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _mark(self, name: str, version: str | None):
        got = self.installed()
        if version is None:
            got.pop(name, None)
        else:
            got[name] = version
        from .plugin_housekeeping import MARK_NEW
        from .core_names import core_folder
        f = core_folder(self.plugins) / MARK_NEW
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(got, indent=1), encoding="utf-8")
        (self.plugins / MARK).unlink(missing_ok=True)         # drop the old loose file at the plugins root

    def probe_ready(self) -> bool:
        from .core_names import core_dll, core_folder
        f = core_dll(core_folder(self.plugins))
        try:
            data = f.read_bytes()
        except OSError:
            return False
        import re                                            # 0.8.68+ (its version string): SPF 1.2.7's bank
        vers = [tuple(int(x) for x in m.split(b".")) for m in re.findall(rb"\x00(0\.\d+\.\d+)\x00", data)]
        return any(v >= (0, 8, 68) for v in vers)

    def _states_file(self) -> Path:
        return self.plugins / SPF_SETTINGS

    def plugin_enabled(self, name: str) -> bool | None:
        """SPF's own switch for a plugin (a new plugin is added DISABLED - the maintainer's first MotionCab start)."""
        try:
            d = json.loads(self._states_file().read_text(encoding="utf-8"))
            return bool(((d.get("settings") or {}).get("plugin_states") or {})[name]["enabled"])
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _set_enabled(self, name: str, on: bool):
        f = self._states_file()
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return                                            # SPF writes it on its first start; next time then
        st = d.setdefault("settings", {}).setdefault("plugin_states", {})
        st.setdefault(name, {})["enabled"] = on
        tmp = f.with_name(f.name + ".new")
        tmp.write_text(json.dumps(d, indent=4), encoding="utf-8")
        tmp.replace(f)

    def todo(self, motioncab: bool) -> list[str]:
        """What ensure() would do now: [] when all is in place (or when it has to wait for the new probe)."""
        have = self.installed()
        out = []
        if have.get("spf") != COMPONENTS["spf"]["version"] or not (self.plugins / "spf-framework.dll").is_file():
            if not self.probe_ready():
                return []                                     # the updater brings the probe first
            out.append("spf")
        mc = self.plugins / COMPONENTS["motioncab"]["folder"]
        if motioncab and (have.get("motioncab") != COMPONENTS["motioncab"]["version"] or not mc.is_dir()):
            out.append("motioncab")
        if not motioncab and mc.is_dir():
            out.append("motioncab_off")
        if motioncab and self.plugin_enabled("MotionCab") is False:
            out.append("motioncab_enable")
        return out

    # -- doing it --------------------------------------------------------------------------------------------------
    def _zip(self, name: str) -> zipfile.ZipFile:
        c = COMPONENTS[name]
        self.cache.mkdir(parents=True, exist_ok=True)
        f = self.cache / c["url"].rsplit("/", 1)[1]
        try:
            raw = f.read_bytes()
        except OSError:
            raw = b""
        if hashlib.sha256(raw).hexdigest() != c["sha256"]:
            raw = self.fetch(c["url"])
            if hashlib.sha256(raw).hexdigest() != c["sha256"]:
                raise RuntimeError(f"{name} {c['version']}: the download is not the expected file - not installed")
            f.write_bytes(raw)
        return zipfile.ZipFile(io.BytesIO(raw))          # SEC-08: the bytes that were checked, not the file again

    def _unpack(self, name: str, stamp: str) -> int:
        c, n = COMPONENTS[name], 0
        root = self.plugins.resolve()
        with self._zip(name) as z:
            for info in z.infolist():
                rel = info.filename.replace("\\", "/")
                if info.is_dir() or not rel.startswith(c["strip"]):
                    continue
                dst = (self.plugins / rel[len(c["strip"]):]).resolve()
                if root not in dst.parents:
                    continue                                  # nothing outside the plugins folder
                dst.parent.mkdir(parents=True, exist_ok=True)
                if dst.is_file() and dst.suffix.lower() == ".dll":
                    from .plugin_housekeeping import stash
                    stash(dst, stamp)                         # kept outside the game folder, not next to the DLL
                tmp = dst.with_name(dst.name + ".new")
                tmp.write_bytes(z.read(info))
                tmp.replace(dst)
                n += 1
        return n

    def ensure(self, motioncab: bool) -> list[str]:
        """Bring the folder to what the settings want. Returns what was done; nothing while the game runs."""
        work = self.todo(motioncab)
        if not work:
            return []
        if self.game_running():
            raise RuntimeError("Close American Truck Simulator first.")
        stamp, done = time.strftime("%Y%m%d-%H%M%S"), []
        parked = self.cache / "MotionCab.parked"
        mc = self.plugins / COMPONENTS["motioncab"]["folder"]
        for w in work:
            if w == "motioncab_enable":
                self._set_enabled("MotionCab", True)
                done.append("MotionCab switched on in SPF")
                continue
            if w == "motioncab_off":
                if parked.exists():
                    shutil.rmtree(parked)
                shutil.move(str(mc), str(parked))
                self._mark("motioncab", None)
                done.append("MotionCab switched off (parked)")
                continue
            c = COMPONENTS[w]
            # SEC-04: switched on again = always from the pinned zip (checked); from the parked copy only its own
            # settings / profiles come back, never a DLL or other code (the parked folder is not checked by anything)
            n = self._unpack(w, stamp)
            if w == "motioncab" and parked.is_dir():
                self._restore_settings(parked, mc)
                shutil.rmtree(parked, ignore_errors=True)
            self.log(f"Components: {w} {c['version']} - {n} files")
            if w == "motioncab":
                (mc / ".version").write_text(c["version"], encoding="utf-8")
            self._mark(w, c["version"])
            done.append(f"{'SPF framework' if w == 'spf' else 'MotionCab'} {c['version']}")
        return done


    @staticmethod
    def _restore_settings(parked: Path, mc: Path) -> int:
        """The player's MotionCab files (config/, profiles) back from the parked copy over the fresh unpack - every
        file that is not code; the DLLs stay the pinned release's."""
        n = 0
        root = mc.resolve()
        for f in sorted(parked.rglob("*")):
            rel = f.relative_to(parked)
            if not f.is_file() or f.is_symlink() or rel.as_posix() == ".version" or f.suffix.lower() in CODE_SUFFIXES:
                continue
            dst = (mc / rel).resolve()
            if root not in dst.parents:
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, dst)
            n += 1
        return n


def motioncab_cabin_walk(mc_dir: Path, on: bool) -> bool:
    """0.74.25.11: MotionCab's own setting settings.manual.cabin_walk.enabled (its config, ATS closed). True = changed."""
    path = Path(mc_dir) / "config" / "settings.json"
    if not path.is_file():
        return False
    data = json.loads(path.read_text(encoding="utf-8"))
    cw = data.setdefault("settings", {}).setdefault("manual", {}).setdefault("cabin_walk", {})
    changed = cw.get("enabled") is not on
    if changed:
        cw["enabled"] = on
        _write_json(path, data)
    # 0.74.25.54 (the maintainer 2026-11-01: "I cannot get up from the seat"; the app had switched it on 3 times, off again
    # after every game): MotionCab 1.2 keeps profiles (<its data dir>/profiles/<name>.json) and on unload reverts the
    # live settings to the last used one (ui.last_profile, "Default" = its defaults: cabin walk off) - so the profile
    # gets it too (MotionCab's GitHub source, Profiles.cpp RevertUnsavedChanges; read only)
    last = str(((data.get("ui") or {}).get("last_profile")) or "")
    if last:
        for prof in Path(mc_dir).rglob("profiles/*.json"):
            if prof.stem.lower() != last.lower():
                continue
            try:
                pd = json.loads(prof.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if _set_cabin_walk(pd, on):
                _write_json(prof, pd)
                changed = True
    return changed


# 2026-11-04 (the maintainer: "PgUp is still MotionCab's - take that key away, do NOT take MotionCab out"): its Stand up / Sit
# down moves to F13 - a key no keyboard has, so nobody presses it by mistake; our [F] Get up / Sit down sends it
MC_SEAT_KEY = "KEY_F13"


def motioncab_seat_key(mc_dir: Path, key: str = MC_SEAT_KEY) -> bool:
    """MotionCab's keybind MotionCab.CabinWalk.stand_sit -> `key` in its config (ATS closed). True = changed. Only that
    one binding is touched; a wheel / mouse button the player bound there stays."""
    path = Path(mc_dir) / "config" / "settings.json"
    if not path.is_file():
        return False
    data = json.loads(path.read_text(encoding="utf-8"))
    act = data.setdefault("keybinds", {}).setdefault("MotionCab.CabinWalk", {}).setdefault("stand_sit", {})
    binds = act.setdefault("bindings", [])
    kb = [b for b in binds if isinstance(b, dict) and str(b.get("type") or "keyboard") == "keyboard"]
    if kb and all(b.get("key") == key for b in kb):
        return False
    if kb:
        for b in kb:
            b["key"] = key
    else:
        binds.append({"type": "keyboard", "key": key, "consume": "manual", "behavior": "toggle",
                      "press_type": "short", "press_threshold_ms": 500})
    _write_json(path, data)
    return True


def _set_cabin_walk(d, on: bool) -> bool:
    """Every cabin_walk.enabled in a MotionCab settings / profile dict (nested, or a flat dotted key). True = changed."""
    hit = False
    if isinstance(d, dict):
        for k, v in list(d.items()):
            if k == "cabin_walk" and isinstance(v, dict):
                if v.get("enabled") is not on:
                    v["enabled"] = on
                    hit = True
            elif isinstance(k, str) and k.endswith("cabin_walk.enabled"):
                if v is not on:
                    d[k] = on
                    hit = True
            else:
                hit = _set_cabin_walk(v, on) or hit
    return hit


def _write_json(path: Path, data) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=4), encoding="utf-8")
    tmp.replace(path)
