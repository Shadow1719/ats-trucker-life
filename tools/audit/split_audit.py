"""2026-11-07 (the maintainer: "a full audit - what was there before the split into addons must work again, as it was"): what
the Base build + its addons lose compared with the app from source (the dev app = the app before the split).

    python tools/audit/split_audit.py [--json out.json]

Checks (each prints its findings; exit 1 when any is found):
  C1 switches a Base build holds OFF although every addon is installed and on (tiers: locked cards, BASE_OFF, LOCKED_KEYS)
  C2 settings cards that belong to no addon (in a Base build they are locked for good)
  C3 companion modules shipped NOWHERE (not the Framework, no free addon, no paid addon) that the shipped code calls
  C4 files the shipped code looks for next to itself (Path(__file__)...) that are not next to it in the build:
     a free addon's module looking for the Framework's sounds / data, a missing data / json file
  C5 entry points that start without what the dev app has (base_main: the expense rules)
Nothing here changes anything; it reads the source and the build lists (tools/deploy/base_build.py, modules.py)."""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "deploy"))
import base_build as bb  # noqa: E402
import base_closure as bc  # noqa: E402

COMP = ROOT / "companion"
RETIRED_OK = {"s.mods_menu_on", "s.fleet_overlay", "s.reshade_on", "s.reshade_light", "s.phone_screen_mirror",
              "s.rw_bridge"}
DEBUG_PAGES = ("dbg_", "debug", "_tests", "sky_test")
# taken out on purpose BY BOGDAN'S DECISIONS (not by the split) - reported as "dropped", not as findings:
# the Tk / v5 UI (WebView, 2026-10-24), anything around other mods' plugins (2026-11-04 "zero TM"), Fleet (out),
# the lab's light / climate / ReShade and the vent phone (feature inventory 2026-11-04: "renuntam"), the Dev Tools,
# the old save editor tab (Base has the Save editor addon), the "adjust all prices" profile (renuntam)
DROPPED = {
    "SettingsTkMixin": "the Tk settings (WebView UI, 2026-10-24)", "V5Mixin": "the v5 UI (retired)",
    "KeysMixin": "the Tk keycaps + debug (Dev Tools)", "InteropMixin": "other mods' plugins (no TM, 2026-11-04)",
    "ModsFoundMixin": "the other mods' list (Dev Tools)", "ClimateLiveMixin": "climate live (renuntam, 2026-11-04)",
    "ModsMenuMixin": "the mods menu (no TM)", "ModsSettingsMixin": "the mods' settings (no TM)",
    "FleetMixin": "Fleet (out)", "ReShadeMixin": "the old ReShade (renuntam)", "ScreenMixin": "the vent phone (renuntam)",
    "VisualsActionsMixin": "the lab's light / climate / ReShade (renuntam; the season moved to Weather)",
    "ProfileActionsMixin": "the old save editor tab (the Save editor addon)", "FleetActionsMixin": "Fleet (out)",
    "DebugActionsMixin": "the Dev Tools",
}
DROPPED_CARDS = {"fleet", "mods_settings", "mods_menu", "climate_live", "light_mod", "mods_found", "reshade",
                 "used_fleet", "voice", "economy"}
DROPPED_SWITCHES = {"cl.on", "s.economy_on", "s.live_charging"}
DROPPED_MODULES = {"actions_fleet", "actions_profile", "climate_live", "fleet_ui", "interop", "keys_ui", "mods_found",
                   "mods_menu", "mods_settings", "screen_ui", "settings_tk", "ui_v5",
                   "install_setup"}      # install_setup: the installer's own step - "data_dir" is only a common name
# files a build does not carry on purpose: OSS-01 (the city table is made on the player's PC), the dev-only phone test
# mod, the old ReShade, the two data packs (storm skies, used trucks' skins) the app downloads, optional addon pictures
KNOWN_FILES = {"data/cabin_catalog.json", "assets/phone_mod/zz_trucker_life_phone_test.scs", "assets/reshade",
               "assets/sky", "assets/used_fleet", "web/v6/addons"}


def where_shipped() -> dict:
    """{module: "framework" | addon id} for every module a build ships."""
    fw = bb.modules()
    out = {m: "framework" for m in fw}
    for aid, mods in bb.addon_modules(fw).items():
        for m in mods:
            out[m] = aid
    for aid, mods in bb.paid_modules(fw).items():
        for m in mods:
            out[m] = aid
    return out


def c1_c2(findings: list) -> None:
    from companion import modules, settings_schema as ss, tiers
    modules.ACTIVE = {m.id for m in modules.MODULES}
    feats = ss.features()
    held = tiers._held_keys(feats, "base") if hasattr(tiers, "_held_keys") else None
    if held is None:                                   # before the 0.80.0 refactor: enforce on a throwaway store
        class S(dict):
            def get(self, k, d=None):
                return True

            def set(self, k, v):
                self[k] = v
        st = S()
        tiers.enforce(st, feats, "base")
        held = [k for k, v in st.items() if v is False]
    for k in sorted(set(held) - RETIRED_OK - DROPPED_SWITCHES):
        findings.append(("C1", k, "held OFF in Base with every addon installed"))
    owned = {f for m in modules.MODULES for f in m.features}
    for f in feats:
        if f.id in owned or f.id in DROPPED_CARDS or any(p in f.id for p in DEBUG_PAGES) or getattr(f, "debug", False):
            continue
        if tiers.locked(f.id, "base"):
            findings.append(("C2", f.id, f"card in no addon (switch {f.on}) - locked in Base"))


def module_defs(path: Path) -> set:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError):
        return set()
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            names.add(node.name)
    return names


def c3(findings: list, shipped: dict) -> None:
    all_mods = {f"companion.{p.stem}" for p in COMP.glob("*.py") if not p.stem.startswith("test_") and p.stem != "__init__"}
    nowhere = sorted(all_mods - set(shipped))
    shipped_src = "\n".join(bc.module_file(m).read_text(encoding="utf-8", errors="replace")
                            for m in shipped if bc.module_file(m))
    for m in nowhere:
        stem = m.split(".")[-1]
        if stem in DROPPED_MODULES:
            continue
        defs = module_defs(COMP / f"{stem}.py")
        called = sorted(d for d in defs if not d.startswith("__") and len(d) > 5
                        and re.search(r"hasattr\(self, [\"']" + re.escape(d) + r"[\"']\)", shipped_src))
        used = re.search(r"(from \.|import companion\.|from companion\.|\. import )\s*" + re.escape(stem) + r"\b", shipped_src)
        if called or used:
            findings.append(("C3", m, "shipped nowhere, but the shipped code asks for it: "
                             + (", ".join(called[:6]) if called else "imported")))


FILE_REF = re.compile(r"""Path\(__file__\)\.resolve\(\)\.parent((?:\s*/\s*['"][^'"]+['"])+)|Path\(__file__\)\.parent((?:\s*/\s*['"][^'"]+['"])+)""")


def framework_files() -> set:
    files = set()
    for a in bb.ASSETS:
        src = COMP / "assets" / a
        if src.is_dir():
            files |= {("assets/" + p.relative_to(COMP / "assets").as_posix()) for p in src.rglob("*") if p.is_file()}
        else:
            files.add("assets/" + a)
    files |= {"data/" + d for d in bb.DATA}
    if "rules.example.json" in Path(bb.__file__).read_text(encoding="utf-8"):
        files.add("rules.example.json")              # 0.80.0: base_build copies the rules' seed
    for w in bb.WEB:
        files |= {p.relative_to(COMP).as_posix() for p in (COMP / w).rglob("*") if p.is_file()}
    return files


def addon_files(aid: str) -> set:
    from companion import modules
    m = modules.BY_ID[aid]
    files = set()
    for kind, items in (("assets", m.assets), ("data", m.data)):
        for a in items:
            base = COMP / kind
            for p in base.glob(a):
                if p.is_dir():
                    files |= {(kind + "/" + q.relative_to(base).as_posix()) for q in p.rglob("*") if q.is_file()}
                elif p.is_file():
                    files.add(kind + "/" + p.relative_to(base).as_posix())
    return files


def exists_in(rel: str, files: set) -> bool:
    rel = rel.strip("/")
    return rel in files or any(f.startswith(rel + "/") for f in files)


def c4(findings: list, shipped: dict) -> None:
    from companion import modules
    fw = framework_files()
    for m, owner in sorted(shipped.items()):
        f = bc.module_file(m)
        if f is None or f.parent != COMP:
            continue
        src = f.read_text(encoding="utf-8", errors="replace")
        for hit in FILE_REF.finditer(src):
            parts = re.findall(r"""['"]([^'"]+)['"]""", hit.group(1) or hit.group(2))
            rel = "/".join(parts)
            if not (rel.startswith("assets") or rel.startswith("data") or rel.endswith(".json") or rel.startswith("web")):
                continue
            here = fw if owner == "framework" else addon_files(owner) if owner in modules.BY_ID and \
                modules.BY_ID[owner].tier == "base" else addon_files(owner)
            if not exists_in(rel, here) and rel not in KNOWN_FILES:
                in_fw = exists_in(rel, fw)
                src_ok = (COMP / rel).exists()
                why = ("the Framework has it, the addon looks next to itself" if in_fw and owner != "framework"
                       else "not in the build at all" if src_ok else "not in the source either")
                findings.append(("C4", f"{m} ({owner})", f"{rel}: {why}"))


RES_REF = re.compile(r"""res\.find\(((?:\s*['"][^'"]+['"]\s*,?)+)\)""")


def c4_res(findings: list, shipped: dict) -> None:
    """0.80.0: res.find(...) looks in the Framework, then in the addon folders - the file must be in one of them."""
    from companion import modules
    fw = framework_files()
    for m, owner in sorted(shipped.items()):
        f = bc.module_file(m)
        if f is None or f.parent != COMP:
            continue
        src = f.read_text(encoding="utf-8", errors="replace")
        for hit in RES_REF.finditer(src):
            rel = "/".join(re.findall(r"""['"]([^'"]+)['"]""", hit.group(1)))
            here = fw | (addon_files(owner) if owner in modules.BY_ID else set())
            if not exists_in(rel, here) and rel not in KNOWN_FILES:
                why = "not in the build at all" if (COMP / rel).exists() else "not in the source either"
                findings.append(("C4", f"{m} ({owner})", f"{rel}: {why} (res.find)"))


def c6(findings: list) -> None:
    """The app before the split (desktop_ui's class: every mixin) against Base with every addon (base_app + modules)."""
    from companion import modules
    dev_src = (COMP / "desktop_ui.py").read_text(encoding="utf-8")
    tree = ast.parse(dev_src)
    dev = next(([ast.unparse(b) for b in n.bases] for n in ast.walk(tree)
                if isinstance(n, ast.ClassDef) and len(n.bases) > 20), [])
    base_tree = ast.parse((COMP / "base_app.py").read_text(encoding="utf-8"))
    base = next(([ast.unparse(b) for b in n.bases] for n in ast.walk(base_tree)
                 if isinstance(n, ast.ClassDef) and n.name == "BaseApp"), [])
    have = set(base) | {spec.split(".")[1] for m in modules.MODULES for spec in m.mixins}
    for b in dev:
        if b in have:
            continue
        if b in DROPPED:
            print(f"  (dropped on purpose) {b}: {DROPPED[b]}")
            continue
        findings.append(("C6", b, "in the app before the split, not in Base with every addon"))


def c5(findings: list) -> None:
    src = (COMP / "base_main.py").read_text(encoding="utf-8")
    if "rules_path=None" in src:
        findings.append(("C5", "companion.base_main", "starts with rules_path=None: no expense / supply rules "
                                                      "(the dev app loads rules.json, seeded from rules.example.json)"))
    if not (COMP / "rules.example.json").exists() or "rules.example.json" not in Path(bb.__file__).read_text(encoding="utf-8"):
        findings.append(("C5", "companion/rules.example.json", "not shipped in the Base build"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", type=Path)
    a = ap.parse_args(argv)
    findings: list = []
    shipped = where_shipped()
    c1_c2(findings)
    c3(findings, shipped)
    c4(findings, shipped)
    c4_res(findings, shipped)
    c5(findings)
    c6(findings)
    for code in ("C1", "C2", "C3", "C4", "C5", "C6"):
        rows = [f for f in findings if f[0] == code]
        print(f"== {code}: {len(rows)}")
        for _c, what, why in rows:
            print(f"  {what}: {why}")
    if a.json:
        a.json.write_text(json.dumps([{"check": c, "what": w, "why": y} for c, w, y in findings], indent=1),
                          encoding="utf-8")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
