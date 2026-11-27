"""The fridge of every sleeper interior, from the game itself: the sticker / magnet slots of its "set_cabinet" interior set
sit on the fridge door (the maintainer 2026-10-29: "the fridge is on the opposite side - you can identify it for sure, you can
put magnets on it; the only place up to the table and the couch where you can put items"; the Workshop mod "Stickers
for your Cabin's Refrigerator" hangs its stickers on exactly these slots: suitable_for[]: "set_cabinet").

For each interior model with a set_cabinet locator: the set model of that truck (def/vehicle/truck/<truck>/accessory/
set_cabinet/*.sii -> interior_model), its slot_* locators turned and moved by the interior's locator = the slots in the
interior's space (the driver's head = 0,0,0; x right, y up, z back). The door = the slots' middle, its normal = the
set's z axis (towards the open side of the cab). A drawing from in front of the door (render_interior.py) checks it.

    py -3 tools/research/cab_kitchen/fridge_slots.py <out dir> [--render] [--only <substring>]
"""
from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "scs-defs"))

import extract_cabins as ec  # noqa: E402
from pmg import read_pmg  # noqa: E402
from render_all import interiors  # noqa: E402
from render_interior import GAME, Game  # noqa: E402

HOOK = "set_cabinet"


def rotate(q: tuple, v: tuple) -> tuple:
    """v turned by the quaternion q = (w, x, y, z)."""
    w, x, y, z = q
    vx, vy, vz = v
    # t = 2 * (q.xyz x v); v' = v + w * t + q.xyz x t
    tx, ty, tz = 2 * (y * vz - z * vy), 2 * (z * vx - x * vz), 2 * (x * vy - y * vx)
    return (vx + w * tx + (y * tz - z * ty), vy + w * ty + (z * tx - x * tz), vz + w * tz + (x * ty - y * tx))


def set_models() -> dict:
    """truck -> [set model paths] of its set_cabinet accessories."""
    out: dict[str, list] = {}
    for _origin, path in ec._archives(str(GAME), None):
        try:
            src = ec._Source(path)
        except Exception:  # noqa: BLE001
            continue
        for rel, text in src.truck_files():
            parts = rel.split("/")
            if len(parts) == 7 and parts[4] == "accessory" and parts[5] == HOOK:
                m = re.search(r'interior_model:\s*"([^"]+)"', text)
                if m:
                    out.setdefault(parts[3], [])
                    if m.group(1) not in out[parts[3]]:
                        out[parts[3]].append(m.group(1))
    return out


def slots_of(game: Game, set_model: str) -> dict:
    data = game.read(set_model.strip("/").removesuffix(".pmd") + ".pmg")
    if not data:
        return {}
    m = read_pmg(data, geometry=False)
    return {k: v for k, v in m.locators.items() if k.startswith("slot")}


def door(loc: tuple, rot: tuple, slots: dict, box_mid: tuple) -> dict:
    pts = {k: tuple(a + b for a, b in zip(loc, rotate(rot, s))) for k, s in sorted(slots.items())}
    c = tuple(sum(p[i] for p in pts.values()) / len(pts) for i in range(3))
    n = rotate(rot, (0.0, 0.0, 1.0))
    # the open side is the one towards the middle of the cab
    a = math.dist(tuple(ci + 0.5 * ni for ci, ni in zip(c, n)), box_mid)
    b = math.dist(tuple(ci - 0.5 * ni for ci, ni in zip(c, n)), box_mid)
    if b < a:
        n = tuple(-v for v in n)
    span = [max(p[i] for p in pts.values()) - min(p[i] for p in pts.values()) for i in range(3)]
    return {"centre": [round(v, 3) for v in c], "normal": [round(v, 3) for v in n],
            "slots": {k: [round(v, 3) for v in p] for k, p in pts.items()}, "span": [round(v, 3) for v in span]}


# the CB radio: the SiSL CB radio (Workshop 1649105151, "Sisl CB Radio with better swing", the maintainer subscribes to it) hangs
# its radio on every truck's "toyhang" locator; the middle of its body, in that locator's frame (its .pmg box, 0x14)
CB_HOOK = "toyhang"
CB_BODY = (0.0008, -0.0524, -0.0669)
SET_NEEDS = {"fridge.pmd": "set3"}      # International LoneStar / LT: the cabinet is an option, set3 = the fridge


def cab_points(game: Game, sets: dict, truck: str, model: str) -> dict:
    """{"fridge": {...}, "cb": {...}} of one interior model, from the game's own locators (empty = none there)."""
    data = game.read(model.strip("/").removesuffix(".pmd") + ".pmg")
    if not data:
        return {}
    m = read_pmg(data, geometry=False)
    out = {}
    if HOOK in m.locators:
        box_mid = tuple((a + b) / 2 for a, b in zip(m.box_min, m.box_max))
        doors = []
        for sm in sets.get(truck, []):
            slots = slots_of(game, sm)
            if slots:
                doors.append((sm, door(m.locators[HOOK], m.loc_rot[HOOK], slots, box_mid)))
        options = [d for d in doors if sm_name(d[0]) in SET_NEEDS]
        if options:          # a cabinet option: only the fridge one is a fridge, only when it is fitted
            sm, d = options[0]
            out["fridge"] = {"at": d["centre"], "near": 1.3, "needs": f"{HOOK}/{SET_NEEDS[sm_name(sm)]}"}
        elif doors:          # the sticker / magnet slots on the fridge door (two sets: the middle of both)
            c = [round(sum(d["centre"][i] for _, d in doors) / len(doors), 3) for i in range(3)]
            out["fridge"] = {"at": c, "near": 1.3}
    hang = [k for k in m.locators if k == CB_HOOK or k.startswith(CB_HOOK + "_")]   # Mack / International: toyhang_0, _1
    if hang:
        h = min(hang, key=lambda k: (k != CB_HOOK, k))
        p = tuple(a + b for a, b in zip(m.locators[h], rotate(m.loc_rot[h], CB_BODY)))
        out["cb"] = {"at": [round(v, 3) for v in p], "near": 1.3}
    return out


def rest_points(m) -> dict:
    """0.74.25.25 (the maintainer 2026-10-31: "the couch - sit and eat a meal there, not a snack like at the wheel - and sleep in
    the bed"; "the couch has the pillow's point, and usually the table next to it has one: use either for Sit and eat"):
    from the game's own locators of a sleeper interior:
      bunk   its "l_pillow" locator: the pillow on the couch / lower bunk - [F] there: Sit and eat, or Sleep
      couch  its "toytable" locator: the table next to it (where table toys go) - [F] there: Sit and eat
    Without a pillow (the Western Star 5700XE sleepers) the bunk from the model's box, marked "estimated"."""
    L = m.locators
    pil, est = L.get("l_pillow"), False
    if pil is None:
        zs = sorted((m.box_min[2], m.box_max[2]))
        if zs[1] < 0.6:
            return {}                                     # no sleeper behind the seats
        pil, est = (1.45, -0.62, zs[1] - 0.35), True
    out = {"bunk": {"at": [round(float(v), 3) for v in pil], "near": 1.8}}
    tab = L.get("toytable")
    if tab is not None:
        out["couch"] = {"at": [round(float(v), 3) for v in tab], "near": 1.5}
    if est:
        out["bunk"]["estimated"] = True
    return out


def sm_name(path: str) -> str:
    return path.rsplit("/", 1)[-1]


def main(argv: list[str]) -> None:
    out = Path(argv[0])
    only = argv[argv.index("--only") + 1] if "--only" in argv else ""
    game = Game()
    sets = set_models()
    rows = interiors()
    models: dict[str, dict] = {}
    for r in rows:
        if only and only not in r["model"]:
            continue
        e = models.setdefault(r["model"], {"truck": r["truck"], "variants": set()})
        e["variants"].add(r["variant"])
    result = {}
    for model, e in sorted(models.items()):
        data = game.read(model.strip("/").removesuffix(".pmd") + ".pmg")
        if not data:
            continue
        m = read_pmg(data, geometry=False)
        if HOOK not in m.locators:
            continue
        box_mid = tuple((a + b) / 2 for a, b in zip(m.box_min, m.box_max))
        found = []
        for sm in sets.get(e["truck"], []):
            slots = slots_of(game, sm)
            if slots:
                found.append({"set": sm, **door(m.locators[HOOK], m.loc_rot[HOOK], slots, box_mid)})
        result[model] = {"truck": e["truck"], "locator": [round(v, 3) for v in m.locators[HOOK]],
                         "rotation": [round(v, 4) for v in m.loc_rot[HOOK]], "doors": found}
        print(model, result[model]["locator"], [(d["set"].split("/")[-1], d["centre"], d["normal"], d["span"])
                                                for d in found], flush=True)
    out.mkdir(parents=True, exist_ok=True)
    (out / "fridge_slots.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(len(result), "interior models with a set_cabinet")


if __name__ == "__main__":
    main(sys.argv[1:])
