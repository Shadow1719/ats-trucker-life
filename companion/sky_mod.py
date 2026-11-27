"""0.69.12: storm and tornado skies (original art) - two sky variations added to the game's bad weather.

The probe proved (0.7.4, the player's test) that the app can pick a sky variation of the active weather profile and the
game keeps it; the change is instant. So the two skies are a pair, identical except the tornado (GPT verified the
difference is only inside the tornado's mask):

* A  dark supercell sky, no tornado   - on a severe thunderstorm warning (or a tornado watch) while it rains in game
* B  A + one funnel at the horizon    - on a tornado warning; back to A when it ends

def/climate/default/bad.sii (34 sun profiles x 10 variations here) is taken as the game sees it - def.scs plus the
active mods that change it (a seasonal mod's skies stay) - and every array of every profile gets the same two new
entries, so A and B have the same index in every profile (the arrays are padded first if a mod gave a profile fewer).
Each new entry copies the template variation (TEMPLATE, a vanilla storm) - light, fog, rain, lightning - so A and B
differ only in the picture, and has weight 0: the game never picks them on its own, only the app does. With the sun
below the horizon the new entries keep the template's own sky (a tornado would not be seen at night).

The sky textures are 4096 x 1024 RGB9E5 with 13 mips like the game's (21 MB each; 7 pairs = 300 MB).
"""
from __future__ import annotations

from . import res  # 0.80.0: the Framework's / the addons' own files (res.find)
import hashlib
import re
import struct
import threading
import zipfile
from pathlib import Path

from .game_files import MODS          # 2026-11-06: the Skies addon without the economy (economy_mod re-exported it)

OUT_NAME = "zz_trucker_life_sky.scs"
BAD = "def/climate/default/bad.sii"
_BUNDLED = res.find("assets", "sky")


def data_home() -> Path:
    """The app's data folder: Base's (TruckerLifeBase) or the dev app's (ATSDriverExpenses)."""
    import os
    from .edition import edition
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / ("TruckerLifeBase" if edition() == "base" else "ATSDriverExpenses")


def _assets() -> Path:
    """2026-11-06: the storm skies' 4k pairs - shipped in the dev app; in Base a signed data pack the update installs
    once (sky_pairs.datapack.zip -> <data>/sky_pairs), not carried in every update."""
    if (_BUNDLED / "sky_storm_a.dds").is_file():
        return _BUNDLED
    return data_home() / "sky_pairs"


ASSETS = _assets()
SKY_DIR = "asset/skybox/trucker_life"
# 0.69.16: three pairs - the first repaired (no spokes overhead), a shelf cloud with a thin rope, a dark
# wall cloud with a wide cone, each funnel in another direction. Pair k: A = index_a + 2k, B = index_a + 2k + 1.
PAIRS = ("sky_storm", "sky_storm2", "sky_storm3")
# 0.70.1: four more - an HP supercell with a stovepipe, a green hail core with a wedge, scud / mammatus with
# a rope in the rain, a back-lit gap with a cone. The funnel base fades out over the bottom rows (the dome stretches the
# last row below the horizon - a funnel touching it smeared into a dark block).
PAIRS += ("sky_storm4", "sky_storm5", "sky_storm6", "sky_storm7")
# 0.73.6 (the maintainer: two skies blended on screen = the engine can blend): a gradual funnel, test on the first pair. The
# steps between A and B are made at build time (A and B differ only inside the funnel's mask, so a step is A + t(B-A)
# in linear light, every mip) and appended after the pairs; the app walks A -> steps -> B with SKY var, a few s apart.
# 0.73.8: the maintainer's test ("absolutely superb") - every pair gets its steps: pair k's step j = index_fade + 4k + j.
# 0.73.8: the number of steps is the player's (Settings: 2-9; 4 = 15/30/50/75 %, tested; 9 = every 10 %).
FADE_STEPS = (15, 30, 50, 75)
# 0.74.25.57 (the maintainer 2026-11-02, his own Gigapixel upscale of three pairs: "replace the tornado skies we have now -
# leave only these, for the test"): Settings > the sky textures folder + "only the folder's pairs" -> the mod holds
# just the pairs that folder has (the alerts' pair count and indexes follow the build report as always)
_ONLY: tuple | None = None


def active() -> tuple:
    """The pairs in the mod being built: all of them, or only the textures folder's own."""
    return _ONLY or PAIRS


def fade_steps(n: int | None = None) -> tuple:
    """The funnel percentages of n steps between A and B (4 = the tested 15/30/50/75; else evenly spaced)."""
    n = 4 if n is None else max(0, min(9, int(n)))
    if n == 4:
        return FADE_STEPS
    return tuple(round(100 * k / (n + 1)) for k in range(1, n + 1))
DDS_HEAD = 128            # the game's legacy DDS header (148 with DX10); then the whole mip chain of RGB9E5 texels
SKY_A = f"/{SKY_DIR}/sky_storm_a.tobj"
SKY_B = f"/{SKY_DIR}/sky_storm_b.tobj"
TEMPLATE = 2              # vanilla's storm variation (s_bad_02 by day)
DAY_ELEVATION = 0.0       # the sun at / above the horizon: our sky; below: the template's own
VERSION = 10             # bump when the output changes for the same game files
# 0.74.6: GPT's 16K storm sky (no tornado, day only; 16384 x 4096 RGB9E5, 15 mips, ~341 MB). Too big for the app's
# package: it comes as a data pack from the update channel (packs/sky_hd_16k.datapack.zip -> <data>/sky_hd/...), and is
# added as ONE more variation after everything else - the pairs' indexes do not move. By day it shows the 16K picture,
# at dawn / dusk / night the template's own storm sky. Shown from Settings > Debug > sky ("16K sky"), to judge it in game.
HD_NAME = "sky_storm_outpaint_16k_az0"


def hd_dir() -> Path:
    import os
    return data_home() / "sky_hd" / "asset" / "skybox" / "trucker_life"     # 2026-11-06: Base's folder in Base


def hd_present() -> bool:
    return all((hd_dir() / f"{HD_NAME}.{e}").is_file() for e in ("dds", "tobj"))

_PROFILE = re.compile(r"(sun_profile\s*:\s*(\S+)\s*\{)(.*?)(\n\})", re.S)


def _num(tok: str) -> float:
    tok = tok.strip()
    if tok.startswith("&"):
        return struct.unpack(">f", bytes.fromhex(tok[1:]))[0]
    return float(tok)


def _arrays(body: str) -> dict[str, list[str]]:
    """attr -> its values in order, for every indexed array of a profile."""
    out: dict[str, dict[int, str]] = {}
    for m in re.finditer(r"^[ \t]*(\w+)\[(\d+)\]:[ \t]*(.*?)[ \t]*$", body, re.M):
        out.setdefault(m.group(1), {})[int(m.group(2))] = m.group(3)
    return {k: [v[i] for i in sorted(v)] for k, v in out.items()}


def variations(text: str) -> int:
    """The variation count all bad profiles share after patching (= index of A; B is +1)."""
    return max((len(_arrays(m.group(3)).get("skybox_texture", [])) for m in _PROFILE.finditer(text)), default=0)


# 0.73.12 (the maintainer: "we should have night, and every part of the day"): the game picks a sun profile by the sun's height
# (37 of them, dawn and dusk apart) and blends neighbours by itself. Our pairs get versions made from the day picture -
# same clouds, same funnel, so the game's own blend between profiles never shows a ghost funnel:
#   day (sun above 10 deg) the picture as it is | g = low sun 0-10 deg, warmer and dimmer, a warm band at the horizon
#   t = twilight (-10..0) dark blue | n = night (<= -10) almost black, cold - a funnel is hardly seen, as in life.
# The gradual steps exist for day and g; in t / n a step shows A below 50 % and B from 50 %.
BANDS = ("g", "t", "n")


def band(elevation: float) -> str:
    """'' (day), 'g', 't' or 'n' for a sun profile's height."""
    if elevation > 10.0:
        return ""
    if elevation >= 0.0:
        return "g"
    if elevation > -10.0:
        return "t"
    return "n"


def slot_names(steps: tuple = FADE_STEPS) -> list[tuple[str, str, int | None]]:
    """Every new variation in index order: (pair, 'a' / 'b' / 'f', step % or None)."""
    return [(n, x, None) for n in active() for x in "ab"] + [(n, "f", t) for n in active() for t in steps]


def slot_texture(pair: str, kind: str, pct, bnd: str) -> str:
    """The texture name (no extension) a slot shows in a band."""
    if kind == "f" and bnd in ("t", "n"):
        kind, pct = ("a" if pct < 50 else "b"), None
    base = f"{pair}_f{pct}" if kind == "f" else f"{pair}_{kind}"
    return base + (f"_{bnd}" if bnd else "")


def patch(text: str, steps: tuple = FADE_STEPS, tod: bool = True, hd: bool = False) -> tuple[str, dict]:
    """The game's bad.sii -> the same with A and B appended to every profile. rep: index_a, profiles, day."""
    base = variations(text)
    if base < 1:
        raise RuntimeError("no sun_profile with skybox_texture in bad.sii")
    rep = {"index_a": base, "index_b": base + 1, "pairs": len(active()), "profiles": 0, "day": 0,
           "index_fade": base + 2 * len(active()), "fade_steps": len(steps), "fade_pct": list(steps), "tod": tod}
    if hd:
        rep["index_hd"] = base + 2 * len(active()) + len(active()) * len(steps)

    def one(m):
        head, name, body, tail = m.groups()
        arr = _arrays(body)
        n = len(arr.get("skybox_texture", []))
        if n < 1:
            return m.group(0)
        t = TEMPLATE if TEMPLATE < n else 0
        try:
            elev = _num(re.search(r"^\s*high_elevation:\s*(\S+)", body, re.M).group(1))
        except (AttributeError, ValueError, struct.error):
            elev = -90.0
        bnd = band(elev)
        day = elev >= DAY_ELEVATION if not tod else True       # tod off: as before, our skies by day only
        if not tod and bnd == "g":
            bnd = ""
        rep["profiles"] += 1
        rep["day"] += int(elev >= DAY_ELEVATION)
        rep.setdefault("bands", {}).setdefault(bnd or "day", 0)
        rep["bands"][bnd or "day"] += 1
        for attr, vals in arr.items():
            if len(vals) != n:                     # not a per-variation array: leave it
                continue
            new = list(vals)
            while len(new) < base:                 # pad a shorter profile (another mod) - never picked
                new.append(vals[t] if attr != "weight" else "0")
            for pair, kind, pct in slot_names(steps):
                sky = f"/{SKY_DIR}/{slot_texture(pair, kind, pct, bnd)}.tobj"
                if attr == "skybox_texture":
                    new.append(f'"{sky}"' if day else vals[t])
                elif attr == "weight":
                    new.append("0")
                elif attr == "skycloud_mask_texture" and day:      # GPT: the full-cover mask, same for A and B
                    new.append('"/asset/skybox/shared/m_over_sky.tobj"')
                else:
                    new.append(vals[t])
            if hd:                                             # 0.74.6: the 16K sky, by day only
                full_day = day and bnd == ""
                if attr == "skybox_texture":
                    new.append(f'"/{SKY_DIR}/{HD_NAME}.tobj"' if full_day else vals[t])
                elif attr == "weight":
                    new.append("0")
                elif attr == "skycloud_mask_texture" and full_day:
                    new.append('"/asset/skybox/shared/m_over_sky.tobj"')
                else:
                    new.append(vals[t])
            lines = "\n".join(f" {attr}[{i}]: {v}" for i, v in enumerate(new))
            # the count line + the old entries -> the count + all entries (one block, the old place)
            pat = re.compile(rf"^[ \t]*{attr}:[ \t]*\d+[ \t]*\n(?:[ \t]*{attr}\[\d+\]:.*\n?)+", re.M)
            body = pat.sub(lambda _m, a=attr, ln=lines, c=len(new): f" {a}: {c}\n{ln}\n", body, count=1)
        return head + body + tail

    return _PROFILE.sub(one, text), rep


def build(base_text: str | None = None, steps: tuple = FADE_STEPS, tod: bool = True, hd: bool = False,
          light=None) -> tuple[str, dict]:
    """bad.sii as the game sees it -> with the storm / tornado pairs. (0.70: the nice.sii copies of the 0.69.19 fade
    test are gone - the game swaps skies at once even on its own nice <-> bad change.)
    light (0.74.23): the light part's text -> text patcher (light_mod.patcher) - this mod owns bad.sii while it is on,
    so the light's dials go through here too."""
    if base_text is None:
        from .mod_sources import active_effective       # 0.74.23.41 (an audit): the light's sources, no
        src, base_text, _r = active_effective(BAD, own=("zz_trucker_life",))   # weather mod that is off
    else:
        src = "given"
    if not base_text:
        raise RuntimeError("no def/climate/default/bad.sii (game folder?)")
    text, rep = patch(base_text, steps, tod, hd)
    if light is not None:
        text = light(text)
        rep["light"] = True
    rep["sources"] = src
    rep["sig"] = hashlib.sha1(f"{VERSION}\n{text}".encode("utf-8")).hexdigest()[:16]
    return text, rep


MANIFEST = """SiiNunit
{
mod_package : .package_name {
	package_version: "1"
	display_name: "ATS Trucker Life - storm skies"
	author: "ATS Trucker Life"
	category[]: "weather_setup"
	mp_mod_optional: true
}
}
"""


FILES = tuple(f"{n}_{x}.{e}" for n in PAIRS for x in "ab" for e in ("dds", "tobj"))


def _subs(folder) -> list[Path]:
    f = Path(folder)
    return [f, f / "asset" / "skybox" / "trucker_life"]


def files(folder=None) -> dict[str, Path]:
    """0.69.20: file name -> where it comes from. 0.70.1: a folder the player chose (e.g. an upscaled set, not shipped
    with the app) replaces only the pairs it has complete (A and B, DDS and TOBJ - never half a pair, A and B must
    match); the rest stay the bundled 4k ones."""
    out = {name: ASSETS / name for name in FILES}
    if folder:
        for n in PAIRS:
            own = [f"{n}_{x}.{e}" for x in "ab" for e in ("dds", "tobj")]
            for sub in _subs(folder):
                if all((sub / name).is_file() for name in own):
                    out.update({name: sub / name for name in own})
                    break
    return out


def own_pairs(folder) -> list[str]:
    """The pairs a chosen folder replaces (empty: none - a wrong path?)."""
    src = files(folder)
    return [n for n in PAIRS if src[f"{n}_a.dds"].parent != ASSETS]


def missing(folder) -> list[str]:
    """The pairs a chosen folder does not replace (they stay 4k)."""
    return [n for n in PAIRS if n not in own_pairs(folder)]


VOLUME_MAX = 1_900_000_000      # 0.73.14: bytes per archive - under 2 GiB, safe for every ZIP reader (no ZIP64)


def volume_name(k: int) -> str:
    return OUT_NAME if k == 0 else OUT_NAME.replace(".scs", f"_{k + 1}.scs")


def _manifest(k: int) -> str:
    if k == 0:
        return MANIFEST
    return MANIFEST.replace('"ATS Trucker Life - storm skies"', f'"ATS Trucker Life - storm skies (textures {k + 1})"')


def write(text: str, rep: dict, out: Path, folder=None) -> list[Path]:
    # 0.73.46 (the maintainer: keep the skies, make the mod smaller): the textures were stored as they are (~1.6 GB with 9
    # steps); deflate packs an RGB9E5 sky to ~23 % - lossless, the game unpacks it while loading. rep["compress"]
    # False = stored as before (Settings > Skies), in case loading ever feels slower.
    """0.73.14: the storm skies as their own mod(s), not inside the app's one bundle (merging GBs of textures read them
    all into memory): out = zz_trucker_life_sky.scs (bad.sii + textures), then _2, _3 ... with the rest of the textures,
    each under VOLUME_MAX. All of them must be active in the Mod Manager (the textures' paths never clash).
    Steps / times of day come from the textures folder when it has them; otherwise they are made here from RGB9E5 -
    the folder's own A / B when they are RGB9E5, else the bundled 4k pair (the same clouds and funnel)."""
    src = files(folder)
    items: list = []                                            # (archive path, Path | callable -> bytes)
    for n in active():
        for x in "ab":
            items.append((f"{SKY_DIR}/{n}_{x}.tobj", src[f"{n}_{x}.tobj"]))
            items.append((f"{SKY_DIR}/{n}_{x}.dds", src[f"{n}_{x}.dds"]))
    for n in active():
        home = src[f"{n}_a.dds"].parent
        tobj_a = src[f"{n}_a.tobj"].read_bytes()
        cache: dict = {}

        def raw(x, n=n, cache=cache):
            if x not in cache:
                b = src[f"{n}_{x}.dds"].read_bytes()
                cache[x] = b if dxgi_format(b) == RGB9E5 else (ASSETS / f"{n}_{x}.dds").read_bytes()
            return cache[x]

        def lit(x, bnd, raw=raw, cache=cache):
            key = f"{x}_{bnd}"
            if key not in cache:
                cache[key] = relight_dds(raw(x), bnd)
            return cache[key]

        def add(name, make, home=home, tobj_a=tobj_a):
            given = home / f"{name}.dds"
            if home != ASSETS and given.is_file() and (home / f"{name}.tobj").is_file():
                items.append((f"{SKY_DIR}/{name}.tobj", home / f"{name}.tobj"))
                items.append((f"{SKY_DIR}/{name}.dds", given))
                return
            items.append((f"{SKY_DIR}/{name}.tobj", lambda name=name, t=tobj_a: make_tobj(t, f"/{SKY_DIR}/{name}.dds")))
            items.append((f"{SKY_DIR}/{name}.dds", make))

        pcts = rep.get("fade_pct", FADE_STEPS)
        for t in pcts:
            add(f"{n}_f{t}", lambda t=t, raw=raw: fade_dds(raw("a"), raw("b"), t / 100.0))
        if rep.get("tod"):
            for bnd in BANDS:
                for x in "ab":
                    add(f"{n}_{x}_{bnd}", lambda x=x, bnd=bnd, lit=lit: lit(x, bnd))
                if bnd == "g":
                    for t in pcts:
                        add(f"{n}_f{t}_g", lambda t=t, lit=lit: fade_dds(lit("a", "g"), lit("b", "g"), t / 100.0))
        items.append((None, cache.clear))                       # free this pair's decoded pictures

    if rep.get("index_hd") is not None:                        # 0.74.6: the 16K sky from its data pack
        for e in ("tobj", "dds"):
            items.append((f"{SKY_DIR}/{HD_NAME}.{e}", hd_dir() / f"{HD_NAME}.{e}"))
    out.parent.mkdir(parents=True, exist_ok=True)
    k, size, z, written_files = 0, 0, None, []

    def open_volume(k):
        p = out.parent / volume_name(k) if out.name == OUT_NAME else out.with_name(out.stem + (f"_{k + 1}" if k else "") + ".scs")
        zz = zipfile.ZipFile(p.with_suffix(".tmp"), "w", zipfile.ZIP_DEFLATED, allowZip64=False)
        zz.writestr("manifest.sii", _manifest(k))
        zz.writestr("description.txt", "Generated by ATS Trucker Life: storm / tornado skies (original art) "
                                       + ("added to the game's bad weather, chosen by the app on real weather warnings."
                                          if k == 0 else f"- textures, part {k + 1}. Keep all the parts active.") + "\n")
        return p, zz

    path, z = open_volume(0)
    z.writestr(BAD, text)
    size = len(text)
    vols = [path]
    for arc, srcx in items:
        if arc is None:
            srcx()
            continue
        data = srcx.read_bytes() if isinstance(srcx, Path) else srcx()
        if size + len(data) > VOLUME_MAX and arc.endswith(".dds"):    # (raw size: a safe bound when packed too)
            z.close()
            written_files.append(path)
            k += 1
            path, z = open_volume(k)
            vols.append(path)
            size = 0
        if arc.endswith(".dds") and not rep.get("compress", True):
            z.writestr(arc, data, compress_type=zipfile.ZIP_STORED)
            size += len(data)
        else:
            z.writestr(arc, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
            size += z.getinfo(arc).compress_size
    z.close()
    written_files.append(path)
    from .mod_sources import replace_file
    for p in written_files:
        replace_file(p.with_suffix(".tmp"), p)
    for extra in out.parent.glob(OUT_NAME.replace(".scs", "_*.scs")):     # fewer volumes than last time
        if extra not in written_files:
            try:
                extra.unlink()
            except OSError:
                pass
    rep["volumes"] = [p.name for p in written_files]
    return written_files


RGB9E5, BC6H_UF16 = 67, 95


def relight(rgb, v, bnd: str, u=None):
    """0.73.12: the day picture -> the same sky at another time of day (float RGB; v = 0 zenith .. ~0.98 horizon,
    u = 0..1 round). Pointwise and linear per texel, so A and B stay identical outside the funnel and a step relit =
    the relit step. 0.73.13 (measured on 54 vanilla skies): the sun is at u = 0.5 for a rising AND a
    setting sun (the engine turns the dome after the sun) and the horizon at v ~ 0.981 - the low-sun glow goes there."""
    import numpy as np
    lum = (rgb * np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)).sum(-1, keepdims=True)

    def desat(k):
        return lum + (rgb - lum) * (1.0 - k)

    if bnd == "n":
        return desat(0.6) * 0.03 * np.array([0.75, 0.85, 1.3], dtype=np.float32)
    if bnd == "t":
        return desat(0.35) * 0.15 * np.array([0.8, 0.88, 1.2], dtype=np.float32)
    if bnd == "g":
        h = np.clip((v - 0.55) / 0.43, 0.0, 1.0)
        h = (h * h * (3.0 - 2.0 * h))[..., None]                      # 0 high up .. 1 at the horizon
        around = (np.array([1.03, 0.97, 0.93], dtype=np.float32) * (1 - h)
                  + np.array([1.12, 0.95, 0.82], dtype=np.float32) * h)
        if u is None:
            return rgb * 0.55 * around
        d = np.abs(((u - 0.5) + 0.5) % 1.0 - 0.5)                     # turns from the sun (0 .. 0.5)
        sun = (np.exp(-(d / 0.13) ** 2)[..., None] * h).astype(np.float32)   # under the cloud base, the sun's side
        warm = around * (1 - sun) + np.array([1.7, 1.05, 0.5], dtype=np.float32) * sun
        return rgb * 0.55 * warm
    return rgb


def relight_dds(dds: bytes, bnd: str) -> bytes:
    """An RGB9E5 sky DDS (every mip) relit for a time of day."""
    import numpy as np
    h0, w0 = struct.unpack_from("<2I", dds, 12)
    off = data_offset(dds)
    tex = np.frombuffer(dds, dtype=np.uint32, offset=off)
    rows, cols, i = [], [], 0
    while i < tex.size:                                          # each mip: its texels' place (v down, u round)
        lvl = len(rows)
        w, h = max(1, w0 >> lvl), max(1, h0 >> lvl)
        n = min(w * h, tex.size - i)
        rows.append(np.repeat((np.arange(h, dtype=np.float32) + 0.5) / h, w)[:n])
        cols.append(np.tile((np.arange(w, dtype=np.float32) + 0.5) / w, h)[:n])
        i += n
        if w == 1 and h == 1:
            break
    v, u = np.concatenate(rows), np.concatenate(cols)
    out = tex.copy()
    m = v.size
    out[:m] = rgb9e5_encode(relight(rgb9e5_decode(tex[:m]), v, bnd, u))
    return dds[:off] + out.tobytes()


def dxgi_format(dds: bytes) -> int:
    """The DXGI format of a DDS: from the DX10 header, or RGB9E5 for the game's own legacy 32-bit header (bit masks
    ff800000 / 007fc000 / 00003fe0 / 1f - how SCS marks it; the texels are plain RGB9E5). 0 = unknown."""
    if len(dds) < 128 or dds[:4] != b"DDS ":
        return 0
    if dds[84:88] == b"DX10":
        return struct.unpack_from("<I", dds, 128)[0] if len(dds) >= 148 else 0
    bits, r, g, b, a = struct.unpack_from("<5I", dds, 88)
    return RGB9E5 if (bits, r, g, b, a) == (32, 0xFF800000, 0x007FC000, 0x00003FE0, 0x1F) else 0


def data_offset(dds: bytes) -> int:
    return 148 if dds[84:88] == b"DX10" else 128


def rgb9e5_decode(v):
    """uint32 RGB9E5 texels -> float32 (..., 3) linear RGB."""
    import numpy as np
    v = np.asarray(v, dtype=np.uint32)
    scale = np.exp2((v >> 27).astype(np.float32) - 24.0)
    return np.stack([(v & 511), (v >> 9) & 511, (v >> 18) & 511], axis=-1).astype(np.float32) * scale[..., None]


def rgb9e5_encode(rgb):
    """float (..., 3) linear RGB -> uint32 RGB9E5 (the D3D shared-exponent rule)."""
    import numpy as np
    c = np.clip(np.asarray(rgb, dtype=np.float64), 0.0, 65408.0)
    m = c.max(axis=-1)
    e = np.maximum(-16, np.floor(np.log2(np.maximum(m, 1e-30)))).astype(np.int64) + 16
    denom = np.exp2(e - 24.0)
    bump = np.floor(m / denom + 0.5) >= 512
    e = np.where(bump, e + 1, e)
    denom = np.exp2(e - 24.0)
    q = np.clip(np.floor(c / denom[..., None] + 0.5), 0, 511).astype(np.uint32)
    return (q[..., 0] | (q[..., 1] << 9) | (q[..., 2] << 18) | (e.astype(np.uint32) << 27)).astype(np.uint32)


def fade_dds(a: bytes, b: bytes, t: float) -> bytes:
    """A step t (0..1) from sky A to its twin B, every mip: A's header + A + t(B - A) in linear light. Texels that
    are the same in A and B (everything outside the funnel) are copied as they are."""
    import numpy as np
    if dxgi_format(a) != RGB9E5:
        raise RuntimeError("the gradual steps can be made only from RGB9E5 skies")
    h = data_offset(a)
    if len(a) != len(b) or a[:h] != b[:h]:
        raise RuntimeError("A and B are not the same format / size")
    ta = np.frombuffer(a, dtype=np.uint32, offset=h)
    tb = np.frombuffer(b, dtype=np.uint32, offset=h)
    out = ta.copy()
    d = ta != tb
    ca, cb = rgb9e5_decode(ta[d]), rgb9e5_decode(tb[d])
    out[d] = rgb9e5_encode(ca + (cb - ca) * float(t))
    return a[:h] + out.tobytes()


def make_tobj(template: bytes, dds_path: str) -> bytes:
    """A tobj like the template (same flags) pointing at another .dds: the path is at 0x30, its length (u64) at 0x28."""
    import struct as _s
    p = dds_path.encode("ascii")
    return template[:0x28] + _s.pack("<Q", len(p)) + p


def remove(mods: Path = MODS) -> bool:
    gone = False
    for f in list(Path(mods).glob(OUT_NAME.replace(".scs", "*.scs"))):
        try:
            f.unlink()
            gone = True
        except OSError:
            pass
    _drop_old_part(mods)
    return gone


def _drop_old_part(mods: Path = MODS) -> None:
    """Up to 0.73.13 the skies were a part of the app's one bundle: take them out of it (once)."""
    if Path(mods) != MODS:
        return
    from . import mod_bundle
    old = mod_bundle.parts_dir() / OUT_NAME
    if old.is_file():
        try:
            old.unlink()
        except OSError:
            return
        mod_bundle.merge(MODS)


def _part(mods: Path = MODS) -> Path:
    return Path(mods) / OUT_NAME


_BUILDING = threading.Lock()        # 0.73.25: one build at a time - two used the same .tmp (WinError 2 on the rename)


class Busy(RuntimeError):
    """Another sky build is still running."""


def apply(mods: Path = MODS, base_text: str | None = None, last_sig: str | None = None, folder=None,
          steps: tuple = FADE_STEPS, tod: bool = True, compress: bool = True, light=None, only_folder: bool = False) -> dict:
    """Build; write only when it differs from the last written one (or the part is missing). rep['written'].
    Raises Busy while another build runs (the automatic one after a setting change + the Build button)."""
    if not _BUILDING.acquire(blocking=False):
        raise Busy("a sky build is already running")
    global _ONLY
    try:
        mine = own_pairs(folder) if folder and only_folder else []
        _ONLY = tuple(mine) or None
        return _apply(mods, base_text, last_sig, folder, steps, tod, compress, light)
    finally:
        _ONLY = None
        _BUILDING.release()


def _apply(mods, base_text, last_sig, folder, steps, tod, compress=True, light=None) -> dict:
    hd = hd_present()
    text, rep = build(base_text, steps, tod, hd, light)
    src = files(folder)
    mine = own_pairs(folder) if folder else []
    rep["textures"] = ("bundled 4k" if not mine else f"{folder} - only its {len(mine)} pairs" if _ONLY
                       else f"{folder} ({len(mine)}/{len(PAIRS)} pairs), the rest bundled 4k")
    stamp = "".join(f"{p}:{p.stat().st_size}:{int(p.stat().st_mtime)}|" for p in (src[n] for n in FILES if n.endswith(".dds")))
    stamp += f"only:{','.join(_ONLY) if _ONLY else '-'}|"
    if hd:
        f = hd_dir() / f"{HD_NAME}.dds"
        stamp += f"hd:{f.stat().st_size}:{int(f.stat().st_mtime)}|"
    rep["sig"] = hashlib.sha1(f"{rep['sig']}|{stamp}|z{int(bool(compress))}".encode("utf-8")).hexdigest()[:16]
    rep["compress"] = bool(compress)
    out = _part(mods)
    _drop_old_part(mods)
    rep["written"] = False
    if rep["sig"] != last_sig or not out.is_file():
        write(text, rep, out, folder)
        rep["written"] = True
    else:
        rep["volumes"] = sorted(p.name for p in Path(mods).glob(OUT_NAME.replace(".scs", "*.scs")))
    return rep


# -- which sky the app wants -------------------------------------------------------------------------------------------
def wanted(tornado: bool, storm: bool, raining: bool) -> str | None:
    """'b' (tornado), 'a' (storm) or None (the game's own sky). Only while the game has bad weather (mode 1):
    in good weather the same index would pick a fair-weather sky of the nice profile."""
    if not raining:
        return None
    if tornado:
        return "b"
    if storm:
        return "a"
    return None


def nice_counts() -> tuple[int, int | None]:
    """(fewest, most) sky variations of the nice-weather profiles, as the game sees nice.sii (mods included);
    (1, None) when none is found. 2026-11-10: the most - an index at or above it is never a nice sky the game picked."""
    from .mod_sources import effective
    _src, text, _r = effective("def/climate/default/nice.sii", own=("zz_trucker_life",))
    counts = [len(_arrays(m.group(3)).get("skybox_texture", [])) for m in _PROFILE.finditer(text or "")]
    counts = [c for c in counts if c > 0]
    return (min(counts), max(counts)) if counts else (1, None)


def nice_min() -> int:
    """0.73.5: the fewest sky variations any nice-weather profile has, as the game sees nice.sii (mods included).
    Our skies are bad-weather variations 10+; when the game turns nice while one of them is held, every nice profile
    must get an index it has - else (32 here in some profiles, 7 in others) the game blends two different skies."""
    return nice_counts()[0]

