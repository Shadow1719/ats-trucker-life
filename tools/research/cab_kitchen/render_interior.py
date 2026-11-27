"""Pictures of a truck interior straight from the game's model, to see where the microwave and the fridge are (and if
there are any). Blender 3.6 (C:/ade/tools-scs/blender36) draws it headless: no textures (the game packs them), each
material its own colour, cavity and shadows on - enough to tell a microwave door from a cabinet.

    py -3 tools/research/cab_kitchen/render_interior.py <archive.scs> <model path without extension> <variant> <out dir>
    py -3 tools/research/cab_kitchen/render_interior.py --pick <out dir> <view> <px> <py>   (a pixel -> model x y z)

Views are from inside the cab (model coordinates: the driver's head is 0,0,0; x right, y up, z back)."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "scs-defs"))

from hashfs import HashFS  # noqa: E402
from pmg import read_pmd, read_pmg  # noqa: E402

GAME = Path(r"C:\Program Files (x86)\Steam\steamapps\common\American Truck Simulator")
BLENDER = Path(r"C:\ade\tools-scs\blender36\blender.exe")

# (name, eye, look at) in model coordinates
VIEWS = (                    # behind the sleeper curtain (it is left out), standing
    ("back", (0.6, 0.35, 0.35), (0.6, 0.0, 2.0)),
    ("back_up", (0.6, 0.0, 0.4), (0.6, 1.0, 2.0)),
    ("left", (0.6, 0.3, 1.0), (-0.6, 0.3, 1.0)),
    ("right", (0.6, 0.3, 1.0), (1.8, 0.3, 1.0)),
    ("front", (0.6, 0.3, 1.7), (0.6, 0.1, 0.0)),
    ("front_up", (0.6, 0.0, 1.6), (0.6, 1.1, 0.2)),
)
SKIP = ("curtain", "fabric_net")    # the sleeper curtain and the bunk net hide the rest


def colour(tex_names: list[str]) -> tuple:
    t = " ".join(tex_names).lower()
    for key, rgb in (("glass", (0.55, 0.75, 0.95)), ("black", (0.05, 0.05, 0.05)), ("gps", (0.1, 0.4, 0.9)),
                     ("dashboard", (0.1, 0.4, 0.9)), ("chrome", (0.85, 0.85, 0.9)), ("alumin", (0.75, 0.75, 0.78)),
                     ("wood", (0.55, 0.36, 0.2)), ("carpet", (0.2, 0.2, 0.22)), ("rubber", (0.15, 0.15, 0.15)),
                     ("curtain", (0.35, 0.3, 0.45)), ("bed", (0.45, 0.4, 0.55)), ("fabric", (0.45, 0.47, 0.5)),
                     ("belt", (0.12, 0.12, 0.14)), ("decal", (0.95, 0.85, 0.2)), ("detail", (0.62, 0.6, 0.58)),
                     ("plastic", (0.68, 0.68, 0.66)), ("perf", (0.58, 0.6, 0.62)), ("gray", (0.7, 0.7, 0.7)),
                     ("color", (0.6, 0.15, 0.15)), ("chassis", (0.3, 0.3, 0.3))):
        if key in t:
            return rgb
    return (0.6, 0.6, 0.6)


class Game:
    def __init__(self, extra: list[Path] | None = None):
        self.arch = []
        for p in sorted(GAME.glob("*.scs")) + list(extra or []):
            try:
                self.arch.append(HashFS(str(p)))
            except Exception:  # noqa: BLE001
                pass

    def read(self, path: str) -> bytes | None:
        path = path.lstrip("/")
        for a in self.arch:
            if a.has(path):
                return a.read(path)
        return None


def material_textures(game: Game, mat_path: str) -> list[str]:
    raw = game.read(mat_path)
    if not raw:
        return []
    body = raw.decode("utf-8", "replace")
    return [Path(x).stem for x in re.findall(r'source\s*:\s*"([^"]+\.tobj)"', body)]


def export(game: Game, model: str, variant: str, out: Path) -> dict:
    """The model as an OBJ in Blender's axes (x, -z, y), one group per material, only the variant's parts."""
    pmd = read_pmd(game.read(model + ".pmd"))
    m = read_pmg(game.read(model + ".pmg"))
    vis = pmd["visible"].get(variant) or next(iter(pmd["visible"].values()), [])
    part_names = list(m.parts)
    shown = {name for i, name in enumerate(part_names) if i >= len(vis) or vis[i]}
    out.mkdir(parents=True, exist_ok=True)
    mats = {}
    lines, base = [], 1
    for p in m.pieces:
        if p.part and p.part not in shown:
            continue
        mname = f"m{p.material:02d}"
        if mname not in mats:
            tex = material_textures(game, pmd["materials"][p.material]) if p.material < len(pmd["materials"]) else []
            mats[mname] = {"textures": tex, "rgb": colour(tex)}
        if any(s in " ".join(mats[mname]["textures"]) for s in SKIP):
            continue
        lines.append(f"o piece{p.index:02d}_{mname}")
        lines.append(f"usemtl {mname}")
        lines += [f"v {x:.4f} {-z:.4f} {y:.4f}" for x, y, z in p.verts]
        lines += [f"f {a + base} {b + base} {c + base}" for a, b, c in p.tris]
        base += len(p.verts)
    (out / "model.obj").write_text("\n".join(lines), encoding="utf-8")
    info = {"model": model, "variant": variant, "variants": pmd["variants"], "shown_parts": sorted(shown),
            "materials": mats, "locators": m.locators, "box": [m.box_min, m.box_max]}
    (out / "model.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    return info


BLENDER_SCRIPT = r'''
import bpy, json, sys, math
from mathutils import Vector
args = sys.argv[sys.argv.index("--") + 1:]
out, mode = args[0], args[1]
info = json.load(open(out + "/model.json"))
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.wm.obj_import(filepath=out + "/model.obj", forward_axis="Y", up_axis="Z")
for ob in bpy.context.scene.objects:
    for slot in ob.material_slots:
        m = slot.material
        if m and m.name[:3] in info["materials"]:
            r, g, b = info["materials"][m.name[:3]]["rgb"]
            m.diffuse_color = (r, g, b, 1.0)
sc = bpy.context.scene
sc.render.engine = "BLENDER_WORKBENCH"
sc.display.shading.light = "STUDIO"
sc.display.shading.color_type = "MATERIAL"
sc.display.shading.show_cavity = True
sc.display.shading.show_shadows = True
sc.display.shading.show_backface_culling = False
sc.render.resolution_x, sc.render.resolution_y = 1280, 800
cam_data = bpy.data.cameras.new("cam")
cam_data.lens_unit = "FOV"
cam_data.angle = math.radians(100)
cam_data.clip_start = 0.02
cam = bpy.data.objects.new("cam", cam_data)
sc.collection.objects.link(cam)
sc.camera = cam
def b(p):  # model -> blender
    return Vector((p[0], -p[2], p[1]))
views = json.loads(args[2])
if mode == "render":
    for name, eye, at in views:
        cam.location = b(eye)
        d = b(at) - b(eye)
        cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        sc.render.filepath = out + "/view_" + name + ".png"
        bpy.ops.render.render(write_still=True)
else:  # pick: view name, px, py -> the first surface along that pixel's ray
    name, px, py = args[3], float(args[4]), float(args[5])
    eye, at = next((v[1], v[2]) for v in views if v[0] == name)
    cam.location = b(eye)
    cam.rotation_euler = (b(at) - b(eye)).to_track_quat("-Z", "Y").to_euler()
    bpy.context.view_layer.update()
    W, H = sc.render.resolution_x, sc.render.resolution_y
    fx = math.tan(cam_data.angle / 2)          # horizontal half-width at distance 1 (sensor fit auto: width)
    nx, ny = (px / W) * 2 - 1, 1 - (py / H) * 2
    dirc = Vector((nx * fx, ny * fx * H / W, -1.0))
    world = cam.matrix_world.to_3x3() @ dirc
    dg = bpy.context.evaluated_depsgraph_get()
    hit, loc, normal, idx, ob, mat = sc.ray_cast(dg, cam.location, world.normalized())
    res = {"hit": hit}
    if hit:
        res.update(model=[loc.x, loc.z, -loc.y], object=ob.name, normal=[normal.x, normal.z, -normal.y])
    open(out + "/pick.json", "w").write(json.dumps(res))
'''


def blender(out: Path, mode: str, *extra: str, views=VIEWS) -> None:
    script = out / "_render.py"
    script.write_text(BLENDER_SCRIPT, encoding="utf-8")
    subprocess.run([str(BLENDER), "-b", "--factory-startup", "--python", str(script), "--", str(out), mode,
                    json.dumps(views), *extra], check=True, capture_output=True, timeout=900)


def project(eye, at, p, w: int = 1280, h: int = 800, fov_deg: float = 100.0):
    """The pixel of the model point p in a view from eye to at (the same camera as the drawings), None if behind."""
    import math
    b = lambda v: (v[0], -v[2], v[1])  # noqa: E731  model -> blender
    e, a, q = b(eye), b(at), b(p)
    f = [a[i] - e[i] for i in range(3)]
    n = math.sqrt(sum(c * c for c in f))
    f = [c / n for c in f]
    up = (0.0, 0.0, 1.0)
    r = [f[1] * up[2] - f[2] * up[1], f[2] * up[0] - f[0] * up[2], f[0] * up[1] - f[1] * up[0]]
    n = math.sqrt(sum(c * c for c in r))
    r = [c / n for c in r]
    u = [r[1] * f[2] - r[2] * f[1], r[2] * f[0] - r[0] * f[2], r[0] * f[1] - r[1] * f[0]]
    d = [q[i] - e[i] for i in range(3)]
    z = sum(d[i] * f[i] for i in range(3))
    if z <= 0.01:
        return None
    fx = math.tan(math.radians(fov_deg) / 2)
    nx = sum(d[i] * r[i] for i in range(3)) / (z * fx)
    ny = sum(d[i] * u[i] for i in range(3)) / (z * fx * h / w)
    return ((nx + 1) / 2 * w, (1 - ny) / 2 * h)


def main(argv: list[str]) -> None:
    if argv[:1] == ["--pick"]:
        out = Path(argv[1])
        blender(out, "pick", argv[2], argv[3], argv[4])
        print((out / "pick.json").read_text(encoding="utf-8"))
        return
    archive, model, variant, out = argv[0], argv[1].lstrip("/"), argv[2], Path(argv[3])
    game = Game([Path(archive)] if archive and Path(archive).is_file() else None)
    info = export(game, model, variant, out)
    blender(out, "render")
    print(json.dumps({k: info[k] for k in ("model", "variant", "variants", "shown_parts")}))


if __name__ == "__main__":
    main(sys.argv[1:])
