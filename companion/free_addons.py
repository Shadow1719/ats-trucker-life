"""0.74.26 (the maintainer 2026-11-02: "physics, tyre wear and dirt as free addons - do not cram everything into Base"): the free
addons of the Addons tab. Each is off until the player switches it on; nothing of them is in Base's installer.

* Brakes & weight - our brakes on the physics in use (physics_ui.py / physics_mod.py; built on the player's PC).
* Tyre wear - Rhaiderr's ets2-tire-wear (MIT): worn tread textures, blowouts, a pull on the wheel.
* Truck dirt - Rhaiderr's ets2-truck-dirt (MIT): dust, mud, salt on the truck, the trailers and the cargo; rain and
  the wash (F8 at a fuel station) take it off.
The two plugins come from their author's own GitHub release, pinned by version and SHA-256 (a different file is
refused), unmodified - as MotionCab. They go into <game>/bin/win_x64/plugins, only while ATS is closed; their own
.ini is never overwritten once it is there (the player's settings stay). Switched off = their files leave the game.
Their logs / state stay in Documents/American Truck Simulator (TireWear, TruckDirt) - theirs, never touched."""
from __future__ import annotations

import hashlib
import io
import json
import shutil
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

PLUGINS = {
    "tire_wear": {"name": "Tyre wear", "by": "Rhaiderr", "license": "MIT", "version": "0.3.2-beta",
                  "url": "https://github.com/Rhaiderr/ets2-tire-wear/releases/download/v0.3.2-beta/ets2-tire-wear.zip",
                  "sha256": "1ed1be7c11174ca45233aeb3654aeb4df7568f51a1b5a592f7acc440b1436c77",
                  "home": "https://github.com/Rhaiderr/ets2-tire-wear",
                  "strip": "", "files": ("ets2_tire_wear.dll", "ets2_tire_wear.ini"),
                  "keep": ("ets2_tire_wear.ini",), "credits": ("LICENSE.txt", "THIRD_PARTY_LICENSES.txt")},
    "truck_dirt": {"name": "Truck dirt", "by": "Rhaiderr", "license": "MIT", "version": "0.1.0-beta",
                   "url": "https://github.com/Rhaiderr/ets2-truck-dirt/releases/download/v0.1.0-beta/ets2-truck-dirt.zip",
                   "sha256": "b22f98039364815c5c97a80eaac9a12c272f2c19f1a36c39dc42d05e72fa0b25",
                   "home": "https://github.com/Rhaiderr/ets2-truck-dirt",
                   "strip": "ets2_truck_dirt-0.1.0-beta/plugins/",
                   "files": ("ets2_truck_dirt.dll", "ets2_truck_dirt.ini", "ets2_truck_dirt_premap/"),
                   "keep": ("ets2_truck_dirt.ini",),
                   "credits": ("ets2_truck_dirt-0.1.0-beta/LICENSE.txt", "ets2_truck_dirt-0.1.0-beta/THIRD_PARTY_LICENSES.txt")},
}
# 2026-11-09 (the maintainer: "dada. pune si forks"): our builds (C:/ade/forks, MIT, the author's licences inside) ship with the addon that needs them, assets/forks/<id>.zip: the same
# files and layout as the author's release, our DLL. Not there (that addon is not on this PC): his release, as before.
FORKS = {"truck_dirt": ("0.1.0-tl1", "0a4b2669b773fe84991f1ed81b1ae4a3b7f08c0533976f6ef5d55bfe0c7c007a"), "tire_wear": ("0.3.2-tl1", "fce9f7c8a72472b3235ecb176012abc679a8b4ec8affbc90243a6b2f50be8294")}
# the catalog the Addons tab shows (order, id, kind); "brakes" is ours (physics_ui.py)
FREE = (("brakes", "Brakes & weight", "ATS Trucker Life",
         "Brakes that feel the weight and fade on long descents - built on the physics you already use (a physics mod or "
         "the game's): everything else stays as it is."),
        ("tire_wear", "Tyre wear", "Rhaiderr (ets2-tire-wear, MIT)",
         "Worn tread you can see, tyres that can blow out when worn, a pull on the wheel. Single player only."),
        ("truck_dirt", "Truck dirt", "Rhaiderr (ets2-truck-dirt, MIT)",
         "Dust, mud and salt on the truck, the trailers and the cargo, from the road and the weather; rain and the wash "
         "(F8 at a fuel station) take it off. Single player only."),
        # 0.74.26 (the maintainer 2026-11-03: "MotionCab an addon, like Tyre wear and Truck dirt"): installed / parked by
        # spf_components.py (switch cam_motioncab), unmodified from its GitHub release
        ("motioncab", "MotionCab", "aefly (motioncab, GPL-3.0)",
         "The driver's head moves with the truck - braking, bumps, curves - and you can stand up and walk in the cab "
         "([F] Get up). Installed unmodified from its official release."))
MARK = "trucker_life_free_addons.json"          # in the plugins folder: what we put there, by addon


def _download(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "trucker-life-companion"})
    with urllib.request.urlopen(req, timeout=120) as r:  # noqa: S310 - fixed https URLs above
        return r.read()


class FreePlugins:
    def __init__(self, plugins_dir: Path, data_dir: Path, game_running: Callable[[], bool],
                 fetch: Callable[[str], bytes] = _download, log: Callable[[str], None] = lambda m: None):
        self.plugins = Path(plugins_dir)
        self.cache = Path(data_dir) / "components"
        self.game_running, self.fetch, self.log = game_running, fetch, log
        self.use_forks = fetch is _download

    def _fork(self, addon: str) -> bytes | None:
        """Our build's bytes when the addon that carries it is here, and they are what we shipped."""
        if not self.use_forks or addon not in FORKS:
            return None
        from . import res
        try:
            raw = res.find("assets", "forks", f"{addon}.zip").read_bytes()
        except (OSError, ValueError):
            return None
        return raw if hashlib.sha256(raw).hexdigest() == FORKS[addon][1] else None

    def version(self, addon: str) -> str:
        return FORKS[addon][0] if self._fork(addon) is not None else PLUGINS[addon]["version"]

    def installed(self) -> dict:
        try:
            return json.loads((self.plugins / MARK).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _mark(self, addon: str, info: dict | None):
        got = self.installed()
        if info is None:
            got.pop(addon, None)
        else:
            got[addon] = info
        (self.plugins / MARK).write_text(json.dumps(got, indent=1), encoding="utf-8")

    def state(self, addon: str) -> str:
        """"installed" (this version, files there) / "old" (another version) / "missing"."""
        info = self.installed().get(addon)
        if not info:
            return "missing"
        if not all((self.plugins / f.rstrip("/")).exists() for f in PLUGINS[addon]["files"]):
            return "missing"
        return "installed" if info.get("version") == self.version(addon) else "old"

    def todo(self, want: dict) -> list[tuple[str, bool]]:
        """[(addon, on)] still to do for {addon: wanted on}."""
        return [(a, on) for a, on in want.items() if a in PLUGINS and ((self.state(a) != "installed") if on
                                                                        else (a in self.installed()))]

    def _zip(self, addon: str) -> zipfile.ZipFile:
        c = PLUGINS[addon]
        raw = self._fork(addon)
        if raw is not None:
            return zipfile.ZipFile(io.BytesIO(raw))
        self.cache.mkdir(parents=True, exist_ok=True)
        f = self.cache / f"{addon}-{c['version']}.zip"
        try:
            raw = f.read_bytes()
        except OSError:
            raw = b""
        if hashlib.sha256(raw).hexdigest() != c["sha256"]:
            raw = self.fetch(c["url"])
            if hashlib.sha256(raw).hexdigest() != c["sha256"]:
                raise RuntimeError(f"{c['name']} {c['version']}: the download is not the expected file - not installed")
            f.write_bytes(raw)
        return zipfile.ZipFile(io.BytesIO(raw))          # SEC-08: the bytes that were checked, not the file again

    def install(self, addon: str) -> int:
        if self.game_running():
            raise RuntimeError("Close American Truck Simulator first.")
        c, n = PLUGINS[addon], 0
        root = self.plugins.resolve()
        credits = self.cache / addon
        with self._zip(addon) as z:
            for info in z.infolist():
                rel = info.filename.replace("\\", "/")
                if info.is_dir():
                    continue
                if rel in c["credits"]:                       # the licences: next to our cache, not in the game
                    credits.mkdir(parents=True, exist_ok=True)
                    (credits / Path(rel).name).write_bytes(z.read(info))
                    continue
                if not rel.startswith(c["strip"]):
                    continue
                rel = rel[len(c["strip"]):]
                if not any(rel == f or (f.endswith("/") and rel.startswith(f)) for f in c["files"]):
                    continue                                  # only the plugin's own files (no test inis, readmes)
                dst = (self.plugins / rel).resolve()
                if root not in dst.parents:
                    continue
                if rel in c["keep"] and dst.is_file():
                    continue                                  # the player's settings stay
                dst.parent.mkdir(parents=True, exist_ok=True)
                tmp = dst.with_name(dst.name + ".new")
                tmp.write_bytes(z.read(info))
                tmp.replace(dst)
                n += 1
        self._mark(addon, {"version": self.version(addon)})
        self.log(f"Free addons: {c['name']} {c['version']} in the game ({n} files)")
        return n

    def remove(self, addon: str) -> int:
        if self.game_running():
            raise RuntimeError("Close American Truck Simulator first.")
        n = 0
        for f in PLUGINS[addon]["files"]:
            p = self.plugins / f.rstrip("/")
            if p.is_dir():
                shutil.rmtree(p)
                n += 1
            elif p.is_file():
                p.unlink()
                n += 1
        self._mark(addon, None)
        self.log(f"Free addons: {PLUGINS[addon]['name']} out of the game")
        return n


def plugins_dir(probe_dir: Path) -> Path:
    """<game>/bin/win_x64/plugins from the core's folder (.../plugins/spfPlugins/TruckerLifeCore)."""
    return Path(probe_dir).parents[1]
