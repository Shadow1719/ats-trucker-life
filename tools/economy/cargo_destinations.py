"""Offline analysis: where can each cargo go today, and where would it go with "realistic destination" rules?

Input: the truckermudgeon parser output (base game + official DLCs, no GDC): usa-companyDefs.json (company -> cargo in /
out, cities), usa-cargoes.json (cargo groups, body types), usa-companies.json (company locations on the map).
Nothing is written to the game. Output: a markdown report.

    python tools/economy/cargo_destinations.py [--map C:\\ade\\work\\maps\\out2] [--out docs/research/cargo_destinations_2026-10.md]

The rules are a first proposal to discuss with the user (2026-10-12): reefer food to stores, food plants and logistics;
construction material to sites, rail and road works; vehicles to dealers, plants and ports; and so on. A cargo class
with no rule keeps every destination it has today.
"""
from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path

# company token suffix -> type (checked longest first); a few tokens by name where the suffix lies
TYPE_BY_TOKEN = {"drh_mkt": "retail_goods", "hs_mkt": "retail_goods", "cha_el_mkt": "retail_goods",
                 "plu_el_mkt": "retail_goods", "mwm_wst_whs": "waste", "wds_wst_whs": "waste"}
TYPE_BY_SUFFIX = {
    "mkt": "retail_food", "food_str": "retail_food", "farm_mkt": "retail_food",
    "food_pln": "food_plant", "food_plnt": "food_plant", "chs_plnt": "food_plant", "farm_pln": "food_plant",
    "farm": "farm", "frm": "farm", "farm_alm": "farm", "frm_pln": "farm", "frm_str": "retail_goods",
    "frm_grg": "service", "frm_dlr": "vehicle_dealer",
    "whs": "logistics", "crg_fwd": "logistics", "port": "logistics", "lax": "logistics", "pcc": "logistics",
    "phx": "logistics", "ult": "logistics", "train": "logistics", "shp_mar": "logistics",
    "con_sit": "construction", "con_sit1": "construction", "con_sit2": "construction", "con_sit3": "construction",
    "con_pln": "construction", "con_whs": "construction", "con_svc": "construction", "con_grg": "construction",
    "rd_wrk": "construction", "rd_svc": "construction", "rd_grg": "construction", "rail_wrk": "construction",
    "rail_str": "construction", "epw_sit": "construction", "epw_svc": "construction",
    "car_dlr": "vehicle_dealer", "trk_dlr": "vehicle_dealer", "con_dlr": "vehicle_dealer",
    "car_pln": "vehicle_plant", "car_whs": "vehicle_plant", "car_exp": "vehicle_plant", "trk_pln": "vehicle_plant",
    "oil_gst": "fuel", "oil_str": "fuel", "oil_str1": "fuel", "oil_ref": "fuel", "oil_sit": "fuel",
    "oil_svc": "fuel", "oil_well": "fuel",
    "che_str": "chemical", "che_plnt": "chemical", "che_plns": "chemical",
    "live_auc": "livestock",
    "el_pln": "manufacturing", "pck_pln": "manufacturing", "print": "manufacturing", "gls_pln": "manufacturing",
    "brx_pln": "manufacturing", "air_pln": "manufacturing", "met_shp": "manufacturing", "air_svc": "service",
    "trl_svc": "service",
}
TYPE_BY_TOKEN.update({"und_str": "logistics", "sh_shp_plnt": "manufacturing", "swb_sug_plnt": "food_plant",
                      "syn_che_plne": "chemical", "vp_epw_pln": "construction", "yel_bus_pln": "vehicle_plant",
                      "mr_cot_pln": "manufacturing", "oh_con_hom": "construction"})


def company_type(token: str) -> str:
    if token in TYPE_BY_TOKEN:
        return TYPE_BY_TOKEN[token]
    if token.startswith("aport_"):                           # airports and sea ports take almost anything
        return "logistics_air"
    if token.startswith("port_") or token.endswith("_shp_mar") or token.endswith("_port"):
        return "logistics_sea"
    if token.endswith("_train"):
        return "logistics_rail"
    suffix = token.split("_", 1)[1] if "_" in token else token
    if suffix in TYPE_BY_SUFFIX:
        return TYPE_BY_SUFFIX[suffix]
    for pre, t in (("met_", "metal"), ("min_", "mining"), ("wd_", "wood")):
        if suffix.startswith(pre):
            return t
    return "other"


NOT_FOOD = {"dynamite", "nitrocel", "tyres", "explosives"}      # carried in reefers / insulated vans, but not food


def cargo_class(c: dict) -> str:
    bodies, groups = set(c.get("bodyTypes") or []), set(c.get("group") or [])
    if c.get("token") in NOT_FOOD:
        return "general"
    if any(b.startswith(("_car_", "_van_", "_tran")) for b in bodies):
        return "vehicles"
    if "livestock" in bodies or "livestock" in groups:
        return "livestock"
    if "refrigerated" in groups:          # the GROUP: many dry goods may also ride in a reefer body (bottles, clothes)
        return "reefer_food"
    if "foodtank" in bodies:
        return "food_liquid"
    if "fueltank" in bodies:
        return "fuel"
    if bodies & {"chemtank", "gastank"} or "adr" in groups:
        return "chemical"
    if "log" in bodies:                                         # chip vans also carry hay and cotton seed
        return "wood"
    if "construction" in groups:
        return "construction"
    if bodies & {"hopper", "silo", "bulkfeed", "dumper", "chipvan"}:
        return "bulk"
    if "machinery" in groups or bodies & {"lowboy", "dropdeck"}:
        return "machinery"
    return "general"


# Narrow classes: ONLY these company types (allow list). Broad classes: everything EXCEPT these (deny list) - the
# "construction" or "bulk" groups hold very different goods, so only the clearly wrong destinations go.
RULES = {
    "reefer_food": {"retail_food", "food_plant", "logistics", "logistics_air", "logistics_sea", "logistics_rail"},
    "food_liquid": {"food_plant", "farm", "logistics", "logistics_sea", "logistics_rail"},
    "livestock": {"livestock", "farm", "food_plant", "logistics_sea"},           # live export by ship, not by air
    "vehicles": {"vehicle_dealer", "vehicle_plant", "logistics", "logistics_sea", "logistics_rail"},
    "wood": {"wood", "manufacturing", "construction", "logistics", "logistics_sea", "logistics_rail", "farm", "retail_goods"},
    "general": None,
}
DENY = {
    "construction": {"retail_food", "food_plant"},
    "machinery": {"retail_food"},
    "bulk": {"retail_food", "vehicle_dealer", "vehicle_plant", "logistics_air"},
    "chemical": {"retail_food", "vehicle_dealer", "livestock", "retail_goods"},
    "fuel": {"retail_food", "food_plant", "livestock", "retail_goods", "vehicle_dealer"},
}
MIN_COMPANIES, MIN_PLACES = 3, 15            # below this a cargo would become rare: flagged, not changed


def analyse(map_dir: Path) -> dict:
    cdefs = json.loads((map_dir / "usa-companyDefs.json").read_text(encoding="utf-8"))
    cargoes = {c["token"]: c for c in json.loads((map_dir / "usa-cargoes.json").read_text(encoding="utf-8"))}
    places = collections.Counter(c["token"] for c in json.loads((map_dir / "usa-companies.json").read_text(encoding="utf-8")))
    ctype = {c["token"]: company_type(c["token"]) for c in cdefs}
    names = {c["token"]: c.get("name") or c["token"] for c in cdefs}
    dest = collections.defaultdict(set)                 # cargo -> companies that accept it
    for c in cdefs:
        for t in c.get("cargoInTokens") or []:
            dest[t.split(".", 1)[1]].add(c["token"])
    rows = []
    for cargo, comps in sorted(dest.items()):
        info = cargoes.get(cargo, {})
        cls = cargo_class(info)
        allowed, deny = RULES.get(cls), DENY.get(cls)
        if deny is not None:
            keep = {x for x in comps if ctype[x] not in deny}
        else:
            keep = comps if allowed is None else {x for x in comps if ctype[x] in allowed}
        drop = comps - keep
        rows.append({"cargo": cargo, "class": cls, "now": len(comps), "now_places": sum(places[x] for x in comps),
                     "keep": len(keep), "keep_places": sum(places[x] for x in keep),
                     "drop": sorted(drop, key=lambda x: ctype[x]),
                     "drop_types": collections.Counter(ctype[x] for x in drop)})
    return {"rows": rows, "ctype": ctype, "names": names, "places": places,
            "types": collections.Counter(ctype.values()), "cargoes": cargoes}


def report(a: dict) -> str:
    rows, ctype, names = a["rows"], a["ctype"], a["names"]
    out = ["# Realistic cargo destinations - offline analysis (2026-10-12)", "",
           "Base game + official DLCs (1.60.1.8, from the map parser); GDC and other mods are not in this data. "
           "Nothing in the game is changed by this report.", ""]
    out += ["## Company types", "", "| type | companies |", "|---|---|"]
    out += [f"| {t} | {n} |" for t, n in a["types"].most_common()]
    other = sorted(t for t, v in ctype.items() if v == "other")
    if other:
        out += ["", f"Not classified yet ({len(other)}): " + ", ".join(f"{t} ({names[t]})" for t in other)]
    by_cls = collections.defaultdict(list)
    for r in rows:
        by_cls[r["class"]].append(r)
    out += ["", "## Per cargo class", "",
            "| class | cargoes | destinations now | after rules | dropped pairs | dropped company types |", "|---|---|---|---|---|---|"]
    for cls, rs in sorted(by_cls.items(), key=lambda kv: -len(kv[1])):
        dt = collections.Counter()
        for r in rs:
            dt.update(r["drop_types"])
        out.append(f"| {cls} | {len(rs)} | {sum(r['now'] for r in rs)} | {sum(r['keep'] for r in rs)} | "
                   f"{sum(len(r['drop']) for r in rs)} | {', '.join(f'{k} {v}' for k, v in dt.most_common(6)) or '-'} |")
    rare = [r for r in rows if r["drop"] and (r["keep"] < MIN_COMPANIES or r["keep_places"] < MIN_PLACES)]
    out += ["", f"## Cargoes that would become rare (< {MIN_COMPANIES} companies or < {MIN_PLACES} places after the rules)", ""]
    if rare:
        out += ["| cargo | class | companies now -> after | places now -> after |", "|---|---|---|---|"]
        out += [f"| {r['cargo']} | {r['class']} | {r['now']} -> {r['keep']} | {r['now_places']} -> {r['keep_places']} |" for r in rare]
    else:
        out.append("None.")
    out += ["", "## Examples of what the rules remove (the user's cases first)", ""]
    for cls in ("reefer_food", "vehicles", "construction", "livestock", "fuel", "food_liquid", "wood", "chemical", "bulk"):
        ex = [r for r in by_cls.get(cls, []) if r["drop"]][:4]
        for r in ex:
            lst = ", ".join(f"{names[x]} ({ctype[x]})" for x in r["drop"][:6])
            out.append(f"- **{r['cargo']}** ({cls}): today also to {lst}{' ...' if len(r['drop']) > 6 else ''}")
    out += ["", "## Rules used", ""]
    out += [f"- {cls}: only to " + ", ".join(sorted(v)) for cls, v in RULES.items() if v]
    out += [f"- {cls}: everywhere except " + ", ".join(sorted(v)) for cls, v in DENY.items()]
    out += ["- general: no rule (keeps every destination)"]
    return "\n".join(out) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--map", default=r"C:\ade\work\maps\out2")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[2] / "docs" / "research" / "cargo_destinations_2026-10.md"))
    a = ap.parse_args()
    res = analyse(Path(a.map))
    Path(a.out).write_text(report(res), encoding="utf-8")
    print("written", a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
