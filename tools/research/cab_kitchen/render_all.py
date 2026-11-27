"""Every sleeper interior of the game, drawn from inside (render_interior.py): one folder per interior model with the
six views, a contact sheet and model.json (variants, which parts each shows, locators). Daycabs are left out (no
kitchen). For the cab kitchen research (where the microwave and the fridge are, if there are any).

    py -3 tools/research/cab_kitchen/render_all.py <out dir> [--only <truck substring>]
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "scs-defs"))

import extract_cabins as ec  # noqa: E402
from PIL import Image  # noqa: E402
from render_interior import GAME, VIEWS, Game, blender, export  # noqa: E402


def interiors() -> list[dict]:
    """[{truck, def, model, variant, cabins}] of every interior the game defines."""
    out = []
    for _origin, path in ec._archives(str(GAME), None):
        try:
            src = ec._Source(path)
        except Exception:  # noqa: BLE001
            continue
        for rel, text in src.truck_files():
            parts = rel.split("/")
            if len(parts) != 6 or parts[4] != "interior" or not rel.endswith(".sii"):
                continue
            for m in re.finditer(r"accessory_interior_data\s*:\s*([\w.]+)\s*\{(.*?)\n\}", text, re.S):
                body = m.group(2)
                model = re.search(r'^\s*model:\s*"([^"]+)"', body, re.M)
                variant = re.search(r"^\s*variant:\s*(\w+)", body, re.M)
                cabins = re.findall(r'suitable_for\[\]:\s*"([^"]+)"', body)
                if model:
                    out.append({"truck": parts[3], "def": "/" + rel, "unit": m.group(1), "model": model.group(1),
                                "variant": variant.group(1) if variant else "default", "cabins": cabins})
    return out


def main(argv: list[str]) -> None:
    out = Path(argv[0])
    only = argv[argv.index("--only") + 1] if "--only" in argv else ""
    cat = json.loads((ROOT / "companion" / "data" / "cabin_catalog.json").read_text(encoding="utf-8"))["cabins"]
    profile = {k: v.get("profile") for k, v in cat.items()}
    rows = [r for r in interiors() if only in r["truck"]]
    by_model: dict[str, dict] = {}
    for r in rows:
        profs = {profile.get(c, "unknown") for c in r["cabins"]}
        if profs and profs <= {"daycab"}:
            continue                                   # a daycab has no kitchen
        e = by_model.setdefault(r["model"], {"model": r["model"], "truck": r["truck"], "variants": {}, "profiles": set()})
        e["variants"].setdefault(r["variant"], []).append(r["unit"])
        e["profiles"] |= profs
    game = Game()
    out.mkdir(parents=True, exist_ok=True)
    index = []
    for model, e in sorted(by_model.items()):
        name = model.strip("/").replace("vehicle/truck/", "").replace("/", "__").replace(".pmd", "")
        folder = out / name
        variant = sorted(e["variants"])[0]
        try:
            info = export(game, model.strip("/").removesuffix(".pmd"), variant, folder)
            if not (folder / "sheet.jpg").exists():
                blender(folder, "render")
                ims = [Image.open(folder / f"view_{v[0]}.png").convert("RGB").resize((640, 400)) for v in VIEWS]
                sheet = Image.new("RGB", (1280, 1200))
                for i, im in enumerate(ims):
                    sheet.paste(im, ((i % 2) * 640, (i // 2) * 400))
                sheet.save(folder / "sheet.jpg", quality=82)
            index.append({"folder": name, "model": model, "truck": e["truck"], "profiles": sorted(e["profiles"]),
                          "variants": {k: v for k, v in e["variants"].items()}, "rendered_variant": variant,
                          "all_model_variants": info["variants"]})
            print("ok", name, flush=True)
        except Exception as exc:  # noqa: BLE001
            print("FAIL", name, type(exc).__name__, exc, flush=True)
            index.append({"folder": name, "model": model, "truck": e["truck"], "error": f"{type(exc).__name__}: {exc}"})
    (out / "index.json").write_text(json.dumps(index, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1:])
