"""Low drawings of every sleeper interior, for the fridge (the maintainer 2026-10-31: "all the trucks, not only the ones I like;
day cabs can be skipped"). 's six views stand up high - the under-bunk and the lower cabinets, where a truck's
fridge usually is, were hardly seen. These five are from a crouch in front of the bunk, looking down at them.

The eye follows each model's bunk (its l_pillow locator: the mattress's height and depth); without one, a 48-inch
sleeper's numbers. Reads 's index.json (the model, its rendered variant), exports each model again from the game
into <work>, and writes view_low_*.jpg, sheet_low.jpg, views_low.json and model.json into <out>/<folder>.

    py -3 tools/research/cab_kitchen/render_low.py <the  folder> <work> <out> [--only <substring>]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "scs-defs"))

from PIL import Image  # noqa: E402
import shutil  # noqa: E402

import subprocess  # noqa: E402

from render_interior import BLENDER, BLENDER_SCRIPT, Game, export  # noqa: E402

# 0.74.25.24: this box has no OpenGL in the background session (Workbench crashes) - Cycles on the CPU instead: the
# same camera, the materials' flat colours as the base colour, a lamp at the eye and a grey world, denoised
CYCLES = BLENDER_SCRIPT.replace('sc.render.engine = "BLENDER_WORKBENCH"', '''sc.render.engine = "CYCLES"
sc.cycles.device = "CPU"
sc.cycles.samples = 10
sc.cycles.max_bounces = 3
sc.render.resolution_percentage = 80
sc.cycles.use_denoising = True
sc.cycles.denoiser = "OPENIMAGEDENOISE"
for ob in sc.objects:
    for slot in ob.material_slots:
        m = slot.material
        if m and m.name[:3] in info["materials"] and m.use_nodes:
            r, g, b = info["materials"][m.name[:3]]["rgb"]
            bs = m.node_tree.nodes.get("Principled BSDF")
            if bs:
                bs.inputs["Base Color"].default_value = (r, g, b, 1.0)
                bs.inputs["Roughness"].default_value = 0.8
                bs.inputs["Specular"].default_value = 0.2
if sc.world is None:
    sc.world = bpy.data.worlds.new("w")
sc.world.color = (0.5, 0.5, 0.5)
lamp = bpy.data.objects.new("lamp", bpy.data.lights.new("lamp", "POINT"))
lamp.data.energy = 60
lamp.data.shadow_soft_size = 0.4
sc.collection.objects.link(lamp)''').replace('''        cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        sc.render.filepath''', '''        cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        lamp.location = b(eye) + Vector((0, 0, 0.15))
        sc.render.filepath''')


def blender(out: Path, mode: str, views) -> None:
    script = out / "_render_cycles.py"
    script.write_text(CYCLES, encoding="utf-8")
    subprocess.run([str(BLENDER), "-b", "--factory-startup", "--python", str(script), "--", str(out), mode,
                    json.dumps(views)], check=True, capture_output=True, timeout=3600)


def low_views(info: dict) -> list:
    """(name, eye, at) in model space, from the model's bunk."""
    p = (info.get("locators") or {}).get("l_pillow")
    zb = float(p[2]) if p else 1.2                      # the bunk's depth (the pillow lies across it)
    zf = max(0.25, zb - 0.70)                           # a crouch in front of the bunk
    return [
        ("low_back", (0.6, -0.50, zf), (0.6, -0.90, zb + 0.6)),        # the under-bunk front
        ("low_back_l", (0.8, -0.50, zf), (-0.5, -0.85, zb + 0.2)),      # the driver-side lower corner
        ("low_back_r", (0.4, -0.50, zf), (1.7, -0.85, zb + 0.2)),       # the passenger-side lower corner
        ("low_left", (0.9, -0.55, zf), (-0.6, -0.70, zf)),              # the driver-side wall, low
        ("low_right", (0.3, -0.55, zf), (1.8, -0.70, zf)),              # the passenger-side wall, low
    ]


def main(argv: list[str]) -> None:
    src, work, out = Path(argv[0]), Path(argv[1]), Path(argv[2])
    only = argv[argv.index("--only") + 1] if "--only" in argv else ""
    index = json.loads((src / "index.json").read_text(encoding="utf-8"))
    game, done = Game(), []
    for e in index:
        name = e.get("folder")
        if not name or e.get("error") or (only and only not in name):
            continue
        w, o = work / name, out / name
        try:
            if not (o / "sheet_low.jpg").exists():
                info = export(game, e["model"].strip("/").removesuffix(".pmd"), e["rendered_variant"], w)
                views = low_views(info)
                blender(w, "render", views=views)
                o.mkdir(parents=True, exist_ok=True)
                ims = []
                for v in views:
                    im = Image.open(w / f"view_{v[0]}.png").convert("RGB")
                    im.save(o / f"view_{v[0]}.jpg", quality=85)
                    ims.append(im.resize((640, 400)))
                sheet = Image.new("RGB", (1280, 1200), (20, 20, 20))
                for i, im in enumerate(ims):
                    sheet.paste(im, ((i % 2) * 640, (i // 2) * 400))
                sheet.save(o / "sheet_low.jpg", quality=82)
                (o / "views_low.json").write_text(json.dumps(views), encoding="utf-8")
                shutil.copy(src / name / "model.json", o / "model.json")
            done.append(name)
            print("ok", name, flush=True)
        except Exception as exc:  # noqa: BLE001
            print("FAIL", name, type(exc).__name__, exc, flush=True)
    print(len(done), "done")


if __name__ == "__main__":
    main(sys.argv[1:])
