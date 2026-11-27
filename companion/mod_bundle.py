"""0.69: ONE mod for everything the app generates (the player: "a single archive for now").

Every generator (economy, traffic, parking, lights, stop signs, seat, physics, daylight, rain, used fleet ...) still
builds its own part exactly as before, but into Documents/American Truck Simulator/trucker_life_parts/. After each write
the parts are merged into Documents/American Truck Simulator/mod/zz_trucker_life.scs - the only file the Mod Manager
shows. A part that is removed leaves the bundle at once; no part left = no bundle.

Parts never overlap today (each writes its own game files); if two ever did, the later one in ORDER wins and the
report says so. Old single mods (zz_trucker_life_<x>.scs) found in the mod folder are moved into the parts once.
"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

from .game_files import ATS, MODS

BUNDLE = "zz_trucker_life.scs"
# merge order (later wins on a clash) and the names shown in the bundle's description
ORDER = (("zz_trucker_life_economy.scs", "Economy"), ("zz_trucker_life_traffic.scs", "Traffic"),
         ("zz_trucker_life_parking.scs", "Truck stops"), ("zz_trucker_life_lights.scs", "Traffic lights"),
         ("zz_trucker_life_stop.scs", "Stop signs"), ("zz_trucker_life_physics.scs", "Brakes / physics"),
         ("zz_trucker_life_seat.scs", "Seat"), ("zz_trucker_life_daylight.scs", "Daylight"),
         ("zz_trucker_life_weather.scs", "Rain"), ("zz_trucker_life_used_fleet.scs", "Used fleet"),
         ("zz_trucker_life_cargo.scs", "Cargo"), ("zz_trucker_life_light.scs", "Light"),
         ("zz_trucker_life_smoke.scs", "Engine smoke"))   # 0.74.23.26: it was built but never merged (an audit)
# 0.73.14: the storm skies are their own mod(s) (zz_trucker_life_sky*.scs, GBs of textures - never merged)
SKIP = ("manifest.sii", "description.txt", "mod_description.txt", "mod_icon.jpg", "versions.sii")


def parts_dir() -> Path:
    """Next to the game's mod folder (not inside: the game would load the parts too) - not in the app's data folder,
    so a test run with its own data folder can never move the player's real mods away."""
    return MODS.parent / "trucker_life_parts"


def part(mods: Path, name: str) -> Path:
    """Where a generator keeps its file: the parts folder for the game's mod folder (tests pass their own folder)."""
    if Path(mods) != MODS:
        return Path(mods) / name
    d = parts_dir()
    d.mkdir(parents=True, exist_ok=True)
    return d / name


def game_version(ats: Path = ATS) -> str | None:
    """'1.60' from amtrucks.exe (Windows file version), None when unknown."""
    exe = Path(ats) / "bin" / "win_x64" / "amtrucks.exe"
    if not exe.is_file():
        return None
    try:
        import ctypes
        from ctypes import wintypes
        size = ctypes.windll.version.GetFileVersionInfoSizeW(str(exe), None)
        if not size:
            return None
        buf = ctypes.create_string_buffer(size)
        ctypes.windll.version.GetFileVersionInfoW(str(exe), 0, size, buf)
        ptr, n = ctypes.c_void_p(), wintypes.UINT()
        ctypes.windll.version.VerQueryValueW(buf, "\\", ctypes.byref(ptr), ctypes.byref(n))

        class FFI(ctypes.Structure):
            _fields_ = [("sig", wintypes.DWORD), ("struc", wintypes.DWORD), ("ms", wintypes.DWORD), ("ls", wintypes.DWORD)]
        info = ctypes.cast(ptr, ctypes.POINTER(FFI)).contents
        return f"{info.ms >> 16}.{info.ms & 0xFFFF}"
    except Exception:  # noqa: BLE001 - not Windows / no version resource
        return None


def built_for(mods: Path = MODS) -> str | None:
    """0.73.98: the game version the bundle was made on ('1.60'), from its manifest; None = no bundle / unknown."""
    try:
        with zipfile.ZipFile(Path(mods) / BUNDLE) as z:
            m = re.search(r'compatible_versions\[\]\s*:\s*"(\d+\.\d+)', z.read("manifest.sii").decode("utf-8", "replace"))
        return m.group(1) if m else None
    except (OSError, KeyError, zipfile.BadZipFile):
        return None


def adopt(mods: Path = MODS) -> list[str]:
    """Old single mods in the game's mod folder -> the parts folder (once, at start / before a merge)."""
    moved = []
    if Path(mods) != MODS or not Path(mods).is_dir():
        return moved
    known = dict(ORDER)
    for f in Path(mods).glob("zz_trucker_life_*.scs"):
        if f.name.lower() == BUNDLE or f.name not in known:      # only what the app makes (test packs stay put)
            continue
        dst = part(mods, f.name)
        try:
            f.replace(dst)
            moved.append(f.name)
        except OSError:
            pass
    return moved


_LOCK = __import__("threading").Lock()


def merge(mods: Path = MODS) -> tuple[Path | None, dict]:
    """All parts -> the one bundle (written atomically); no parts -> the bundle is removed. Generators run in parallel
    threads: one merge at a time."""
    with _LOCK:
        return _merge(mods)


def _merge(mods: Path) -> tuple[Path | None, dict]:
    rep = {"parts": [], "clashes": []}
    if Path(mods) != MODS:
        return None, rep
    out = Path(mods) / BUNDLE
    d = parts_dir()
    order = [n for n, _ in ORDER]
    files, origin, icon = {}, {}, None
    for name in order:
        p = d / name
        if not p.is_file():
            continue
        try:
            with zipfile.ZipFile(p) as z:
                for info in z.infolist():
                    if info.is_dir():
                        continue
                    if info.filename in SKIP:
                        if info.filename == "mod_icon.jpg" and icon is None:
                            icon = z.read(info)
                        continue
                    if info.filename in files and origin[info.filename] != name:
                        rep["clashes"].append(f"{info.filename}: {origin[info.filename]} < {name}")
                    files[info.filename] = z.read(info)
                    origin[info.filename] = name
            rep["parts"].append(dict(ORDER).get(name, name))
        except (OSError, zipfile.BadZipFile):
            rep.setdefault("bad", []).append(name)
    if not files:
        if out.is_file():
            out.unlink()
        return None, rep
    if icon is None:
        logo = Path(__file__).resolve().parent / "assets" / "mod_icon.jpg"
        icon = logo.read_bytes() if logo.is_file() else None
    ver = game_version()
    comp = f'"{ver}.*"' if ver and re.fullmatch(r"\d+\.\d+", ver) else '"1.60.*"'
    # 0.74.23.41 (an audit): game.log said "Unknown category 'economy'" - only the game's own categories now
    manifest = ("SiiNunit\n{\nmod_package : .package_name {\n"
                '\tpackage_version: "1"\n\tdisplay_name: "ATS Trucker Life"\n\tauthor: "ATS Trucker Life"\n'
                '\tcategory[]: "other"\n\tdescription_file: "description.txt"\n'
                + ('\ticon: "mod_icon.jpg"\n' if icon else "") + f"\tcompatible_versions[]: {comp}\n}}\n}}\n")
    desc = ("Generated on your PC by ATS Trucker Life from your own game files. One mod for all of it:\n- "
            + "\n- ".join(rep["parts"]) + "\nChange or rebuild it in the app (Settings > Game mods), with ATS closed.\n")
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.sii", manifest)
        z.writestr("description.txt", desc)
        if icon:
            z.writestr("mod_icon.jpg", icon)
        for path in sorted(files):
            # 0.69.20: textures as they are (BC6H / RGB9E5 barely shrink; deflating 100s of MB at every merge is slow)
            z.writestr(path, files[path], compress_type=zipfile.ZIP_STORED if path.endswith(".dds") else None)
    from .mod_sources import replace_file
    replace_file(tmp, out)
    rep["files"] = len(files)
    return out, rep


def written(out: Path) -> Path:
    """Called by every generator after it wrote its part: rebuild the bundle when the part is one of ours."""
    out = Path(out)
    if out.parent == parts_dir():
        bundle, _rep = merge(MODS)
        return bundle or out
    return out


def removed(mods: Path, name: str) -> bool:
    """A generator's remove(): drop its part (and an old single mod) and rebuild the bundle."""
    gone = False
    for f in {Path(mods) / name, part(mods, name)}:
        if f.is_file():
            f.unlink()
            gone = True
    if gone and Path(mods) == MODS:
        merge(MODS)
    return gone


def status() -> dict:
    d = parts_dir()
    return {"bundle": (MODS / BUNDLE).is_file(), "parts": [label for n, label in ORDER if (d / n).is_file()]}
