""" findings -> findings.json: every microwave it saw ("present": true, a pixel in a view) is measured with a
ray through that pixel in our own drawing (render_interior.py --pick), and the piece it hits says in which of the
model's interior trims (variants) it is there. Unsure / absent ones are left out (no kitchen there).

    py -3 tools/research/cab_kitchen/apply_gpt.py <findings_gpt.json> [work dir]
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "scs-defs"))

from pmg import read_pmd, read_pmg  # noqa: E402
from render_interior import Game, blender  # noqa: E402

WORK = Path(r"C:\ade\work\cab_kitchen")


def trims_showing(game: Game, model: str, piece: int) -> tuple[list, list]:
    """(variants that show this piece, all variants) of the model."""
    base = model.strip("/").removesuffix(".pmd")
    pmd = read_pmd(game.read(base + ".pmd"))
    m = read_pmg(game.read(base + ".pmg"), geometry=False)
    names = list(m.parts)
    part = m.pieces[piece].part if 0 <= piece < len(m.pieces) else ""
    idx = names.index(part) if part in names else -1
    shown = [v for v, row in pmd["visible"].items() if idx < 0 or idx >= len(row) or row[idx]]
    return shown, list(pmd["visible"])


def main(argv: list[str]) -> None:
    gpt = json.loads(Path(argv[0]).read_text(encoding="utf-8"))["interiors"]
    work = Path(argv[1]) if len(argv) > 1 else WORK
    index = {r["folder"]: r for r in json.loads((work / "index.json").read_text(encoding="utf-8")) if not r.get("error")}
    path = HERE / "findings.json"
    findings = json.loads(path.read_text(encoding="utf-8"))
    models = findings.setdefault("models", {})
    game = Game()
    for key, f in sorted(gpt.items()):
        mw = f.get("microwave") or {}
        if mw.get("present") is not True or not mw.get("px") or not mw.get("view") or key not in index:
            continue
        folder = work / key
        px, py = mw["px"]
        blender(folder, "pick", mw["view"], str(px), str(py))
        pick = json.loads((folder / "pick.json").read_text(encoding="utf-8"))
        if not pick.get("hit"):
            print("MISS", key, mw)
            continue
        model = index[key]["model"]
        piece = int(re.match(r"piece(\d+)_", pick["object"]).group(1))
        shown, every = trims_showing(game, model, piece)
        at = [round(v, 3) for v in pick["model"]]
        entry = models.setdefault(model, {})
        entry["microwave"] = {"at": at, "near": 1.0, **({"variants": shown} if set(shown) != set(every) else {})}
        entry["checked"] = (f"2026-10-29 GPT REQ_098 ({mw.get('confidence')}): {mw.get('evidence', '')} "
                            f"- measured by Claude: a ray through {mw['view']} {px},{py} hits {pick['object']}")
        print(f"{key:55s} {at} piece {piece} trims {'all' if set(shown) == set(every) else shown}", flush=True)
    path.write_text(json.dumps(findings, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1:])
