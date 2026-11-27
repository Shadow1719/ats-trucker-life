"""0.66: denser rain - a small mod generated from the player's own game files.

Weather only, nothing else is touched:
* /def/vehicle/interior_glass_config_rain.sii   drop_count_per_meter x glass% (vanilla 5000; : count only,
                                                 every other key stays the game's - min <= max kept)
* /unit/hookup/vehicle/particle/wheel_particle_*rain*.sii   wheel spray in the rain: particles_max_count x1.5 (rounded
                                                 up), particle_size x1.1, time_to_live x1.1 ( heavy-rain preset)

The airborne rain look (rain.tobj) is NOT changed yet: 's original textures exist, but the game's own texture
record could not be read, so the UV layout is unverified. The live storm levels (fog, wetness, light) are the
probe's job, not this mod's.

Output: Documents/American Truck Simulator/mod/zz_trucker_life_weather.scs, built with ATS closed, never activated
by the app.
"""
from __future__ import annotations

from . import res  # 0.80.0: the Framework's / the addons' own files (res.find)
import json
import math
import re
import struct
import zipfile
from pathlib import Path

from .game_files import ATS, MODS, Source    # 2026-11-06: not through economy_mod (Game mods without the economy)

OUT_NAME = "zz_trucker_life_weather.scs"
GLASS = "def/vehicle/interior_glass_config_rain.sii"
SPRAY_DIR = "unit/hookup/vehicle/particle"
MOD_ICON = res.find("assets", "mod_icon.jpg")
NUM = r"(&[0-9a-fA-F]{8}|-?[0-9.]+(?:e-?\d+)?)"


def _f(tok: str) -> float:
    """An SII number: decimal, or "&3f800000" (the float's hex)."""
    if tok.startswith("&"):
        return struct.unpack(">f", bytes.fromhex(tok[1:]))[0]
    return float(tok)


def _g(x: float) -> str:
    return f"{x:.4g}"


def glass(text: str, pct: int) -> tuple[str, int]:
    """Drops x pct; from 300 % the drops also stay longer (maximal_lifetime B*(1+0.25u) up to 10 s,
    maximal_fadeout B*(1+0.1u) up to 2.2 s, u = (S-1)/3) - the glass gets really covered without wipers."""
    k = max(1.0, min(4.0, pct / 100))
    u = (k - 1) / 3
    def rep(m):
        return f"{m.group(1)}{round(_f(m.group(2)) * k)}"
    text, n = re.subn(r"(drop_count_per_meter\s*:\s*)" + NUM, rep, text, count=1)
    if n and k >= 3:
        # 0.74.23.41 (an audit): 's trial caps hold - never past 10 s / 2.2 s (a base already past them
        # stays as it is, never raised)
        def capped(m, grow, cap):
            old = _f(m.group(2))
            return f"{m.group(1)}{_g(old if old >= cap else min(cap, old * grow))}"
        text = re.sub(r"(maximal_lifetime\s*:\s*)" + NUM, lambda m: capped(m, 1 + 0.25 * u, 10.0), text, count=1)
        text = re.sub(r"(maximal_fadeout\s*:\s*)" + NUM, lambda m: capped(m, 1 + 0.1 * u, 2.2), text, count=1)
    return text, n


def spray(text: str, pct: int = 150) -> tuple[str, int]:
    """Wheel spray x pct (0.67.1, the player: a real downpour is a wall of mist behind every truck): particles
    x s, size and life x (1 + (s-1)/2). 150 % = 's preset rounded, 400 % = a wall (FPS!)."""
    s = max(1.0, min(4.0, pct / 100))
    k2 = 1 + (s - 1) / 2
    n = 0
    def count(m):
        return f"{m.group(1)}{math.ceil(_f(m.group(2)) * s)}"
    def ttl(m):
        return f"{m.group(1)}{_g(_f(m.group(2)) * k2)}"
    def size(m):
        parts = [p.strip() for p in m.group(2).split(",")]
        return f"{m.group(1)}({', '.join(_g(_f(p) * k2) for p in parts)})"
    for pat, fn in ((r"(particles_max_count\s*:\s*)" + NUM, count), (r"(time_to_live\s*:\s*)" + NUM, ttl),
                    (r"(particle_size\s*:\s*)\(([^)]*)\)", size)):
        text, k = re.subn(pat, fn, text)
        n += k
    return text, n


def sources(ats: Path = ATS) -> dict[str, str]:
    """The game's own text of every file we change (later archives win, like the game loads them)."""
    from .parking_mod import game_archives
    out = {}
    for a in game_archives(ats):
        try:
            src = Source(a)
        except Exception:  # noqa: BLE001 - unreadable archive
            continue
        try:
            t = src.read(GLASS)
            if t:
                out[GLASS] = t
            for name in src.list(SPRAY_DIR):
                path = name if "/" in name else f"{SPRAY_DIR}/{name}"     # list() gives full paths
                if "rain" in path.rsplit("/", 1)[-1] and path.endswith(".sii"):
                    t = src.read(path)
                    if t:
                        out[path] = t
        except Exception:  # noqa: BLE001
            continue
    return out


def build(glass_pct: int = 300, with_spray: bool = True, srcs: dict | None = None,
          spray_pct: int = 250) -> tuple[dict, dict]:
    srcs = sources() if srcs is None else srcs
    files, rep = {}, {"glass_pct": glass_pct, "spray": with_spray, "spray_pct": spray_pct, "spray_files": 0,
                      "glass": False}
    if glass_pct > 100 and GLASS in srcs:
        t, n = glass(srcs[GLASS], glass_pct)
        if n:
            files[GLASS], rep["glass"] = t, True
    if with_spray and spray_pct > 100:
        for path, text in srcs.items():
            if path.startswith(SPRAY_DIR):
                t, n = spray(text, spray_pct)
                if n:
                    files[path] = t
                    rep["spray_files"] += 1
    return files, rep


MANIFEST = """SiiNunit
{
mod_package : .package_name
{
	package_version: "1.0"
	display_name: "ATS Trucker Life - Rain"
	author: "ATS Trucker Life"
	icon: "mod_icon.jpg"
	category[]: "other"
	description_file: "description.txt"
}
}
"""


def write(files: dict, rep: dict, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        if MOD_ICON.is_file():
            z.write(MOD_ICON, "mod_icon.jpg")
        z.writestr("manifest.sii", MANIFEST)
        z.writestr("description.txt", "Generated by ATS Trucker Life from the game's own files: denser rain drops on the"
                                      " glass and more wheel spray. Weather only.\n" + json.dumps(rep, indent=1) + "\n")
        for path, text in files.items():
            z.writestr(path, text)
    from .mod_sources import replace_file
    replace_file(tmp, out)
    from .mod_bundle import written
    return written(out)


def remove(mods: Path = MODS) -> bool:
    from companion.mod_bundle import removed           # 0.69: one bundle (mod_bundle.py)
    return removed(mods, OUT_NAME)


def apply(glass_pct: int = 300, with_spray: bool = True, mods: Path = MODS, srcs=None, spray_pct: int = 250):
    """The Settings button: nothing to change (100 %, no spray) removes our mod, anything else (re)writes it."""
    files, rep = build(glass_pct, with_spray, srcs, spray_pct)
    if not files:
        return None, {**rep, "removed": remove(mods)}
    return write(files, rep, _part(mods)), rep


def _part(mods: Path = MODS) -> Path:
    from companion.mod_bundle import part
    return part(mods, OUT_NAME)
