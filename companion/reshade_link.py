"""0.74.23.38: ReShade - a tired driver sees a slightly greyer, softer road (prototype, in the lab; the maintainer 2026-10-29: "a
ReShade add-on, a bridge, a fatigue shader: desaturation + a discreet blur, controlled from the app, fully off when
ReShade is missing").

Three parts, all ours:
* TruckerLife.addon64 (tools/reshade-addon, the official ReShade add-on API only) - ReShade loads it next to itself;
* TL_Fatigue.fx - our own effect; its uniforms say  source = "trucker_life"  and the add-on sets them;
* this module: once a second the app writes a 64-byte named shared-memory block (Local\\TruckerLife_ReShade_v1:
  on/off, how tired, the intensity) that the add-on reads before ReShade draws. No app / switched off / a block older
  than 5 s = the add-on eases everything back to 0 and the picture is untouched.

No ReShade in the game folder = nothing is written and nothing is installed. The install copies only our two files
(the add-on next to ReShade's DLL, the effect into ReShade's first shader folder); the uninstall removes only them.
"""
from __future__ import annotations

import configparser
import shutil
import struct
import sys
from pathlib import Path

BLOCK = "Local\\TruckerLife_ReShade_v1"
MAGIC = 0x53524C54                     # "TLRS"
FMT = "<IIII4fQ5f4x"                   # magic, version, seq, flags | fatigue, strength, blur, desat | beat_ms |
                                       # exposure, contrast, sat, warmth, haze (version 2, the live light) | pad
SIZE = struct.calcsize(FMT)
ADDON = "TruckerLife.addon64"
EFFECT = "TL_Fatigue.fx"
LIGHT_FX = "TL_LiveLight.fx"           # 0.74.25.33: the live light
LOOK_FX = "TL_Look.fx"                 # 0.74.25.45: our base grade (the maintainer: "prepare a ReShade preset")
EFFECTS = (EFFECT, LIGHT_FX, LOOK_FX)
ASSETS = Path(__file__).resolve().parent / "assets" / "reshade"
# the names ReShade's installer gives its DLL for each graphics API (Vulkan uses a layer: then only ReShade.ini is here)
DLLS = ("dxgi.dll", "d3d11.dll", "d3d12.dll", "opengl32.dll", "d3d9.dll")
START = 60                             # % sleepy where the look begins (full at 100 %)


def effect_level(fatigue_pct, start: float = START) -> float:
    """How much of the look (0..1) for the driver's 'sleepy' need (0..100 %): nothing below `start`, a smooth rise
    to the full look at 100 %."""
    try:
        f = float(fatigue_pct)
    except (TypeError, ValueError):
        return 0.0
    span = max(1.0, 100.0 - float(start))
    t = min(1.0, max(0.0, (f - float(start)) / span))
    return t * t * (3 - 2 * t)


def pack(on: bool, fatigue: float, strength: float, seq: int, beat_ms: int, blur: float = 1.0, desat: float = 1.0,
         light: dict | None = None) -> bytes:
    """light = reshade_light.targets() (None = the live light off)."""
    lt = light or {}
    flags = (1 if on else 0) | (2 if light is not None else 0)
    return struct.pack(FMT, MAGIC, 2, seq & 0xFFFFFFFF, flags, float(fatigue), float(strength), float(blur),
                       float(desat), int(beat_ms) & 0xFFFFFFFFFFFFFFFF,
                       *(float(lt.get(k, 0.0)) for k in ("exposure", "contrast", "sat", "warmth", "haze")))


def unpack(data: bytes) -> dict:
    m, v, seq, flags, fat, st, blur, desat, beat, ex, co, sa, wa, hz = struct.unpack(FMT, data[:SIZE])
    return {"magic": m, "version": v, "seq": seq, "on": bool(flags & 1), "fatigue": fat, "strength": st, "blur": blur,
            "desat": desat, "beat_ms": beat, "light": bool(flags & 2),
            "exposure": ex, "contrast": co, "sat": sa, "warmth": wa, "haze": hz}


def tick_ms() -> int:
    """GetTickCount64 - the clock the add-on compares the block's heartbeat with."""
    if sys.platform != "win32":
        import time
        return int(time.monotonic() * 1000)
    import ctypes
    f = ctypes.windll.kernel32.GetTickCount64
    f.restype = ctypes.c_uint64
    return int(f())


class Link:
    """The writer side of the block (opened on the first write, closed on close())."""

    def __init__(self, name: str = BLOCK):
        self.name = name
        self.mm = None
        self.seq = 0

    def write(self, on: bool, fatigue: float, strength: float, blur: float = 1.0, desat: float = 1.0,
              light: dict | None = None) -> bool:
        if sys.platform != "win32":
            return False
        if self.mm is None:
            import mmap
            try:
                self.mm = mmap.mmap(-1, SIZE, tagname=self.name)
            except OSError:
                return False
        self.seq += 1
        self.mm.seek(0)
        self.mm.write(pack(on, fatigue, strength, self.seq, tick_ms(), blur, desat, light))
        return True

    def close(self):
        if self.mm is not None:
            try:
                self.mm.seek(0)
                self.mm.write(pack(False, 0.0, 0.0, self.seq + 1, tick_ms()))
                self.mm.close()
            except (OSError, ValueError):
                pass
            self.mm = None


def _ini(path: Path) -> configparser.ConfigParser | None:
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str
    try:
        cp.read_string(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, configparser.Error):
        return None
    return cp


def _is_reshade(dll: Path) -> bool:
    try:
        data = dll.read_bytes()
    except OSError:
        return False
    return b"ReShade" in data and b"crosire" in data


def find(bin_dir) -> dict:
    """What ReShade has in the game's exe folder (bin/win_x64): its DLL, its INI, where add-ons and effects go, and
    whether our two files are there."""
    out = {"found": False, "dll": None, "ini": None, "addon_dir": None, "shader_dir": None,
           "addon": False, "effect": False}
    if not bin_dir:
        return out
    b = Path(bin_dir)
    if not b.is_dir():
        return out
    dll = next((b / n for n in DLLS if (b / n).is_file() and _is_reshade(b / n)), None)
    ini = b / "ReShade.ini"
    ini = ini if ini.is_file() else None
    out.update(found=bool(dll or ini), dll=dll, ini=ini)
    if not out["found"]:
        return out
    addon_dir, shader_dir = b, b / "reshade-shaders" / "Shaders"
    cp = _ini(ini) if ini else None
    if cp is not None:
        p = (cp.get("ADDON", "AddonPath", fallback="") or "").strip().strip('"')
        if p:
            addon_dir = (b / p).resolve() if not Path(p).is_absolute() else Path(p)
        paths = [x.strip().strip('"') for x in (cp.get("GENERAL", "EffectSearchPaths", fallback="") or "").split(",")]
        paths = [x for x in paths if x]
        if paths:
            first = paths[0].rstrip("*").rstrip("\\/") or "."
            shader_dir = (b / first).resolve() if not Path(first).is_absolute() else Path(first)
    out.update(addon_dir=addon_dir, shader_dir=shader_dir, addon=(addon_dir / ADDON).is_file(),
               effect=(shader_dir / EFFECT).is_file(), light_fx=(shader_dir / LIGHT_FX).is_file())
    return out


def install(bin_dir, assets: Path = ASSETS) -> dict:
    """Copy our add-on next to ReShade and our effect into its shader folder (the game must be closed: ReShade holds
    the add-on while it runs). Returns find() after the copy, plus "error"."""
    r = find(bin_dir)
    if not r["found"]:
        return {**r, "error": "no_reshade"}
    src_a = Path(assets) / ADDON
    if not (src_a.is_file() and all((Path(assets) / e).is_file() for e in EFFECTS)):
        return {**r, "error": "no_files"}
    try:
        Path(r["addon_dir"]).mkdir(parents=True, exist_ok=True)
        Path(r["shader_dir"]).mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_a, Path(r["addon_dir"]) / ADDON)
        for e in EFFECTS:
            shutil.copy2(Path(assets) / e, Path(r["shader_dir"]) / e)
    except OSError as e:
        return {**r, "error": str(e)}
    return {**find(bin_dir), "error": None}


def uninstall(bin_dir) -> dict:
    """Remove only our two files (ReShade and everything else stay)."""
    r = find(bin_dir)
    err = None
    for d, name in ((r["addon_dir"], ADDON),) + tuple((r["shader_dir"], e) for e in EFFECTS):
        if d and (Path(d) / name).is_file():
            try:
                (Path(d) / name).unlink()
            except OSError as e:
                err = str(e)
    return {**find(bin_dir), "error": err}


class ReShadeMixin:
    """The app side: the block once a second (from _poll), the card's install / remove / status."""

    def _rs_bin(self):
        plugins = self._mods_plugins() if hasattr(self, "_mods_plugins") else None
        return Path(plugins).parent if plugins else None

    def _rs_find(self) -> dict:
        now = __import__("time").monotonic()
        cached = getattr(self, "_rs_found", None)
        if cached and now - cached[0] < 30:
            return cached[1]
        r = find(self._rs_bin())
        self._rs_found = (now, r)
        return r

    def _rs_allowed(self) -> bool:
        """The ReShade card is shown in this build (the lab, the Base tiers): only then the app sets ReShade up."""
        import time
        now = time.monotonic()
        cached = getattr(self, "_rs_allowed_c", None)
        if cached and now - cached[0] < 10:
            return cached[1]
        from . import release_scope, settings_schema, tiers
        f = next((f for f in settings_schema.features() if f.id == "reshade"), None)
        ok = f is not None and release_scope.visible(self.settings, f) and not tiers.locked("reshade")
        self._rs_allowed_c = (now, ok)
        return ok

    def _rs_auto(self) -> None:
        """0.74.25.34: ReShade set up by the app (reshade_setup.py; the maintainer: "I just press play and it works"). Checked
        every 30 s while a look is on; the work runs on a thread."""
        import threading
        import time
        now = time.monotonic()
        if (getattr(self, "_rs_auto_busy", False) or getattr(self, "_rs_auto_stop", None)
                or now < getattr(self, "_rs_auto_next", 0.0) or not getattr(self, "data_dir", None)):
            return
        self._rs_auto_next = now + 30
        from . import reshade_setup as rsu
        b = self._rs_bin()
        if not b or not rsu.needs_setup(b) or not self._rs_allowed():
            return
        self._rs_auto_busy = True
        threading.Thread(target=self._rs_auto_run, args=(b,), daemon=True).start()

    def _rs_auto_run(self, b) -> None:
        import time
        from . import reshade_setup as rsu
        from .ade import default_ats_dir
        from .autostart import game_running
        try:
            if game_running() and find(b)["found"]:       # ReShade holds its files while the game runs
                if not getattr(self, "_rs_auto_waiting", False):
                    self._rs_auto_waiting = True
                    self._rs_auto_msg = self.t("rs_auto_wait")
                    self._log("ReShade: set up when the game closes")
                return
            self._rs_auto_waiting = False
            r = rsu.setup(b, default_ats_dir(), Path(self.data_dir) / "reshade", log=self._log)
            self._rs_found = None
            if r["ok"]:
                self._rs_auto_msg = self.t("rs_auto_done")
                self._log(f"ReShade: ready ({r['reshade']}) - our looks switched on in its preset")
                return
            err = r["error"]
            if err == "download":                          # offline: again in 10 minutes
                self._rs_auto_next = time.monotonic() + 600
                self._rs_auto_msg = self.t("rs_auto_download")
            elif err in ("vulkan", "dll_taken", "no_game"):
                self._rs_auto_stop = err
                self._rs_auto_msg = self.t("rs_auto_" + err, dll=r.get("dll") or "")
            else:
                self._rs_auto_next = time.monotonic() + 300
                self._rs_auto_msg = self.t("rs_error", e=err)
            self._log(f"ReShade: not set up ({err})")
        except Exception as e:  # noqa: BLE001 - never breaks the poll
            self._rs_auto_next = time.monotonic() + 300
            self._log(f"ReShade setup: {type(e).__name__}: {e}")
        finally:
            self._rs_auto_busy = False

    def _rs_tick(self):
        # 0.74.25.33: TL_LiveLight.fx; on by default from 0.74.25.34, only where the card is shown
        light_on = bool(self.settings.get("reshade_light")) and self._rs_allowed()
        if self.settings.get("reshade_on") or light_on:
            self._rs_auto()
        if not self.settings.get("reshade_on") and not light_on:
            link = getattr(self, "_rs_link", None)
            if link is not None:
                link.close()
                self._rs_link = None
                self._log("ReShade: off (our effect eases back to nothing)")
            return
        if not self._rs_find()["found"]:
            return
        link = getattr(self, "_rs_link", None)
        if link is None:
            link = self._rs_link = Link()
            self._log("ReShade: the link to our add-on is open")
        needs = getattr(self, "needs", None)
        fatigue = float((needs and needs.level.get("fatigue")) or 0) if needs is not None else 0.0
        lvl = effect_level(fatigue, self.settings.get("reshade_from") or START)
        strength = max(0.0, min(1.0, float(self.settings.get("reshade_strength") or 0) / 100.0))
        light = None
        if light_on:
            from .reshade_light import from_app
            try:
                light = from_app(self)
            except Exception as e:  # noqa: BLE001 - no data yet: the light stays neutral
                light = {}
                if not getattr(self, "_rs_light_err", None):
                    self._rs_light_err = True
                    self._log(f"ReShade light: {type(e).__name__}: {e}")
        link.write(bool(self.settings.get("reshade_on")), lvl, strength, light=light)
        self._rs_last = (fatigue, lvl, strength)
        self._rs_light_last = light

    def _rs_status(self) -> str:
        r = find(self._rs_bin())
        self._rs_found = (__import__("time").monotonic(), r)
        msg = getattr(self, "_rs_auto_msg", None)
        if not r["found"]:
            return self.feature_status("reshade", msg or self.t("rs_none"))
        parts = [self.t("rs_found", dll=r["dll"].name if r["dll"] else "ReShade.ini"),
                 self.t("rs_addon_yes") if r["addon"] else self.t("rs_addon_no"),
                 self.t("rs_fx_yes") if r["effect"] else self.t("rs_fx_no")]
        last = getattr(self, "_rs_last", None)
        if last and self.settings.get("reshade_on"):
            parts.append(self.t("rs_now", f=f"{last[0]:.0f}", v=f"{last[1] * last[2] * 100:.0f}"))
        if msg:
            parts.append(msg)
        return self.feature_status("reshade", " · ".join(parts))

    def _rs_install(self) -> str:
        """0.74.25.34: the whole setup now (ReShade too when missing), on the auto thread."""
        from . import reshade_setup as rsu
        if not rsu.needs_setup(self._rs_bin()):
            self._rs_auto_msg = self.t("rs_auto_done")
            return self.feature_status("reshade", self._rs_auto_msg)
        self._rs_auto_stop = None
        self._rs_auto_next = 0.0
        self._rs_allowed_c = None
        self._rs_auto_msg = self.t("rs_auto_working")
        self._rs_auto()
        return self.feature_status("reshade", self._rs_auto_msg)

    def _rs_uninstall(self) -> str:
        """Our files out, ReShade too when the app put it there; both looks off so it does not come back."""
        from . import reshade_setup as rsu
        from .autostart import game_running
        if game_running():
            return self.feature_status("reshade", self.t("rs_close_game"))
        for k in ("reshade_on", "reshade_light"):
            self.settings.set(k, False)
        r = rsu.remove(self._rs_bin())
        self._rs_found = None
        self._rs_auto_msg = None
        if r.get("error") and r["error"] != "no_game":
            return self.feature_status("reshade", self.t("rs_error", e=r["error"]))
        self._log("ReShade: removed (" + ("ReShade and our files" if r.get("reshade_removed") else "our files") + ")")
        return self.feature_status("reshade", self.t("rs_removed_all") if r.get("reshade_removed") else self.t("rs_removed"))
