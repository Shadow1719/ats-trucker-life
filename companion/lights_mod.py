"""0.56: longer traffic lights - every light cycle of the game, its DLCs and map mods stretched by one factor.

The game's lights are `tr_semaphore_profile` units in def/world/semaphore_profile*.sii (def.scs, each DLC's own file,
map mods' files, e.g. Coast to Coast's semaphore_profile.caribmap.sii). Each light has
`interval: (green, yellow, red, red_yellow)` and `cycle` = when its sequence starts; all lights of a profile share
one period (most often 68 or 84 s). Workshop 2164516577 "Extended Traffic Light Timing" adds about 6 s of green by
hand and ships copies of the files for one game version (its 1.61 pack lacks 29 of the 1.60 profiles).

Here every profile is stretched by the factor f, computed from the player's own files:

* the whole cycle x f (period, every start time, every green) - the order of the phases is kept, so two greens
  that never met cannot meet now, whichever way the game reads the start times;
* yellow and red-yellow keep their real length (4 s stays 4 s): yellow ends where the stretched yellow would end,
  the time it gives back goes to green; red takes the rest of the period;
* the all-red clearance grows with f (2 s -> 2.6 s at 1.3): never shorter than the game's.

Left alone: rail crossings / gates (any `barrier_*` light), blinkers and odd timings (green under 3 s, yellow over
6 s, no period). Values are changed where they stand (comments, array lengths and order as the game wrote them). A
profile that only inherits keeps inheriting; one that is left alone while the parent it inherits from is stretched
(or the other way round) gets its own timing written into it.

Output: zz_trucker_life_lights.scs, ABOVE Extended Traffic Light Timing (or with it off) and above the map mods.

    python -m companion.lights_mod [--factor 1.3] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from companion.game_files import ATS, MODS, Source  # noqa: E402

OUT_NAME = "zz_trucker_life_lights.scs"
FOLDER = "def/world"
PATTERN = re.compile(r"^def/world/semaphore_profile(\.[^/]+)?\.sii$", re.I)
FACTOR_LIMITS = (1.0, 2.0)
DEFAULT_FACTOR = 1.3
WORKSHOP_ETLT = "2164516577"

UNIT_RE = re.compile(r"^[ \t]*tr_semaphore_profile\s*:\s*(\S+)[^{]*\{", re.M)
ARR_RE = re.compile(r"^[ \t]*(interval|cycle|type)(\[\d*\])?\s*:\s*([^#\n]*)", re.M)


# --- parsing ---------------------------------------------------------------------------------------------------------
def _arrays(body: str) -> dict:
    """{'interval': [...], 'cycle': [...], 'type': [...]} of what THIS unit sets itself (absent key = inherited)."""
    out: dict[str, list] = {}
    for m in ARR_RE.finditer(body):
        key, idx, val = m.group(1), m.group(2), m.group(3).strip()
        arr = out.setdefault(key, [])
        if idx is None:                                      # "cycle: 19" = the length
            try:
                n = int(float(val))
            except ValueError:
                continue
            del arr[n:]
            arr += [None] * (n - len(arr))
            continue
        if key == "interval":
            nums = re.findall(r"[-\d.]+", val)
            if len(nums) != 4:
                continue
            v = tuple(float(x) for x in nums)
        elif key == "cycle":
            try:
                v = float(val)
            except ValueError:
                continue
        else:
            v = val.strip('"')
        if idx == "[]":
            arr.append(v)
        else:
            i = int(idx[1:-1])
            arr += [None] * (i + 1 - len(arr))
            arr[i] = v
    return out


def parse_units(text: str) -> list[dict]:
    """Every profile of one file: name, (start, end) of its body in the text, parent, own arrays."""
    out = []
    for m in UNIT_RE.finditer(text):
        end = text.find("\n}", m.end())
        body = text[m.end():end]
        inh = re.search(r"^\s*inherited\s*:\s*(\S+)", body, re.M)
        out.append({"name": m.group(1), "span": (m.end(), end), "parent": inh.group(1) if inh else None,
                    "own": _arrays(body)})
    return out


# --- the stretch -----------------------------------------------------------------------------------------------------
def _r(x: float) -> float:
    return round(x + 0.0, 2)


def stretch_interval(iv: tuple, f: float) -> tuple:
    g, y, r, ry = iv
    period = _r((g + y + r + ry) * f)
    g2 = _r(g * f + y * (f - 1)) if g > 0 else 0.0
    return g2, y, _r(period - g2 - y - ry), ry


def stretch(intervals: list[tuple], cycles: list[float], f: float) -> tuple[list[tuple], list[float]]:
    """Element by element (so a line can be changed where it stands): every value depends only on itself and f."""
    return [stretch_interval(iv, f) for iv in intervals], [_r(c * f) for c in cycles]


def why_skip(eff: dict) -> str | None:
    types, iv = eff.get("type") or [], eff.get("interval") or []
    if any(t and "barrier" in str(t) for t in types):
        return "barrier"
    if not iv or any(x is None for x in iv) or any(x is None for x in eff.get("cycle") or []):
        return "no timing"
    if all(sum(x) <= 0 for x in iv):
        return "no period"
    for g, y, r, ry in iv:                                     # an all-zero slot (an unused light) stays zero
        if 0 < g < 3 or y > 6 or ry > 6:
            return "blinker / odd timing"
    return None


def owner(name: str, units: dict, key: str, seen=()) -> str | None:
    """The profile whose own lines give `name` its `key` (itself or the nearest parent that sets it)."""
    u = units.get(name)
    if u is None or name in seen:
        return None
    if key in u["own"]:
        return name
    return owner(u["parent"], units, key, seen + (name,)) if u["parent"] else None


def effective(name: str, units: dict, key: str) -> list | None:
    o = owner(name, units, key)
    return units[o]["own"][key] if o else None


def plan(files: dict[str, str], f: float) -> tuple[dict[str, dict], dict]:
    """{unit: {"stretch": bool, "append": {key: values}}} and a report. files = {path: text}, in load order.

    stretch = change the unit's own interval / cycle lines in place; append = a key the unit inherits but must
    write itself, because it and the parent that sets it do not agree on stretching (e.g. a barrier child)."""
    units = {}
    for path, text in files.items():
        for u in parse_units(text):
            u["file"] = path
            units[u["name"]] = u                              # a later archive redefines: the last one counts
    eff = {n: {k: effective(n, units, k) for k in ("interval", "cycle", "type")} for n in units}
    go = {n: why_skip(eff[n]) is None for n in units}
    target, rep = {}, {"factor": f, "stretched": 0, "left": {}, "written_into_child": 0}
    for n, u in units.items():
        reason = why_skip(eff[n])
        if reason and (eff[n]["interval"] or eff[n]["cycle"]):
            rep["left"][reason] = rep["left"].get(reason, 0) + 1
        own = [k for k in ("interval", "cycle") if k in u["own"]]
        append = {}
        for k in ("interval", "cycle"):
            o = owner(n, units, k)
            if k in own or o is None or go[o] == go[n]:
                continue
            vals = eff[n][k]
            if go[n]:
                vals = stretch(vals, [], f)[0] if k == "interval" else stretch([], vals, f)[1]
            append[k] = vals
        if (go[n] and own) or append:
            target[n] = {"stretch": go[n] and bool(own), "append": append}
            rep["stretched"] += go[n]
            rep["written_into_child"] += bool(append)
    return target, rep


def _fmt(x: float) -> str:
    s = f"{x:.2f}".rstrip("0")
    return s + "0" if s.endswith(".") else s


def _line(m, f: float) -> str:
    key, idx, val = m.group(2), m.group(3), m.group(4)
    if idx is None:                                            # the length line stays as the game wrote it
        return m.group(0)
    if key == "interval":
        nums = re.findall(r"[-\d.]+", val)
        if len(nums) != 4:
            return m.group(0)
        new = "(" + ", ".join(_fmt(x) for x in stretch_interval(tuple(float(x) for x in nums), f)) + ")"
    else:
        try:
            new = _fmt(_r(float(val) * f))
        except ValueError:
            return m.group(0)
    return f"{m.group(1)}{new}{m.group(5)}"


LINE_RE = re.compile(r"^([ \t]*(interval|cycle)(\[\d*\])?\s*:\s*)([^#\n]*?)([ \t]*(#[^\n]*)?)$", re.M)


def rewrite(text: str, target: dict[str, dict], f: float) -> tuple[str, int]:
    """The file with the targeted units changed: own interval / cycle values stretched where they stand (comments,
    lengths and order kept), inherited keys that must be written appended. Everything else as it was."""
    out, last, n = [], 0, 0
    for u in parse_units(text):
        t = target.get(u["name"])
        if t is None:
            continue
        a, b = u["span"]
        body = text[a:b]
        if t["stretch"]:
            body = LINE_RE.sub(lambda m: _line(m, f), body)
        if t["append"]:
            lines = ["", "\t# ATS Trucker Life: written here, the parent's lights are timed differently"]
            for k, vals in t["append"].items():
                lines.append(f"\t{k}: {len(vals)}")
                lines += [f"\t{k}[{i}]: " + ("(" + ", ".join(_fmt(x) for x in v) + ")" if k == "interval" else _fmt(v))
                          for i, v in enumerate(vals)]
            body = body.rstrip() + "\n".join(lines) + "\n"
        out += [text[last:a], body]
        last, n = b, n + 1
    out.append(text[last:])
    return "".join(out), n


# --- sources ---------------------------------------------------------------------------------------------------------
def is_map(src) -> bool:
    """0.73.66: an archive with map sectors (map/*.mbd) is a map mod - its light profiles are the map's own."""
    try:
        return any(x.lower().endswith(".mbd") for x in src.list("map"))
    except Exception:  # noqa: BLE001
        return False


def workshop_maps(ats: Path = ATS) -> list[Path]:
    """0.73.66: the ACTIVE Workshop map mods (the item id is in game.log.txt's active list)."""
    from companion.game_files import active_mods
    from companion.mod_sources import close_source
    from companion.physics_mod import workshop_dirs
    active = active_mods() or set()
    out = []
    for w in workshop_dirs(ats):
        for item in sorted(x for x in w.iterdir() if x.is_dir() and x.name in active):
            for p in sorted(item.rglob("*.scs")) + sorted(item.rglob("*.zip")):
                src = None
                try:
                    src = Source(p)
                    if is_map(src):
                        out.append(p)
                except Exception:  # noqa: BLE001 - unreadable: skipped
                    continue
                finally:
                    close_source(src)
    return out


def sources(ats: Path = ATS, mods: Path = MODS) -> dict[str, tuple[str, str]]:
    """{file path: (archive, text)} of every semaphore_profile*.sii of the game, the DLCs and the active map mods,
    local and (0.73.66) Workshop (the last archive that has a path wins, like the game)."""
    from companion.game_files import archive_paths
    from companion.mod_sources import close_source
    out = {}
    try:
        ws = workshop_maps(ats)
    except OSError:
        ws = []
    for p in archive_paths(ats, mods, only_active=True) + ws:
        src = None
        try:
            src = Source(p)
            for path in src.list(FOLDER):
                if PATTERN.match(path):
                    t = src.read(path)
                    if t:
                        out[path] = (p.name, t)
        except Exception:  # noqa: BLE001 - unreadable DLC / mod: skipped, its lights stay as they are
            continue
        finally:
            close_source(src)
    return out


def build(f: float = DEFAULT_FACTOR, srcs: dict[str, tuple[str, str]] | None = None) -> tuple[dict[str, str], dict]:
    lo, hi = FACTOR_LIMITS
    f = round(max(lo, min(hi, float(f))), 2)
    srcs = srcs if srcs is not None else sources()
    if not srcs:
        raise RuntimeError("no semaphore_profile*.sii found (game folder?)")
    target, rep = plan({p: t for p, (_, t) in srcs.items()}, f)
    files = {}
    for path, (arch, text) in srcs.items():
        new, n = rewrite(text, target, f)
        if n:
            files[path] = new
    rep["files"] = {p: srcs[p][0] for p in files}
    return files, rep


def other_mods(mods: Path = MODS, ats: Path = ATS) -> list[str]:
    """Mods that replace light profiles and are not map mods (e.g. Workshop 2164516577): off, or BELOW ours."""
    from companion.game_files import MAP_MODS
    from companion.physics_mod import workshop_dirs
    found = []
    roots: list[tuple[Path, Path | None]] = []
    if mods.is_dir():
        roots += [(p, None) for p in sorted(mods.glob("*.scs")) + sorted(mods.glob("*.zip"))
                  if not any(k in p.name.lower().replace("-", "_") for k in MAP_MODS)]
    for w in workshop_dirs(ats):
        roots += [(p, w) for p in sorted(w.rglob("*.scs")) + sorted(w.rglob("*.zip"))]
        for p in w.rglob("semaphore_profile*.sii"):            # unpacked
            found.append(f"Workshop {p.relative_to(w).parts[0]}")
    for p, w in roots:
        if p.name.lower().startswith("zz_trucker_life"):
            continue
        try:
            src = Source(p)
            if any(PATTERN.match(x) for x in src.list(FOLDER)) and not (w is not None and is_map(src)):
                found.append(f"Workshop {p.relative_to(w).parts[0]}" if w is not None else p.name)
        except Exception:  # noqa: BLE001
            continue
    return sorted(set(found))


MOD_ICON = Path(__file__).resolve().parent / "assets" / "mod_icon.jpg"
MANIFEST = """SiiNunit
{{
mod_package : .package_name
{{
	package_version: "1.0"
	display_name: "ATS Trucker Life - Longer lights (x{f})"
	author: "ATS Trucker Life"
	icon: "mod_icon.jpg"
	category[]: "ai_traffic"
	description_file: "description.txt"
}}
}}
"""


def write(files: dict[str, str], rep: dict, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        if MOD_ICON.is_file():
            z.write(MOD_ICON, "mod_icon.jpg")
        z.writestr("manifest.sii", MANIFEST.format(f=f"{rep['factor']:g}"))
        z.writestr("description.txt", "Generated by ATS Trucker Life from the game / DLC / map mod files below.\n"
                                      "Put it ABOVE Extended Traffic Light Timing and the map mods.\n"
                                      + json.dumps({k: v for k, v in rep.items() if k != "files"}, indent=1) + "\n"
                                      + "\n".join(f"{p} <- {a}" for p, a in rep["files"].items()))
        for path, text in files.items():
            z.writestr(path, text)
    from companion.mod_sources import replace_file
    replace_file(tmp, out)
    from companion.mod_bundle import written
    return written(out)


def remove(mods: Path = MODS) -> bool:
    from companion.mod_bundle import removed           # 0.69: one bundle (mod_bundle.py)
    return removed(mods, OUT_NAME)


def apply(f: float = DEFAULT_FACTOR, mods: Path = MODS, srcs=None):
    """The Settings button: factor 1.0 removes our mod (the game's lights), anything else (re)writes it."""
    if float(f) <= 1.0:
        return None, {"factor": 1.0, "removed": remove(mods)}
    files, rep = build(f, srcs)
    if srcs is None:                                       # 0.73.66: rebuilt by itself when the game changes
        from companion.game_files import game_signature
        rep["signature"] = game_signature()
    return write(files, rep, _part(mods)), rep


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--factor", type=float, default=DEFAULT_FACTOR)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if a.dry_run:
        print(json.dumps(build(a.factor)[1], indent=1))
        return 0
    path, rep = apply(a.factor)
    print(json.dumps(rep, indent=1), path or "")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


def _part(mods: Path = MODS) -> Path:
    from companion.mod_bundle import part
    return part(mods, OUT_NAME)
