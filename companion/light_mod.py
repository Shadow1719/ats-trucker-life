"""0.74.23: the light - F2-data of the volumetric light plan (docs/research/volumetric_lighting_plan.md).

the maintainer (2026-10-28, his Ford F-Max picture): "the light - contrast, saturation, ambient light. very real-life-like";
measured against vanilla: a lower exposure (median luma 92 vs 126), nothing burnt in the highlights (p99 188 vs 241),
the highlights desaturated while the shadows and mid-tones keep their colour, more light from the sky than from the sun.

The game keeps exactly these dials in its climate files, per height of the sun (34 sun profiles x 13 sky variations in
def/climate/default/nice.sii and bad.sii): target_gray (the exposure's target), shoulder_length (the filmic shoulder),
contrast, color_saturation, ambient (light from everywhere), diffuse / specular (the sun's light), sky_color, bloom.
This part takes the two files AS THE GAME SEES THEM (def.scs + the active mods: a weather mod's profiles stay its own,
only these dials move) and multiplies each dial by a preset's factor. The light dials (ambient, sun, sky) move only
with the sun up (full from 6 degrees, nothing below the horizon) - the nights stay as dark as the active mod made them;
the tone dials (exposure, saturation, contrast, shoulder, bloom) are the "film" and move at every hour.
Nothing else in the profiles is touched: skies, clouds, fog, rain, temperatures, wind, the sun's own colour.

No shaders, no hooks, zero FPS: a data mod the game loads like any other. The storm skies (sky_mod, their own file)
also write bad.sii: while they are on, this part writes nice.sii only and the skies' build applies the same light to
its bad.sii (patcher) - one owner per file, no fight over the load order.

Output: zz_trucker_life_light.scs (a part of the app's one bundle), built with ATS closed. Off by default.
"""
from __future__ import annotations

from . import res  # 0.80.0: the Framework's / the addons' own files (res.find)
import json
import re
import struct
import zipfile
from pathlib import Path

from .game_files import ATS, MODS            # 2026-11-06: not through economy_mod

OUT_NAME = "zz_trucker_life_light.scs"
NICE = "def/climate/default/nice.sii"
BAD = "def/climate/default/bad.sii"
MOD_ICON = res.find("assets", "mod_icon.jpg")
VERSION = 1
MARK = "# ATS Trucker Life light v"
# the dials, as factors on the game's (or the active mod's) values; 1.0 = untouched
#   exposure   target_gray      lower = a darker, calmer picture (vanilla noon 0.2645; 0.18 is the classic middle gray)
#   sat        color_saturation  towards 1.0 (vanilla's nice day runs 1.04-1.09)
#   contrast   contrast
#   shoulder   shoulder_length   longer = softer highlights, nothing burnt
#   bloom      bloom_intensity
#   ambient    ambient           the light from everywhere: open shadows (by day)
#   sun        diffuse, specular the sun's direct light (by day)
#   sky        sky_color         the sky's light (by day)
PRESETS = {
    "subtle": {"exposure": 0.91, "sat": 0.96, "contrast": 1.00, "shoulder": 1.04, "bloom": 0.80, "ambient": 1.15, "sun": 0.93, "sky": 1.10},
    "real":   {"exposure": 0.82, "sat": 0.92, "contrast": 1.05, "shoulder": 1.08, "bloom": 0.60, "ambient": 1.35, "sun": 0.85, "sky": 1.20},
    "heavy":  {"exposure": 0.74, "sat": 0.86, "contrast": 1.10, "shoulder": 1.12, "bloom": 0.45, "ambient": 1.55, "sun": 0.78, "sky": 1.30},
}
TONE_KEYS = {"target_gray": "exposure", "color_saturation": "sat", "contrast": "contrast", "shoulder_length": "shoulder",
             "bloom_intensity": "bloom"}
LIGHT_KEYS = {"ambient": "ambient", "diffuse": "sun", "specular": "sun", "sky_color": "sky"}
DAY_FULL = 6.0                 # the sun this high: the light dials at full; at the horizon: untouched
_PROFILE = re.compile(r"(sun_profile\s*:\s*(\S+)\s*\{)(.*?)(\n\})", re.S)
_NUM = r"&[0-9a-fA-F]{8}|-?\d+(?:\.\d+)?(?:[eE]-?\d+)?"


def params(preset: str = "real", custom: dict | None = None) -> dict:
    """The factors of a preset; "custom" = the player's percentages (exposure, sat, contrast, ambient, sun) over
    the "real" preset's shoulder / bloom / sky."""
    if preset == "custom":
        p = dict(PRESETS["real"])
        for k in ("exposure", "sat", "contrast", "ambient", "sun"):
            try:
                v = float((custom or {}).get(k, p[k] * 100))
            except (TypeError, ValueError):
                v = p[k] * 100
            p[k] = max(0.25, min(3.0, v / 100.0))
        return p
    return dict(PRESETS.get(preset, PRESETS["real"]))


def _f(tok: str) -> float:
    tok = tok.strip()
    if tok.startswith("&"):
        return struct.unpack(">f", bytes.fromhex(tok[1:]))[0]
    return float(tok)


def _g(x: float) -> str:
    return f"{x:.5g}"


def _scale_value(v: str, k: float) -> str:
    """One SII value - a number or a (r, g, b) vector - times k."""
    v = v.strip()
    if v.startswith("("):
        parts = [p for p in v.strip("()").split(",")]
        return "(" + ", ".join(_g(_f(p) * k) for p in parts) + ")"
    return _g(_f(v) * k)


def _scale_key(body: str, key: str, k: float) -> tuple[str, int]:
    """`key: v` or `key: N` + `key[i]: v` of a profile body, every value times k."""
    if abs(k - 1.0) < 1e-9:
        return body, 0
    n = 0

    def arr(m):
        nonlocal n
        n += 1
        return m.group(1) + _scale_value(m.group(2), k)
    body, c = re.subn(rf"^([ \t]*{key}\[\d+\]:[ \t]*)(\([^)\n]*\)|{_NUM})[ \t]*$", arr, body, flags=re.M)
    if c:
        return body, n
    body, c = re.subn(rf"^([ \t]*{key}:[ \t]*)(\([^)\n]*\)|{_NUM})[ \t]*$", arr, body, count=1, flags=re.M)
    return body, n


def day_factor(elevation: float) -> float:
    """0 with the sun at / below the horizon, 1 from DAY_FULL degrees up, a straight line between."""
    return max(0.0, min(1.0, elevation / DAY_FULL))


def patch(text: str, p: dict) -> tuple[str, dict]:
    """A climate file (nice.sii / bad.sii as the game sees it) -> the same with the dials moved. rep: profiles, day,
    changed (values touched), noon (the highest profile's target_gray / ambient before -> after)."""
    if MARK in text:
        raise RuntimeError("this climate file already carries our light (built from our own mod?)")
    rep = {"profiles": 0, "day": 0, "changed": 0, "noon": {}}
    best = [-999.0]

    def one(m):
        head, name, body, tail = m.groups()
        try:
            elev = _f(re.search(r"^\s*high_elevation:\s*(\S+)", body, re.M).group(1))
        except (AttributeError, ValueError, struct.error):
            elev = -90.0
        d = day_factor(elev)
        rep["profiles"] += 1
        rep["day"] += int(d > 0)
        before = {"target_gray": _first(body, "target_gray"), "ambient": _first(body, "ambient")}
        for key, dial in TONE_KEYS.items():
            body, n = _scale_key(body, key, p[dial])
            rep["changed"] += n
        for key, dial in LIGHT_KEYS.items():
            body, n = _scale_key(body, key, 1.0 + (p[dial] - 1.0) * d)
            rep["changed"] += n
        if elev > best[0]:
            best[0] = elev
            rep["noon"] = {"profile": name, "elevation": elev, "target_gray": f"{before['target_gray']} -> {_first(body, 'target_gray')}",
                           "ambient": f"{before['ambient']} -> {_first(body, 'ambient')}"}
        return head + body + tail

    out = _PROFILE.sub(one, text)
    if rep["profiles"] < 1 or rep["changed"] < 1:
        raise RuntimeError("no sun_profile with the light dials in the climate file")
    out = out.replace("SiiNunit\n{", f"SiiNunit\n{{\n{MARK}{VERSION} {json.dumps(p, sort_keys=True)}", 1)
    return out, rep


def _first(body: str, key: str) -> str:
    """The first value of `key` for the report - the array's [0] when it is an array (its count line is not a value),
    the game's &hex floats shown as numbers."""
    m = re.search(rf"^[ \t]*{key}\[0\]:[ \t]*(.*?)[ \t]*$", body, re.M) or \
        re.search(rf"^[ \t]*{key}:[ \t]*(\(.*?\)|{_NUM})[ \t]*$", body, re.M)
    if not m:
        return "?"
    try:
        return _scale_value(m.group(1), 1.0)
    except (ValueError, struct.error):
        return m.group(1)


def patcher(p: dict):
    """A text -> text function for another builder (the storm skies' bad.sii)."""
    return lambda text: patch(text, p)[0]


def sources(ats: Path = ATS, mods: Path = MODS) -> tuple[dict[str, str], dict[str, str]]:
    """The two climate files as the game sees them: def.scs + the ACTIVE mods (never our own) - a weather mod that is
    installed but off in the Mod Manager must not lend its profiles (the parking / traffic parts read every installed
    mod for safety; a climate file is only the profiles the game lists, so the active ones are the truth). Unknown
    active list (no game.log yet): every installed mod, as before. Returns (texts, where each came from)."""
    from .mod_sources import active_effective           # 0.74.23.41 (audit M03): the skies read the same way
    out, where = {}, {}
    for path in (NICE, BAD):
        try:
            src, text, _rep = active_effective(path, ats, mods, own=("zz_trucker_life",))
        except Exception:  # noqa: BLE001 - no game folder
            continue
        out[path] = text
        where[path] = src
    return out, where


def build(p: dict, srcs: dict | None = None, skies_on: bool = False) -> tuple[dict, dict]:
    """files {path: text}, rep. skies_on: bad.sii is the storm skies' (they apply the same light): nice.sii only."""
    where = {}
    if srcs is None:
        srcs, where = sources()
    if NICE not in srcs:
        raise RuntimeError("no def/climate/default/nice.sii (game folder?)")
    files, rep = {}, {"params": p, "files": {}, "skies_on": bool(skies_on), "sources": where}
    for path in (NICE, BAD):
        if path == BAD and skies_on:
            rep["files"][path] = "through the storm skies mod"
            continue
        if path not in srcs:
            continue
        text, r = patch(srcs[path], p)
        files[path] = text
        rep["files"][path] = r
    return files, rep


MANIFEST = """SiiNunit
{
mod_package : .package_name
{
	package_version: "1.0"
	display_name: "ATS Trucker Life - Light"
	author: "ATS Trucker Life"
	icon: "mod_icon.jpg"
	category[]: "weather_setup"
	description_file: "description.txt"
	mp_mod_optional: true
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
        z.writestr("description.txt", "Generated by ATS Trucker Life from the game's own climate files (and the active "
                                      "weather mod's): exposure, contrast, saturation and the balance of sky light to "
                                      "sun light, towards a photographic look. Nothing else in the weather is changed.\n"
                   + json.dumps(rep, indent=1) + "\n")
        for path, text in files.items():
            z.writestr(path, text)
    from .mod_sources import replace_file
    replace_file(tmp, out)
    from .mod_bundle import written
    return written(out)


def remove(mods: Path = MODS) -> bool:
    from .mod_bundle import removed
    return removed(mods, OUT_NAME)


def apply(preset: str = "real", custom: dict | None = None, mods: Path = MODS, srcs=None, skies_on: bool = False):
    """The Settings button: build + write the part (the bundle is re-merged by mod_bundle.written)."""
    p = params(preset, custom)
    files, rep = build(p, srcs, skies_on)
    rep["preset"] = preset
    if not files:
        return None, {**rep, "removed": remove(mods)}
    return write(files, rep, _part(mods)), rep


def _part(mods: Path = MODS) -> Path:
    from .mod_bundle import part
    return part(mods, OUT_NAME)
