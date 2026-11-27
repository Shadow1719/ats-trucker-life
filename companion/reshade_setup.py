"""0.74.25.34: ReShade set up by the app (the maintainer: "the app does everything. I just press play and it works").

When one of our ReShade looks is on (tired eyes / live light) and the game is closed, the app:
* downloads ReShade's official add-on installer from reshade.me ONCE (a pinned version, checked against its SHA-256:
  ReShade signs with its own certificate, which Windows does not trust, so the hash is the check) and keeps it in the
  app's data folder;
* takes ReShade64.dll out of it (the installer carries it as a plain zip; nothing is run) and puts it next to
  amtrucks.exe under a name the game's graphics API loads (dxgi.dll, or d3d11.dll when another mod has dxgi.dll;
  opengl32.dll for OpenGL);
* writes ReShade.ini (our shader folder, no tutorial, the menu on Ctrl+End - Home is SPF's) and a preset with our two
  effects switched on (the live light first, tired eyes last);
* copies our add-on and effects (reshade_link.install) and keeps them current after app updates.

A ReShade the player installed himself is kept as it is: only our files go in and our two effects are added to his
preset. TruckerLife_ReShade.json marks what we installed, so "Remove" takes away only that. Vulkan needs ReShade's
own installer (a registry layer) - the app says so and does nothing.
"""
from __future__ import annotations

import hashlib
import io
import json
import shutil
import urllib.request
import zipfile
from pathlib import Path

from . import reshade_link as rl

VERSION = "6.8.0"
URL = f"https://reshade.me/downloads/ReShade_Setup_{VERSION}_Addon.exe"
SETUP_SHA256 = "afe4c8f13048306307983b8b3d41d5bf00a86820440b0e57dea10950e1176445"
DLL_SHA256 = "0cee63f9c9f13f3ac909c5b4903f4dbb4b719a7ab3b4f13b0deaf83c814b94f7"
MARKER = "TruckerLife_ReShade.json"
PRESET = "ReShadePreset.ini"
# the order they draw in: the live light, our look (0.74.25.45), tired eyes last
TECHS = ("TL_LiveLight@TL_LiveLight.fx", "TL_Look@TL_Look.fx", "TL_Fatigue@TL_Fatigue.fx")
UA = "ATS-Trucker-Life (companion app)"

INI = """[GENERAL]
EffectSearchPaths=.\\reshade-shaders\\Shaders\\**
TextureSearchPaths=.\\reshade-shaders\\Textures\\**
PresetPath=.\\ReShadePreset.ini
PerformanceMode=0

[INPUT]
KeyOverlay=35,1,0,0

[OVERLAY]
TutorialProgress=4
ShowClock=0
ShowFPS=0
"""

PRESET_TEXT = """Techniques={techs}
TechniqueSorting={techs}

[TL_LiveLight.fx]
DepthReversed=1
HazeStart=0.020000
UseDepth=1
"""


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def renderer_dlls(ats_docs) -> tuple:
    """The DLL names ReShade can have for the game's graphics API (config.cfg r_device; empty = DirectX 11), the
    first free one is used: dxgi.dll is often taken by another picture mod (Snowymoon's lighting), then ReShade goes
    in as d3d11.dll and both load. () = Vulkan (not done by the app)."""
    dev = ""
    try:
        for line in (Path(ats_docs) / "config.cfg").read_text(encoding="utf-8", errors="replace").splitlines():
            p = line.split()
            if len(p) >= 3 and p[0] == "uset" and p[1] == "r_device":
                dev = p[2].strip('"').lower()
    except (OSError, TypeError):
        pass
    if "vulkan" in dev or dev == "vk":
        return ()
    if "gl" in dev:
        return ("opengl32.dll",)
    return ("dxgi.dll", "d3d11.dll")


def fetch_dll(cache_dir, opener=None, log=print) -> Path | None:
    """ReShade64.dll of the pinned version, from the cache or downloaded once. None when the download fails or the
    file is not exactly the one we checked."""
    cache = Path(cache_dir)
    dll = cache / f"ReShade64_{VERSION}.dll"
    if dll.is_file() and _sha(dll.read_bytes()) == DLL_SHA256:
        return dll
    setup = cache / f"ReShade_Setup_{VERSION}_Addon.exe"
    data = setup.read_bytes() if setup.is_file() else b""
    if _sha(data) != SETUP_SHA256:
        try:
            req = urllib.request.Request(URL, headers={"User-Agent": UA})
            with (opener or urllib.request.urlopen)(req, timeout=60) as r:
                data = r.read()
        except Exception as e:  # noqa: BLE001 - offline, blocked: try again later
            log(f"ReShade: download failed ({type(e).__name__}: {e})")
            return None
        if _sha(data) != SETUP_SHA256:
            log("ReShade: the downloaded installer is not the expected file - not used")
            return None
        cache.mkdir(parents=True, exist_ok=True)
        setup.write_bytes(data)
    try:
        body = zipfile.ZipFile(io.BytesIO(data)).read("ReShade64.dll")
    except (zipfile.BadZipFile, KeyError) as e:
        log(f"ReShade: no ReShade64.dll in the installer ({e})")
        return None
    if _sha(body) != DLL_SHA256:
        log("ReShade: ReShade64.dll is not the expected file - not used")
        return None
    cache.mkdir(parents=True, exist_ok=True)
    dll.write_bytes(body)
    try:                                               # the DLL is all we need from it (0.74.25.36)
        setup.unlink(missing_ok=True)
    except OSError:
        pass
    return dll


def marker(bin_dir) -> dict:
    try:
        return json.loads((Path(bin_dir) / MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}


def _same(a: Path, b: Path) -> bool:
    try:
        return a.is_file() and b.is_file() and a.read_bytes() == b.read_bytes()
    except OSError:
        return False


def files_current(bin_dir, assets: Path = rl.ASSETS) -> bool:
    """Our add-on and both effects are in place and the same as the app's own copies."""
    r = rl.find(bin_dir)
    if not r["found"]:
        return False
    return (_same(Path(assets) / rl.ADDON, Path(r["addon_dir"]) / rl.ADDON)
            and all(_same(Path(assets) / e, Path(r["shader_dir"]) / e) for e in rl.EFFECTS))


def needs_setup(bin_dir, assets: Path = rl.ASSETS) -> bool:
    return bool(bin_dir) and Path(bin_dir).is_dir() and not (files_current(bin_dir, assets) and marker(bin_dir).get("techs"))


def _preset_path(bin_dir) -> Path:
    b = Path(bin_dir)
    cp = rl._ini(b / "ReShade.ini") if (b / "ReShade.ini").is_file() else None
    p = (cp.get("GENERAL", "PresetPath", fallback="") if cp is not None else "").strip().strip('"')
    if not p:
        return b / PRESET
    return Path(p) if Path(p).is_absolute() else (b / p).resolve()


def enable_techniques(bin_dir) -> Path:
    """Our two effects on in the preset ReShade starts with (added to an existing one; nothing else touched)."""
    path = _preset_path(bin_dir)
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(PRESET_TEXT.format(techs=",".join(TECHS)), encoding="utf-8")
        return path
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    first_section = next((i for i, ln in enumerate(lines) if ln.strip().startswith("[")), len(lines))
    for key in ("Techniques", "TechniqueSorting"):
        i = next((i for i in range(first_section) if lines[i].split("=", 1)[0].strip() == key), None)
        if i is None:
            lines.insert(0, f"{key}=")
            first_section += 1
            i = 0
        have = [t for t in lines[i].split("=", 1)[1].split(",") if t.strip()]
        add = [t for t in TECHS if t not in have]
        if add:
            # the live light and our look before everything else, tired eyes after everything else
            have = [t for t in TECHS[:-1] if t in add] + have + ([TECHS[-1]] if TECHS[-1] in add else [])
            lines[i] = f"{key}=" + ",".join(have)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def setup(bin_dir, ats_docs, cache_dir, assets: Path = rl.ASSETS, opener=None, log=print) -> dict:
    """Everything, with the game closed: ReShade if missing, our files, our effects on. {"ok", "error", "reshade"}
    with error one of: no_game, vulkan, dll_taken, download, copy text."""
    b = Path(bin_dir) if bin_dir else None
    if b is None or not b.is_dir():
        return {"ok": False, "error": "no_game"}
    mark = marker(b)
    found = rl.find(b)
    ours = False
    if not found["found"]:
        names = renderer_dlls(ats_docs)
        if not names:
            return {"ok": False, "error": "vulkan"}
        name = next((n for n in names if not (b / n).is_file()), None)
        if name is None:                              # other mods' DLLs with those names: never overwritten
            return {"ok": False, "error": "dll_taken", "dll": " / ".join(names)}
        target = b / name
        dll = fetch_dll(cache_dir, opener=opener, log=log)
        if dll is None:
            return {"ok": False, "error": "download"}
        try:
            shutil.copy2(dll, target)
            if not (b / "ReShade.ini").is_file():
                (b / "ReShade.ini").write_text(INI, encoding="utf-8")
        except OSError as e:
            return {"ok": False, "error": str(e)}
        mark = {"by": "trucker_life", "version": VERSION, "dll": name}
        ours = True
        log(f"ReShade {VERSION}: installed as {name}")
    r = rl.install(b, assets)
    if r.get("error"):
        return {"ok": False, "error": r["error"]}
    try:
        enable_techniques(b)
        mark["techs"] = True
        (b / MARKER).write_text(json.dumps(mark, indent=1), encoding="utf-8")
    except OSError as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, "error": None, "reshade": "ours" if (ours or mark.get("by")) else "theirs"}


def remove(bin_dir) -> dict:
    """Our files out; ReShade too when we put it there (its DLL only if it is still the one we copied)."""
    b = Path(bin_dir) if bin_dir else None
    if b is None or not b.is_dir():
        return {"ok": False, "error": "no_game"}
    mark = marker(b)
    r = rl.uninstall(b)
    err = r.get("error")
    if mark.get("by") == "trucker_life":
        dll = b / str(mark.get("dll") or "dxgi.dll")
        try:
            if dll.is_file() and _sha(dll.read_bytes()) == DLL_SHA256:
                dll.unlink()
            for name in ("ReShade.ini", PRESET, "ReShade.log"):
                if (b / name).is_file():
                    (b / name).unlink()
            shaders = b / "reshade-shaders"
            if shaders.is_dir() and not any(p.is_file() for p in shaders.rglob("*")):
                shutil.rmtree(shaders, ignore_errors=True)
        except OSError as e:
            err = str(e)
    try:
        if (b / MARKER).is_file():
            (b / MARKER).unlink()
    except OSError as e:
        err = str(e)
    return {"ok": err is None, "error": err, "reshade_removed": mark.get("by") == "trucker_life"}
