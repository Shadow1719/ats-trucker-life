"""companion/data/cab_kitchen.json: per interior model the points you look at in the cab, and which interior model
(and trim) each interior and each cabin uses (the game's own defs).
  microwave  findings.json (found on the drawings of render_all.py -  - measured with a ray, apply_gpt.py)
  fridge     the game's own: the sticker / magnet slots of the "set_cabinet" set are on its door (fridge_slots.py) -
             only where the maintainer saw a fridge there in game (findings.json fridge_confirmed: set_cabinet is a "cabinet")
  cb         the game's own: the "toyhang" locator the SiSL CB radio hangs on (fridge_slots.py)
  bunk       the game's own: the "l_pillow" locator, the couch / lower bunk (fridge_slots.rest_points) - sleepers only
  couch      the game's own: the "toytable" locator, the table next to it (rest_points)
  marks.json the maintainer's own points, marked in game (Settings > Debug > CAB POINTS) - they win over everything
An interior model without a point has none of it in the app.

    py -3 tools/research/cab_kitchen/build_data.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
from fridge_slots import cab_points, rest_points, set_models  # noqa: E402
from pmg import read_pmg  # noqa: E402
from render_all import interiors  # noqa: E402
from render_interior import Game  # noqa: E402


def main() -> None:
    findings = json.loads((HERE / "findings.json").read_text(encoding="utf-8"))
    cat = json.loads((ROOT / "companion" / "data" / "cabin_catalog.json").read_text(encoding="utf-8"))["cabins"]
    rows = interiors()
    def_model = {r["def"]: r["model"] for r in rows}
    def_variant = {r["def"]: r["variant"] for r in rows}
    game, sets = Game(), set_models()
    models = {}
    confirmed = set(findings.get("fridge_confirmed") or [])     # a fridge only where the maintainer saw one in game
    profile = {k: v.get("profile") for k, v in cat.items()}
    for model, truck in sorted({(r["model"], r["truck"]) for r in rows}):
        pts = cab_points(game, sets, truck, model)
        if model not in confirmed:
            pts.pop("fridge", None)
        mine = [r for r in rows if r["model"] == model]
        sleeper = {r["variant"] for r in mine if any(profile.get(c, "unknown") != "daycab" for c in r["cabins"])}
        if sleeper:                                     # a bunk and a seat only where a sleeper uses the model
            data = game.read(model.strip("/").removesuffix(".pmd") + ".pmg")
            rest = rest_points(read_pmg(data, geometry=False)) if data else {}
            if sleeper != {r["variant"] for r in mine}:  # shared with day cabs (old T680, 389, 579, old VNL)
                for v in rest.values():
                    v["variants"] = sorted(sleeper)
            pts.update(rest)
        if pts:
            models[model] = pts
    for model, f in findings.get("models", {}).items():
        keep = {k: v for k, v in f.items() if k in ("microwave", "fridge") and isinstance(v, dict) and v.get("at")}
        models[model] = {**models.get(model, {}), **keep, "checked": f.get("checked", ""), "note": f.get("note", "")}
    marks = HERE / "marks.json"                         # the maintainer's in-game marks: they win
    if marks.is_file():
        for model, kinds in (json.loads(marks.read_text(encoding="utf-8")).get("models") or {}).items():
            for kind, v in kinds.items():
                if isinstance(v, dict) and isinstance(v.get("at"), list):
                    models.setdefault(model, {})[kind] = {**v, "marked": True}
    cabins = {}
    for unit, c in cat.items():
        model = def_model.get(c.get("default_interior") or "")
        stem = Path(c.get("data_path") or "").stem
        if model and c.get("truck") and stem:
            cabins[f"{c['truck']}:{stem}"] = model
    out = {"schema": 1, "source": "the game's interior models (tools/research/cab_kitchen)",
           "space": "interior model: the driver's head = 0,0,0; x right, y up, z back; metres",
           "models": models, "cabins": cabins, "interiors": def_model, "variants": def_variant}
    path = ROOT / "companion" / "data" / "cab_kitchen.json"
    path.write_text(json.dumps(out, indent=1, sort_keys=True), encoding="utf-8")
    n = {k: sum(1 for m in models.values() if k in m) for k in ("microwave", "fridge", "cb", "bunk", "couch")}
    print(f"{path}: {n} of {len(models)} models, {len(cabins)} cabins, {len(def_model)} interiors")


if __name__ == "__main__":
    main()
