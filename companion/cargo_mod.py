"""0.69: 300 new cargoes for the market ( v0.5: original art, seed values), built on the player's PC into
the one mod (mod_bundle part zz_trucker_life_cargo.scs).

What the app adds to GPT's pack (Claude's review, to_gpt/NOTE_REQ_031_claude_review.md):
* only companies that exist in YOUR game + DLC are linked (a cargo with no sender or no receiver left is skipped);
* pay goes through the economy mod's revenue rule (economy_mod.rescale_reward), so a new cargo pays like the rest;
* how often they show: the player's share (default 30 %) of the offers at the companies that carry them - per company
  from its own number of vanilla cargoes (the game picks a company's offers by prob_coef, vanilla = 1.0 each);
* families can be switched off one by one.
Nothing here overrides a vanilla file: every unit is tl31_*, the company links are new files.
"""
from __future__ import annotations

from . import res  # 0.80.0: the Framework's / the addons' own files (res.find)
import json
import statistics
import struct
import zipfile
from functools import lru_cache
from pathlib import Path

from .game_files import MODS, Source          # 2026-11-06: not through economy_mod (Game mods without the economy)

OUT_NAME = "zz_trucker_life_cargo.scs"
ASSETS = res.find("assets", "cargo")


@lru_cache(maxsize=1)
def catalog() -> list[dict]:
    return json.loads((ASSETS / "catalog.json").read_text(encoding="utf-8"))["cargo"]


def families() -> list[tuple[str, str]]:
    seen = {}
    for c in catalog():
        seen.setdefault(c["family"], c["family_name"])
    return sorted(seen.items(), key=lambda kv: kv[1])


def _dirs(src: Source, folder: str) -> tuple[list[str], list[str]]:
    if src.hfs is not None:
        r = src.hfs.listdir(folder)
        return (list(r[0]), list(r[1])) if r else ([], [])
    if src.zip is not None:
        pre = folder + "/"
        dirs, files = set(), []
        for n in src.zip.namelist():
            if n.startswith(pre):
                rest = n[len(pre):]
                if "/" in rest:
                    dirs.add(rest.split("/", 1)[0])
                elif rest:
                    files.append(rest)
        return sorted(dirs), files
    return [], []


def inventory(srcs: list[Source]) -> dict:
    """The companies of this game (+ DLC / mods given) and how many cargoes each already sends; the cargo ids."""
    out: dict[str, set] = {}
    for s in srcs:
        comps, _f = _dirs(s, "def/company")
        for c in comps:
            out.setdefault(c, set())
            _d, files = _dirs(s, f"def/company/{c}/out")
            out[c].update(f for f in files if not f.startswith("tl31_"))
    cargo = set()
    for s in srcs:
        _d, files = _dirs(s, "def/cargo")
        cargo.update(f.rsplit(".", 1)[0] for f in files)
    return {"companies": {c: len(v) for c, v in out.items()}, "cargo": cargo}


def make_tobj(dds_path: str) -> bytes:
    """A UI texture object ( build_mod.make_tobj: the binary single-map layout)."""
    name = dds_path.encode("utf-8")
    header = bytearray(40)
    struct.pack_into("<I", header, 0, 0x70B10A01)
    struct.pack_into("<I", header, 20, 1)
    header[24:40] = bytes([2, 0, 3, 3, 2, 0, 2, 2, 0, 1, 0, 0, 0, 1, 0, 0])
    return bytes(header) + struct.pack("<II", len(name), 0) + name


def build(srcs: list[Source], preset: str = "real", revenue: bool = True, share: float = 30.0,
          only_families: list[str] | None = None, rescale=None) -> tuple[dict[str, bytes], dict]:
    """rescale: the economy's revenue rule (economy_mod.rescale_reward - Real Economy gives it); None = the seed pay."""
    revenue = bool(revenue and rescale is not None)
    inv = inventory(srcs)
    comps = inv["companies"]
    rows, skipped = [], {"family_off": 0, "no_company": 0, "collision": 0}
    for c in catalog():
        if only_families and c["family"] not in only_families:
            skipped["family_off"] += 1
            continue
        if c["id"] in inv["cargo"]:
            skipped["collision"] += 1
            continue
        outs = [x for x in c["out"] if x in comps]
        ins = [x for x in c["in"] if x in comps]
        if not outs or not ins:
            skipped["no_company"] += 1
            continue
        rows.append(dict(c, out=outs, **{"in": ins}))
    # how often: per sending company, the new cargoes together get `share` % of its offers
    share = max(1.0, min(90.0, float(share))) / 100.0
    per = {}
    for r in rows:
        for x in r["out"]:
            per[x] = per.get(x, 0) + 1
    files: dict[str, bytes] = {}
    includes, weights = [], []
    for r in sorted(rows, key=lambda r: r["id"]):
        cand = [(share / (1 - share)) * comps[x] / per[x] if comps[x] else 1.0 for x in r["out"]]
        p = round(max(0.02, min(3.0, statistics.median(cand))), 4)
        weights.append(p)
        pay = rescale(r["reward"], r["bodies"], False, r["adr_class"] is not None, preset) if revenue else r["reward"]
        lines = [f"cargo_data: cargo.{r['id']}", "{", f' name: "{r["name"]}"', f" fragility: {r['fragility']}",
                 f" volume: {r['volume']}", f" mass: {r['mass']}", f" unit_reward_per_km: {pay}",
                 f" unit_load_time: {r['load_time']}", f" prob_coef: {p}", f" valuable: {str(r['valuable']).lower()}"]
        lines += [f" group[]: {g}" for g in r["groups"]]
        if r["adr_class"] is not None:
            lines.append(f" adr_class: {r['adr_class']}")
        if r["min_km"]:
            lines.append(f" minimum_distance: {r['min_km']}")
        if r["max_km"] is not None:
            lines.append(f" maximum_distance: {r['max_km']}")
        lines += [f" body_types[]: {b}" for b in r["bodies"]]
        files[f"def/cargo/{r['id']}.sui"] = ("\n".join(lines) + "\n}\n").encode()
        includes.append(f'@include "cargo/{r["id"]}.sui"')
        for direction in ("out", "in"):
            for x in r[direction]:
                files[f"def/company/{x}/{direction}/{r['id']}.sii"] = (
                    f'SiiNunit\n{{\ncargo_def : .{r["id"]} {{\n cargo: "cargo.{r["id"]}"\n}}\n}}\n').encode()
        stem = f"material/ui/cargo_icons/{r['id']}"
        files[stem + ".dds"] = (ASSETS / "icons" / f"{r['icon']}.dds").read_bytes()
        files[stem + ".tobj"] = make_tobj("/" + stem + ".dds")
        files[stem + ".mat"] = (f'effect : "ui.rfx" {{\n texture : "texture" {{\n  source : "{r["id"]}.tobj"\n'
                                f'  u_address : clamp\n  v_address : clamp\n  mip_filter : none\n }}\n}}\n').encode()
    if rows:
        files["def/cargo.tl_cargo.sii"] = ("SiiNunit\n{\n" + "\n".join(includes) + "\n}\n").encode()
    rep = {"cargo": len(rows), "links": sum(len(r["out"]) + len(r["in"]) for r in rows), "skipped": skipped,
           "share_pct": round(share * 100), "weight_median": statistics.median(weights) if weights else 0,
           "companies": len(per), "revenue": revenue}
    return files, rep


def write(files: dict[str, bytes], rep: dict, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.sii", 'SiiNunit\n{\nmod_package : .package_name {\n\tpackage_version: "1"\n'
                                   '\tdisplay_name: "Trucker Life - cargo"\n\tauthor: "ATS Trucker Life"\n}\n}\n')
        z.writestr("description.txt", "300 cargoes (GPT REQ_031, original art), linked to the companies of your game.\n"
                   + json.dumps(rep, indent=1))
        for p, data in sorted(files.items()):
            z.writestr(p, data)
    from .mod_sources import replace_file
    replace_file(tmp, out)
    from .mod_bundle import written
    return written(out)


def apply(preset: str = "real", revenue: bool = True, share: float = 30.0, only_families=None, mods: Path = MODS,
          rescale=None):
    from .game_files import sources
    from .mod_bundle import part
    srcs = sources(mods=mods)
    try:
        files, rep = build(srcs, preset, revenue, share, only_families, rescale=rescale)
    finally:
        for s in srcs:
            s.close()
    if not files:
        remove(mods)
        return None, rep
    return write(files, rep, part(mods, OUT_NAME)), rep


def remove(mods: Path = MODS) -> bool:
    from .mod_bundle import removed
    return removed(mods, OUT_NAME)
