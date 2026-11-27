"""Are the set_cabinet slots really on a fridge in every cab? (the maintainer: "are you sure those are all fridges? they can be
other things too" - set_cabinet means "cabinet"; on the LoneStar / LT it is an option: cabinet, dresser, fridge or
utility.) Two independent checks per interior model:
  1. GPT's own fridge candidate (found on the drawings without knowing the slots): a ray through its pixel,
     the distance to the slots' middle;
  2. a drawing from in front of the slots' door, with the slots marked, to look at.

    py -3 tools/research/cab_kitchen/check_fridges.py <findings_gpt.json> <out dir>
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "scs-defs"))

from fridge_slots import door, read_pmg, set_models, slots_of, HOOK  # noqa: E402
from render_interior import Game, blender, project  # noqa: E402

WORK = Path(r"C:\ade\work\cab_kitchen")


def main(argv: list[str]) -> None:
    from PIL import Image, ImageDraw
    gpt = json.loads(Path(argv[0]).read_text(encoding="utf-8"))["interiors"]
    out = Path(argv[1])
    out.mkdir(parents=True, exist_ok=True)
    index = {r["folder"]: r for r in json.loads((WORK / "index.json").read_text(encoding="utf-8")) if not r.get("error")}
    game, sets = Game(), set_models()
    report, tiles = {}, []
    done_models = {}
    for key, row in sorted(index.items()):
        model = row["model"]
        data = game.read(model.strip("/").removesuffix(".pmd") + ".pmg")
        m = read_pmg(data, geometry=False)
        if HOOK not in m.locators:
            continue
        box_mid = tuple((a + b) / 2 for a, b in zip(m.box_min, m.box_max))
        doors = [door(m.locators[HOOK], m.loc_rot[HOOK], s, box_mid) for s in
                 (slots_of(game, sm) for sm in sets.get(row["truck"], [])) if s]
        if not doors:
            continue
        d = doors[0]
        c, n = d["centre"], d["normal"]
        rec = {"slots_centre": c, "normal": n}
        fr = (gpt.get(key) or {}).get("fridge") or {}
        if fr.get("px") and fr.get("view"):
            folder = WORK / key
            blender(folder, "pick", fr["view"], str(fr["px"][0]), str(fr["px"][1]))
            pick = json.loads((folder / "pick.json").read_text(encoding="utf-8"))
            if pick.get("hit"):
                rec["gpt_candidate"] = [round(v, 3) for v in pick["model"]]
                rec["gpt_distance_m"] = round(math.dist(pick["model"], c), 2)
                rec["gpt_confidence"] = fr.get("confidence")
        # a drawing from in front of the door (0.9 m out along its normal, a little above), slots marked
        eye = [c[0] + n[0] * 0.9, c[1] + 0.25, c[2] + n[2] * 0.9]
        views = [["door", eye, c]]
        same = done_models.get(json.dumps(d["slots"]))
        if same is None:
            blender(WORK / key, "render", views=views)
            im = Image.open(WORK / key / "view_door.png").convert("RGB")
            dr = ImageDraw.Draw(im)
            for p in d["slots"].values():
                xy = project(eye, c, p)
                if xy:
                    dr.ellipse([xy[0] - 9, xy[1] - 9, xy[0] + 9, xy[1] + 9], outline=(255, 40, 40), width=4)
            dr.text((12, 10), key, fill=(255, 255, 0))
            im.save(out / f"{key}.jpg", quality=85)
            tiles.append((key, out / f"{key}.jpg"))
            done_models[json.dumps(d["slots"])] = key
        else:
            rec["same_slots_as"] = same
        report[key] = rec
        print(key, rec, flush=True)
    (out / "check_fridges.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    # one contact sheet
    ims = [Image.open(p).resize((640, 400)) for _, p in tiles]
    cols = 3
    sheet = Image.new("RGB", (640 * cols, 400 * ((len(ims) + cols - 1) // cols)), (20, 20, 20))
    for i, im in enumerate(ims):
        sheet.paste(im, ((i % cols) * 640, (i // cols) * 400))
    sheet.save(out / "sheet.jpg", quality=80)
    print(len(report), "models,", len(tiles), "drawings")


if __name__ == "__main__":
    main(sys.argv[1:])
