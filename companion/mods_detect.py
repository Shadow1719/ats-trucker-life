"""0.74.23.8: which other mods live in the game folder next to us (the maintainer 2026-10-28: "one panel where I decide who does
what" - first, know who is there). Read-only: a file's presence and its version resource, nothing of theirs is loaded
or changed. Looked for:

* Snowymoon lighting - a dxgi.dll in <ATS>/bin/win_x64 that names snowymoon (a DirectX wrapper, no plugin folder)
* MotionCab         - plugins/spfPlugins/MotionCab (an SPF plugin we ship as a component)
* SPF + our probe   - spf-framework.dll and plugins/spfPlugins/Trucker Life Core/TruckerLifeCore.dll

Each entry: {"id", "name", "found", "path", "version", "note"}."""
from __future__ import annotations

import re
from pathlib import Path

NAMES = {"snowymoon": "Snowymoon lighting",
         "modguard": "MODGuard", "zeemods": "ZeeMods audio", "motioncab": "MotionCab", "spf": "SPF", "probe": "Trucker Life probe"}
ORDER = ("snowymoon", "modguard", "zeemods", "motioncab", "spf", "probe")


def file_version(path) -> str | None:
    """The FileVersion string of a Windows binary (its version resource); None when it has none or we cannot read."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    # the version resource keeps "FileVersion\0\0<value>\0" in UTF-16; good enough without the Win32 API (and it works
    # on a copied file on any OS, which the tests use)
    m = re.search(b"F\x00i\x00l\x00e\x00V\x00e\x00r\x00s\x00i\x00o\x00n\x00\x00\x00(?:\x00\x00)?((?:[^\x00]\x00){1,64})", data)
    if not m:
        return None
    try:
        return m.group(1).decode("utf-16le").strip() or None
    except UnicodeDecodeError:
        return None


def snowymoon_version(dxgi: Path) -> str | None:
    try:
        data = dxgi.read_bytes()
    except OSError:
        return None
    if b"snowymoon" not in data.lower():
        return None
    m = re.search(rb"Lighting v(\d+\.\d+(?:\.\d+)?)", data) or re.search(rb"\bv(2\.\d+\.\d+)\b", data)
    return m.group(1).decode() if m else (file_version(dxgi) or "?")


def is_snowymoon(dxgi: Path) -> bool:
    try:
        return dxgi.is_file() and b"snowymoon" in dxgi.read_bytes().lower()
    except OSError:
        return False


def snowymoon_config(win64: Path) -> Path | None:
    """Its saved settings file (a text file holding its keys), wherever it keeps it under bin/win_x64."""
    for d in (win64, win64 / "snowymoon_lighting"):
        if not d.is_dir():
            continue
        for p in sorted(d.glob("*.cfg")) + sorted(d.glob("*.ini")):
            try:
                if p.stat().st_size < 2_000_000 and b"SSAO_" in p.read_bytes():
                    return p
            except OSError:
                continue
    return None


def scan(plugins: Path | None) -> list[dict]:
    """Every known mod, found or not. `plugins` = <ATS>/bin/win_x64/plugins (None = the game folder is unknown)."""
    out = []
    win64 = plugins.parent if plugins else None
    for mid in ORDER:
        e = {"id": mid, "name": NAMES[mid], "found": False, "path": None, "version": None, "note": ""}
        if plugins and plugins.is_dir():
            if mid == "snowymoon":
                p = win64 / "dxgi.dll"
                if is_snowymoon(p):
                    cfg = snowymoon_config(win64)
                    e.update(found=True, path=str(p), version=snowymoon_version(p), note=f"cfg: {cfg.name}" if cfg else "no cfg found")
            elif mid == "modguard":                       # 0.74.23.11: the smoke plugin (works the game's FMOD)
                p = plugins / "MODGuard.dll"
                if p.is_file():
                    e.update(found=True, path=str(p), version=file_version(p), note="ini" if (plugins / "moddir.txt").is_file() else "")
                elif (plugins / "MODGuard.dll.off").is_file():
                    e.update(note="off")
            elif mid == "zeemods":                        # 0.74.23.11: ZeeMods' audio plugin (works the game's FMOD too)
                z = next((q for q in sorted(plugins.glob("*.dll")) if "zee" in q.name.lower()), None)
                if z:
                    e.update(found=True, path=str(z), version=file_version(z))
            elif mid == "motioncab":
                d = plugins / "spfPlugins" / "MotionCab"
                dll = next(iter(sorted(d.glob("*.dll"))), None) if d.is_dir() else None
                if dll:
                    e.update(found=True, path=str(dll), version=file_version(dll))
            elif mid == "spf":
                p = plugins / "spf-framework.dll"
                if p.is_file():
                    e.update(found=True, path=str(p), version=file_version(p))
            elif mid == "probe":
                from .core_names import core_dll, core_folder
                p = core_dll(core_folder(plugins))
                if p.is_file():
                    e.update(found=True, path=str(p), version=file_version(p))
        out.append(e)
    return out


def summary(items: list[dict], none_text: str = "none found") -> str:
    """One line: 'Snowymoon lighting v2.5.9 · SPF 1.2.5 · Trucker Life probe 0.8.84'."""
    parts = []
    for e in items:
        if not e["found"]:
            continue
        v = e["version"]
        parts.append(e["name"] + (f" {v}" if v and v != "?" else ""))
    return " · ".join(parts) if parts else none_text
