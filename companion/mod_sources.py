"""0.46.1: the EFFECTIVE version of a shared def file, merged from the game and every active mod that ships it.

Our generated mods (parking, traffic) replace a whole file (unit/hookup/parked_vehicle.sii,
def/world/traffic_rules_spawn.sui, def/traffic_data.sii). Built from the game's own copy only, they dropped the units
other mods add there (Real Traffic Density's extra spawn rules, a map mod's parked-vehicle kinds); roads and lanes
that reference those units then point at nothing, and the game crashed when it spawned the player for a quick job
(a test PC, 2026-10-11 22:22, 88 mods).

So: collect every version of the file (game archives in load order, then each active mod - local mod folder and
Steam Workshop, archives and unpacked folders), and merge them unit by unit: a mod's unit replaces the game's unit
of the same name, units only a mod has are kept. The result has every unit any of them defines. When the active mod
list is unknown (no game.log yet), every mod found counts.
"""
from __future__ import annotations

import re
from pathlib import Path

from .game_files import ATS, MODS, Source

UNIT = re.compile(r"^([ \t]*)(\w+)\s*:\s*([\w.]+)[^{\n]*\n?\s*\{(.*?)\n\1\}", re.S | re.M)


def _active() -> set[str] | None:
    try:
        from .game_files import active_mods
        return active_mods()
    except Exception:  # noqa: BLE001 - unknown = all
        return None


def only_active(labels) -> list[str]:
    """0.64.1: of the mod names the app shows ("Workshop 2164516577", "workshop 123/pack.zip", "x.scs"), only those
    active in the last game session. The merge still reads every installed mod (safety), but a warning about a mod
    that is off - or a Workshop item Steam left on disk after unsubscribing - was only noise (the player has none).
    Unknown active list (no game.log): all of them."""
    active = _active()
    labels = list(labels)
    if active is None:
        return labels
    out = []
    for lab in labels:
        m = re.match(r"(?i)\s*workshop\s+(\d+)", lab)
        if m:
            if workshop_package(m.group(1)) in active or m.group(1) in active:
                out.append(lab)
        elif Path(lab.split("/")[-1].strip()).stem.lower() in active:
            out.append(lab)
    return out


def workshop_package(mod_id: str) -> str:
    """Steam Workshop id -> the package name game.log uses (mod_workshop_package.<16 hex digits>)."""
    try:
        return f"mod_workshop_package.{int(mod_id):016x}".lower()
    except ValueError:
        return ""


def game_minor(ats: Path = ATS) -> str:
    """"160" for 1.60.x: from version.scs (version.sii: version: "1.60.1.8"), else from game.log; "" unknown."""
    try:
        t = Source(ats / "version.scs").read("version.sii") or ""
        m = re.search(r'version:\s*"(\d+)\.(\d+)', t)
        if m:
            return f"{m.group(1)}{int(m.group(2)):02d}"
    except Exception:  # noqa: BLE001
        pass
    try:
        log = (Path.home() / "Documents" / "American Truck Simulator" / "game.log.txt").read_text(errors="replace")
        m = re.search(r"\b1\.(\d{2})\.\d+\.\d+", log)
        return f"1{m.group(1)}" if m else ""
    except OSError:
        return ""


def _pick_version(paths: list[Path], game_minor: str) -> list[Path]:
    """A Workshop mod ships one package per game version: prefer the one for this version, else universal/latest."""
    exact = [p for p in paths if game_minor and game_minor in p.name]
    if exact:
        return exact[-1:]
    generic = [p for p in paths if p.stem.lower() in ("universal", "latest", "universal_content")]
    return generic[-1:] or paths[-1:]


def mod_packages(mods: Path = MODS, ats: Path = ATS, own: tuple[str, ...] = ()) -> list[tuple[str, Path]]:
    """(name, archive or folder) of EVERY installed mod package (local mod folder + Workshop), ours left out.

    0.46.3: not only the "active" ones. The active list comes from game.log, which at app start belongs to the last
    session or to another profile (a test PC 23:15: Real Traffic Density was left out again -> dangling spawn rules ->
    crash). An extra unit of a mod that is off costs nothing; a missing one crashes the game. Mods game.log calls
    active come LAST, so where two versions of the same unit differ, the active mod's wins."""
    active = _active() or set()
    found = []
    if mods.is_dir():
        for p in sorted(mods.iterdir()):
            if p.name.lower() in own or p.suffix.lower() not in (".scs", ".zip"):
                continue
            if p.name.lower().startswith("zz_trucker_life"):    # our own generated mods are never a source
                continue
            found.append((p.stem.lower() in active, p.name, p))
    from .game_files import workshop_dirs
    minor = game_minor(ats)
    for w in workshop_dirs(ats):
        for d in sorted(p for p in w.iterdir() if p.is_dir()):
            cands = sorted(p for p in d.iterdir()
                           if (p.is_dir() and (p / "manifest.sii").is_file() or p.is_dir() and any(p.glob("def")))
                           or p.suffix.lower() in (".scs", ".zip"))
            for c in _pick_version(cands, minor):
                found.append((workshop_package(d.name) in active, f"workshop {d.name}/{c.name}", c))
    found.sort(key=lambda t: t[0])                 # stable: inactive first, active last (they win)
    return [(name, path) for _, name, path in found]


def _read(pkg: Path, path: str) -> str | None:
    if pkg.is_dir():
        f = pkg / path
        try:
            return f.read_text(encoding="utf-8", errors="replace") if f.is_file() else None
        except OSError:
            return None
    try:
        key = (str(pkg), pkg.stat().st_mtime, path)
    except OSError:
        return None
    if key in _READ:                          # remember what was read, never keep the archive open
        return _READ[key]
    src = None
    try:
        src = Source(pkg)
        text = src.read(path)
    except Exception:  # noqa: BLE001 - unreadable archive: not a source
        text = None
    finally:
        close_source(src)
    _READ[key] = text
    return text


# 0.47.3: 0.46.2 kept every archive OPEN in a cache. On Windows an open file cannot be replaced, so after the parking
# build had read zz_trucker_life_traffic.scs the traffic rebuild failed with "Access is denied" and the old, crashing
# file stayed (a test PC 2026-10-12). Now only the text is cached and every archive is closed right after reading.
_READ: dict = {}


def close_source(src) -> None:
    """Close the file handles a Source holds (ZipFile, or the HashFS file object)."""
    if src is None:
        return
    if hasattr(src, "close"):                    # 0.68: a lazy Source closes only what it opened
        src.close()
        return
    for obj in (getattr(src, "zip", None), getattr(getattr(src, "hfs", None), "f", None)):
        try:
            if obj is not None:
                obj.close()
        except Exception:  # noqa: BLE001
            pass


def versions(path: str, ats: Path = ATS, mods: Path = MODS, own: tuple[str, ...] = ()) -> list[tuple[str, str]]:
    """Every version of `path`: the game's (last archive that has it), then each active mod's."""
    from .game_files import game_archives
    out, game = [], None
    for p in game_archives(ats):
        t = _read(p, path)
        if t:
            game = (p.name, t)
    if game:
        out.append(game)
    for name, pkg in mod_packages(mods, ats, own):
        t = _read(pkg, path)
        if t:
            out.append((name, t))
    return out


def active_order(docs: Path) -> list[str] | None:
    """0.74.23.41 (an audit): the active mods of the profile played last, HIGHEST priority first, as package
    names ("zeemods.physics_mod_v1.5", "mod_workshop_package.00000000e01ba2f2"). profile.sii active_mods[]: index 0 is
    the top of the Mod Manager. None when unknown (no profile, or profile.sii not plaintext-readable)."""
    try:
        from .game_calendar import active_profile
        from .profile_config import _mods, _payload
        prof = active_profile(docs)
        if prof is None:
            return None
        mods = _mods(_payload((Path(prof["path"]) / "profile.sii").read_bytes()))
    except Exception:  # noqa: BLE001 - unknown, never a guess
        return None
    if mods is None:
        return None
    return [m.split("|")[0].strip().lower() for m in mods]


def package_name(label: str, path: Path) -> str:
    """The name the game gives a package found by mod_packages: the file stem, or the Workshop item's package."""
    m = re.match(r"workshop (\d+)/", label)
    return workshop_package(m.group(1)) if m else path.stem.lower()


def whole_file(path: str, mods: Path = MODS, ats: Path = ATS) -> tuple[str, str, str]:
    """(source label, text, how it was chosen) for a file the game takes WHOLE from one package (no unit merge):
    the highest-priority ACTIVE mod that ships it, else the game's own.

    How: "profile order" (read from the profile), "active, order unknown" (game.log says which are on, not their
    order: the last found wins), "active list unknown" (neither readable: every installed mod counts, the last wins)
    or "game" (no active mod ships it). A mod that is installed but off is never a base when the list is known."""
    cands = [(n, p) for n, p in mod_packages(mods, ats) if _read(p, path)]
    order = active_order(mods.parent)
    if order is not None:
        rank = {name: i for i, name in enumerate(order)}
        live = sorted((c for c in cands if package_name(*c) in rank), key=lambda c: rank[package_name(*c)])
        if live:
            return live[0][0], _read(live[0][1], path) or "", "profile order"
    else:
        try:
            from .game_files import active_mods
            active = active_mods(mods.parent / "game.log.txt")
        except Exception:  # noqa: BLE001
            active = None
        if active is not None:
            live = [c for c in cands if package_name(*c) in active
                    or (re.match(r"workshop (\d+)/", c[0]) and re.match(r"workshop (\d+)/", c[0]).group(1) in active)]
            if live:
                return live[-1][0], _read(live[-1][1], path) or "", "active, order unknown"
        elif cands:
            return cands[-1][0], _read(cands[-1][1], path) or "", "active list unknown"
    from .game_files import game_archives
    game = None
    for p in game_archives(ats):
        t = _read(p, path)
        if t:
            game = (f"{p.name} (vanilla)", t)
    return (*(game or ("def.scs (vanilla)", "")), "game")


def units(text: str) -> dict[str, str]:
    """Unit name -> its full text (class : name { ... })."""
    return {m.group(3): m.group(0) for m in UNIT.finditer(text)}


def merge(vers: list[tuple[str, str]]) -> tuple[str, dict]:
    """One file with every unit of every version (later versions replace earlier units of the same name)."""
    if not vers:
        raise RuntimeError("no version of the file found")
    vers = [(n, t.lstrip("﻿").replace("\r\n", "\n")) for n, t in vers]
    base_name, base = vers[0]
    wrapped = base.lstrip().startswith("SiiNunit")              # .sii files are wrapped, included .sui files are not
    includes = []
    for _, t in vers:
        for line in t.splitlines():
            if line.strip().startswith("@include") and line.strip() not in includes:
                includes.append(line.strip())
    merged = dict(units(base))
    order = list(merged)
    added, replaced = {}, {}
    for name, text in vers[1:]:
        for unit, body in units(text).items():
            if unit in merged:
                if merged[unit] != body:
                    replaced.setdefault(name, []).append(unit)
            else:
                order.append(unit)
                added.setdefault(name, []).append(unit)
            merged[unit] = body
    body = "\n\n".join(merged[u].strip("\n") for u in order)
    if includes:
        body = "\n".join(includes) + "\n\n" + body
    out = f"SiiNunit\n{{\n{body}\n}}\n" if wrapped else f"{body}\n"
    return out, {"sources": [n for n, _ in vers], "added": added, "replaced": replaced, "units": len(order),
                 "includes": includes}


def effective(path: str, ats: Path = ATS, mods: Path = MODS, own: tuple[str, ...] = ()) -> tuple[str, str, dict]:
    """(source description, merged text, report) of `path` as the game sees it with the active mods."""
    vers = versions(path, ats, mods, own)
    text, rep = merge(vers)
    return " + ".join(rep["sources"]), text, rep


def active_effective(path: str, ats: Path = ATS, mods: Path = MODS, own: tuple[str, ...] = ()) -> tuple[str, str, dict]:
    """0.74.23.41 (an audit): like effective, but only the ACTIVE mods lend their version - for files that are
    a set of profiles the game lists (the climate's nice / bad: the skies AND the light read them through here, so both
    start from the same weather). Lowest priority first, so the top of the Mod Manager wins a unit both define.
    Unknown active list (no game.log yet): every installed mod, as before."""
    vers = versions(path, ats, mods, own)
    if not vers:
        raise RuntimeError("no version of the file found")
    game, rest = vers[0], vers[1:]
    keep = set(only_active([n for n, _ in rest]))
    rest = [(n, t) for n, t in rest if n in keep]
    order = active_order(mods.parent)
    if order:
        rank = {name: i for i, name in enumerate(order)}

        def key(v):
            m = re.match(r"workshop (\d+)/", v[0])
            pkg = workshop_package(m.group(1)) if m else Path(v[0]).stem.lower()
            return -rank.get(pkg, len(order))
        rest.sort(key=key)
    text, rep = merge([game] + rest)
    return " + ".join(rep["sources"]), text, rep


def check_complete(out_text: str, vers: list[tuple[str, str]]) -> list[str]:
    """Unit names some version defines but our output lacks (must be empty before we write anything)."""
    have = set(units(out_text))
    return sorted({u for _, t in vers for u in units(t)} - have)


def same_content(archive: Path, files: dict[str, str]) -> bool:
    """True when the generated mod already in the mod folder has exactly these files (nothing to rewrite)."""
    import zipfile
    try:
        with zipfile.ZipFile(archive) as z:
            if "mod_icon.jpg" not in z.namelist():          # 0.55.5: built before the logo - build again once
                return False
            return all(z.read(path).decode("utf-8", "replace") == text for path, text in files.items())
    except (OSError, zipfile.BadZipFile, KeyError):
        return False


def replace_file(tmp: Path, out: Path, tries: int = 6, wait: float = 1.0) -> None:
    """tmp -> out, retrying while Windows says the old file is in use (antivirus scan, a reader closing late).
    0.47.3: before, one "Access is denied" left the old, crashing mod in place and nobody noticed."""
    import time
    for i in range(tries):
        try:
            tmp.replace(out)
            return
        except PermissionError:
            if i == tries - 1:
                raise PermissionError(f"{out.name} is in use by another program (the game, or a file manager?) - "
                                      f"the new version waits as {tmp.name}; close it and start the app again")
            time.sleep(wait)
