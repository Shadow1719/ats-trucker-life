"""0.74.26 (docs/MODULAR_BASE.md): the Base build - a folder (and a zip) that holds ONLY what Base runs.

    python tools/deploy/base_build.py --out <folder> [--zip]

* the code: exactly the modules base_main reaches (base_closure.py - every import, also inside functions); nothing
  else of companion/ is copied;
* the leak check: the build stops if a module of an addon is reached (NEVER below) or if a file outside the closure
  slipped in - a decompiled Base shows Base and nothing more;
* the files Base uses: its web pages (v6 + the map), its sounds (steps, the cab door, the radio beeps, the chime), its
  data (radio stations, climate, cities, promo links...), the radial's radio icons, the core's map tiles reader;
* its core: the -DTL_BASE build (tools/deploy/build_base_core.bat) as companion/core/TruckerLifeCore.dll - the app
  puts it into the game (core_swap.py);
* both tacho voices (the tacho_voices data pack, unpacked into assets/tacho_voices - Base downloads nothing for them);
* its own launcher (TruckerLife.bat) and its own credits (docs/BASE_THIRD_PARTY_NOTICES.md).
Compiling it (Nuitka, from base_main) comes after this step - it compiles this folder."""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import base_closure as bc  # noqa: E402

ENTRY = "companion.base_launcher"                     # the compiled entry (it runs base_main)
# modules of the addons (docs/MODULAR_BASE.md "The addon catalog"): reaching one of these = the build stops
NEVER = {
    "needs", "condition", "cab_storage", "kitchen_ui", "inventory_ui", "shop_ui", "shop_catalog", "shop_doors", "reactions",
    "think", "cb_radio", "cb_library", "cb_nas", "cutoff", "knock", "knock_ui", "knock_visit",
    "inspection", "inspect_ui", "inspect_book", "overweight", "flat_tyre", "flat_ui", "spare_tire", "maintenance",
    "road_grip", "grip_ui", "pretrip_findings", "scenes", "scenes_ui",
    "apply_expenses",                  # 0.80.0: the expense pipeline is the Framework's again (SHARED)
    "ui_api", "ui_panels", "fleet", "fleet_ui", "fleet_history",
    "fleet_snapshot", "phone_web", "screen_ui", "screen_cast",   # phone_web: Driver's needs' (paid)
    "climate_live", "desktop_ui", "ui_v5", "settings_tk", "ui_demo", "keys_ui", "cli",
} | {"actions_" + g for g in ("cb", "debug", "fleet", "law", "mechanical", "needs", "profile", "visuals")}

WEB = ("web/common", "web/v6", "web/map")
WEB_SKIP = {"fleet.js", "fleet.css"}                       # no Fleet in Base (the maintainer)
# ... and the v6 page does not ask for them (no 404, no empty Fleet section)
WEB_CUT = {"web/v6/index.html": ('<link rel="stylesheet" href="../common/fleet.css">', '<script src="../common/fleet.js"></script>',
                                 '<a data-p="fleet"></a>', '<section data-page="fleet" class="page"><div id="c_fleet"></div></section>\n')}
ASSETS = ("icon.ico", "icon.png", "logo.png", "logo_header.png", "chime.wav", "mod_icon.jpg", "sounds/steps", "sounds/cab/belt_off.wav",
          "sounds/cab/belt_on.wav", "sounds/cab/door_close.wav", "sounds/cab/door_open.wav",
          "needs/act_radio_beep.wav", "needs/act_radio_click.wav", "inventory/LICENSE-CC0.md",
          "wait_screens")                   # dev 2026-11-07: the waiting screens' pictures (LAB)
# OSS-01: no cabin_catalog.json (game and mod definitions dumped from one install) - the Framework makes its city table
# on the player's PC from the player's own game files (companion/city_table.py)
DATA = ("city_coords.json", "city_zones.json", "climate.json", "weather_hourly.json",
        "feature_levels.json", "promo.json", "radio_stations.json",
        "traffic_curves.json")              # 2026-11-06: traffic.py is shared (Game mods, Law & Road)
# the tacho voices (tools/packs/make_tacho_voices.py) - not in git (Vocalis renders, 50 MB)
TACHO_PACK = Path(os.environ.get("TL_TACHO_PACK", "C:/ade/tacho_voices-v1.datapack.zip"))
BASE_CORE = Path(os.environ.get("TL_BASE_CORE", "C:/ade/probe-build/build-base/Release/TruckerLifeCore.dll"))
# 2026-11-05: the players' README (docs/BASE_README.md), not the private repo's first-day one ("ATS Driver Expenses")
ROOT_FILES = {"docs/BASE_README.md": "README.md", "docs/BASE_THIRD_PARTY_NOTICES.md": "THIRD_PARTY_NOTICES.md"}
LAUNCHER = """@echo off
rem Trucker Life Base (0.74.26): an installed copy has its own Python next to the app (..\\runtime); a source copy
rem uses the system one.
cd /d "%~dp0"
if exist "%~dp0..\\runtime\\pythonw.exe" (
  start "" "%~dp0..\\runtime\\pythonw.exe" -m companion.base_main %*
) else (
  start "" pyw -3 -m companion.base_main %*
)
"""


# 2026-11-04: helpers two paid addons both use live in the Framework (an addon package never ships another's module)
SHARED = ("companion.radio_fx",        # the CB voice sound: the CB addon and Law & Road (the police radio)
          "companion.res",             # 0.80.0: where the Framework's / the addons' own files are (every addon uses it)
          # 0.80.0 (split audit C5): the session's expense pipeline, as before the split - the derived triggers
          # (refuel, sleep, time skip, inspection) many addons wait for, the rules, the pending store
          "companion.expense_pipeline", "companion.expense_rules", "companion.expense_store", "companion.expense_engine",
          "companion.derived_triggers", "companion.trigger_actions", "companion.trigger_engine",
          "companion.trigger_runtime",
          "companion.save_io",        # reading / writing the save: Open World and the needs addon (its cab)
          # 2026-11-05: Hours & Logbook (free) shares these with Law & Road (paid) and the Phone
          "companion.parking", "companion.waits", "companion.sleep_place", "companion.calendar_log",
          # 2026-11-06: Game mods (free) shares these with Law & Road (paid)
          "companion.lights_mod", "companion.parking_mod", "companion.traffic", "companion.traffic_mod",
          # 2026-11-06: Real Economy (free) shares the ledger with the CB, the expense rules' form, the accessories and
          # the save writer with the needs addon, the save's unlocks with Open World
          "companion.ledger", "companion.accessories", "companion.rules_form", "companion.save_editor_v2.actuator",
          "companion.save_fields", "companion.save_slot_tools", "companion.save_unlocks")


def modules() -> list[str]:
    seen = bc.closure([ENTRY, *SHARED])
    bad = sorted(m for m in seen if m.split(".")[-1] in NEVER)
    if bad:
        why = "\n".join(f"  {m}: " + " > ".join(bc.chain(seen, m)) for m in bad)
        raise SystemExit("LEAK: Base reaches addon modules - nothing built:\n" + why)
    return sorted(seen)


def addon_modules(fw: list[str] | None = None) -> dict[str, list[str]]:
    """0.74.26 (docs/FRAMEWORK.md): each free addon's own modules - what its mixins reach that the Framework does not.
    Stops on a leak (an addon reaching a paid module) or on a module two addons would both ship (it belongs in the
    Framework then)."""
    sys.path.insert(0, str(ROOT))
    from companion import modules as mm
    fw = set(fw if fw is not None else modules())
    out, owner = {}, {}
    for m in mm.MODULES:
        if not m.removable or m.tier != "base":
            continue
        # 0.80.0 (split audit): its listed files too - a module loaded by name (phone_web) is reached that way only
        seen = bc.closure([f"companion.{spec.split('.')[0]}" for spec in m.mixins] +
                          [f"companion.{f}" for f in m.files if bc.module_file(f"companion.{f}")])
        bad = sorted(x for x in seen if x.split(".")[-1] in NEVER)
        if bad:
            raise SystemExit(f"LEAK: the {m.id} addon reaches addon modules: {', '.join(bad)}")
        out[m.id] = sorted(set(seen) - fw)
        for x in out[m.id]:
            owner.setdefault(x, []).append(m.id)
    shared = {k: v for k, v in owner.items() if len(v) > 1}
    if shared:
        raise SystemExit("shared by two addons (move them into the Framework): " +
                         ", ".join(f"{k} ({'/'.join(v)})" for k, v in sorted(shared.items())))
    return out


def paid_modules(fw: list[str] | None = None) -> dict[str, list[str]]:
    """2026-11-04 (step 4): each paid addon's own modules - what its mixins reach that the Framework and the free addons
    do not. Stops when a module would be in two paid addons (it belongs in the Framework then: SHARED above)."""
    sys.path.insert(0, str(ROOT))
    from companion import modules as mm
    fw = set(fw if fw is not None else modules())
    free = set().union(*addon_modules(sorted(fw)).values())
    out, owner = {}, {}
    for m in mm.MODULES:
        if m.tier != "paid":
            continue
        # 0.80.0 (split audit): its listed files too (phone_web: loaded by name)
        seen = bc.closure([f"companion.{spec.split('.')[0]}" for spec in m.mixins] +
                          [f"companion.{f}" for f in m.files if bc.module_file(f"companion.{f}")])
        out[m.id] = sorted(set(seen) - fw - free)
        for x in out[m.id]:
            owner.setdefault(x, []).append(m.id)
    shared = {k: v for k, v in owner.items() if len(v) > 1}
    if shared:
        raise SystemExit("shared by two paid addons (move them into the Framework): " +
                         ", ".join(f"{k} ({'/'.join(v)})" for k, v in sorted(shared.items())))
    return out


def externals(mods) -> list[str]:
    """The modules outside ours that these modules import (the standard library, PIL...): the Framework's compile
    holds them, so a compiled addon finds them (an addon is compiled without them - docs/FRAMEWORK.md)."""
    import ast
    import importlib.util
    names = set()
    for m in mods:
        f = bc.module_file(m)
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
                names.add(node.module)
    out = []
    for n in sorted(names):
        if n.split(".")[0] in ("companion", "__future__"):
            continue
        try:
            if importlib.util.find_spec(n) is not None:
                out.append(n)
        except (ImportError, ValueError):
            continue
    return out


def write_public_i18n(dst: Path) -> int:
    """OSS-02: the string table a build ships - English only, only the keys the Framework and its free addons reach
    (i18n_cut.py); the paid addons bring their own texts (i18n.register). Returns the number of keys."""
    import i18n_cut
    text, info = i18n_cut.build_text()
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(text, encoding="utf-8")
    return len(info["table"])


def unpack_tacho(pack: Path, assets: Path) -> int:
    """tacho_voices/<voice>/*.wav + CREDITS.txt of the pack -> assets/tacho_voices/<voice>/ (nothing else)."""
    if not pack.is_file():
        raise SystemExit(f"the tacho voices pack is missing: {pack} (TL_TACHO_PACK=<zip> to point at it)")
    n = 0
    with zipfile.ZipFile(pack) as z:
        for name in z.namelist():
            parts = name.split("/")
            if len(parts) != 3 or parts[0] != "tacho_voices" or not parts[2] or ".." in parts:
                continue
            if not (parts[2].endswith(".wav") or parts[2] == "CREDITS.txt"):
                continue
            dst = assets / "tacho_voices" / parts[1] / parts[2]
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(z.read(name))
            n += 1
    return n


def build(out: Path, tacho_pack: Path | None = TACHO_PACK, core: Path | None = BASE_CORE) -> dict:
    if out.exists():
        shutil.rmtree(out)
    app = out / "app"
    mods = modules()
    copied = []
    for m in mods:
        f = bc.module_file(m)
        rel = f.relative_to(ROOT)
        dst = app / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dst)
        copied.append(rel.as_posix())
    # the package markers of every package the modules live in
    for m in mods:
        parts = m.split(".")[:-1]
        for i in range(1, len(parts) + 1):
            init = ROOT.joinpath(*parts[:i], "__init__.py")
            if init.is_file() and not (app / init.relative_to(ROOT)).exists():
                (app / init.relative_to(ROOT)).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(init, app / init.relative_to(ROOT))
    comp = ROOT / "companion"
    for w in WEB:
        for f in (comp / w).rglob("*"):
            if f.is_file() and f.name not in WEB_SKIP:
                d = app / "companion" / f.relative_to(comp)
                d.parent.mkdir(parents=True, exist_ok=True)
                cut = WEB_CUT.get(f.relative_to(comp).as_posix())
                if cut:
                    t = f.read_text(encoding="utf-8")
                    for c in cut:
                        if c not in t:
                            raise SystemExit(f"base_build: {f.name} changed, '{c}' is not in it any more")
                        t = t.replace(c, "")
                    d.write_text(t, encoding="utf-8")
                else:
                    shutil.copy2(f, d)
    for a in ASSETS:
        src = comp / "assets" / a
        dst = app / "companion" / "assets" / a
        if src.is_dir():
            shutil.copytree(src, dst, dirs_exist_ok=True)
        elif src.is_file():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    for icon in (comp / "assets" / "inventory").rglob("act_radio*.png"):   # the radial's radio, every icon set
        dst = app / "companion" / icon.relative_to(comp)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(icon, dst)
    if tacho_pack is not None:            # 0.74.26: the voices ship in the Tachograph addon (docs/FRAMEWORK.md)
        unpack_tacho(tacho_pack, out / "addons" / "tacho" / "companion" / "assets")
    if core is not None:
        if not Path(core).is_file():
            raise SystemExit(f"the Base core is missing: {core} (tools/deploy/build_base_core.bat, or TL_BASE_CORE=<dll>)")
        (app / "companion" / "core").mkdir(parents=True, exist_ok=True)
        shutil.copy2(core, app / "companion" / "core" / "TruckerLifeCore.dll")
    for name in DATA:
        dst = app / "companion" / "data" / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(comp / "data" / name, dst)
    write_public_i18n(app / "companion" / "i18n.py")
    shutil.copy2(comp / "rules.example.json", app / "companion" / "rules.example.json")   # 0.80.0: the rules' seed
    hashfs = ROOT / "tools" / "scs-defs" / "hashfs.py"                       # game_files reads the game's archives with it
    (app / "tools" / "scs-defs").mkdir(parents=True, exist_ok=True)
    shutil.copy2(hashfs, app / "tools" / "scs-defs" / "hashfs.py")
    for src, name in ROOT_FILES.items():
        shutil.copy2(ROOT / src, app / name)
    (app / "TruckerLife.bat").write_text(LAUNCHER, encoding="utf-8")
    # the leak check on what was written: every .py is a closure module (or a package marker, or hashfs)
    allowed = set(copied) | {"tools/scs-defs/hashfs.py"}
    stray = [p.relative_to(app).as_posix() for p in app.rglob("*.py")
             if p.relative_to(app).as_posix() not in allowed and p.name != "__init__.py"]
    if stray:
        raise SystemExit("LEAK: files outside the closure in the build:\n  " + "\n  ".join(stray))
    size = sum(p.stat().st_size for p in app.rglob("*") if p.is_file())
    # 0.74.26 (docs/FRAMEWORK.md): each free addon's own sources, for build_framework.py to compile one by one
    adds = addon_modules(mods)
    from companion import modules as mm
    for aid, amods in adds.items():
        for m in amods:
            f = bc.module_file(m)
            dst = out / "addons" / aid / f.relative_to(ROOT)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, dst)
        for a in mm.BY_ID[aid].assets:                       # its own files (the tacho voices come from their pack)
            src = comp / "assets" / a
            if "*" in a:                                     # 2026-11-09: a name pattern (needs/nozzle_*), as the paid addons' builder and the ready check take it
                for one in (comp / "assets").glob(a):
                    dst = out / "addons" / aid / "companion" / "assets" / one.relative_to(comp / "assets")
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(one, dst)
                continue
            if src.is_dir():
                shutil.copytree(src, out / "addons" / aid / "companion" / "assets" / a, dirs_exist_ok=True)
            elif src.is_file():
                (out / "addons" / aid / "companion" / "assets" / a).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, out / "addons" / aid / "companion" / "assets" / a)
        for d in mm.BY_ID[aid].data:                         # 0.80.0 (split audit C4): its data too - Real Economy's
            src = comp / "data" / d                          # gas stations never reached Base (the pump's loyalty)
            dst = out / "addons" / aid / "companion" / "data" / d
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.is_dir():
                shutil.copytree(src, dst, dirs_exist_ok=True)
            elif src.is_file():
                shutil.copy2(src, dst)
    ext = externals(mods + [m for a in adds.values() for m in a])
    (out / "externals.txt").write_text("".join(e + "\n" for e in ext), encoding="utf-8")
    return {"modules": len(mods), "files": sum(1 for p in app.rglob("*") if p.is_file()), "bytes": size,
            "addons": {a: len(v) for a, v in adds.items()}, "externals": len(ext)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build Trucker Life Base (only Base's code and files)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--zip", action="store_true", help="also <out>.zip")
    ap.add_argument("--tacho-pack", default=str(TACHO_PACK), help="the tacho voices .datapack.zip")
    ap.add_argument("--core", default=str(BASE_CORE), help="the Base core (-DTL_BASE) TruckerLifeCore.dll")
    a = ap.parse_args(argv)
    out = Path(a.out)
    info = build(out, Path(a.tacho_pack), Path(a.core))
    print(f"Base built: {info['modules']} modules, {info['files']} files, {info['bytes'] / 1e6:.1f} MB -> {out}")
    print("addons: " + ", ".join(f"{a} ({n})" for a, n in info["addons"].items()) + f"; externals: {info['externals']}")
    if a.zip:
        z = out.with_suffix(".zip")
        with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
            for p in (out / "app").rglob("*"):
                if p.is_file():
                    zf.write(p, "app/" + p.relative_to(out / "app").as_posix())
        print(f"zip: {z} ({z.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
