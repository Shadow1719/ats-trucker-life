"""Trucker Life: the cab phone on the AC vent, built from scratch and exported with SCS Blender Tools.

Run: phone\\build.bat (Blender 3.6 headless with BLENDER_USER_SCRIPTS = bl_user, then the SCS conversion tools).
Units: metres. Blender Z up; the exporter turns it into the game's Y up and Blender -Y into the game's +Z (backwards,
towards the driver), so the screen faces -Y here. The origin is the AC vent face: a rigid vent mount in the `toyac`
slot (the vent air freshener's slot, 18 trucks in 1.60; `set_dashbrd` only has 10).
Output in the project: the model + textures (/vehicle/truck/share/trucker_life/), the accessory definitions
(/def/vehicle/truck/<truck>/accessory/toyac/tl_phone.sii) and the shop icon (/material/ui/accessory/trucker_life/).
"""
import os
import sys

import addon_utils
import bmesh
import bpy
from mathutils import Matrix, Vector

PROJECT = r"C:\ade\tools-scs\phone\project"
REL = "/vehicle/truck/share/trucker_life"
W, H, D = 0.075, 0.150, 0.009          # the phone body (a 6.1" class phone)
SW, SH = 0.068, 0.1403                  # the screen panel: 282 x 582 like the drawn phone's screen (texture 564 x 1164)
PHONE_UP = 0.010                        # the phone's centre a little above the clip
# the trucks whose interiors have the AC-vent toy slot (vanilla def/vehicle/truck/<truck>/accessory/toyac, 1.60)
TRUCKS = ("freightliner.cascadia2019", "freightliner.cascadia2024", "intnational.9900i", "intnational.lonestar",
          "intnational.lt", "kenworth.t680", "kenworth.t680_2022", "kenworth.w900", "mack.anthem", "mack.pinnacle",
          "peterbilt.389", "peterbilt.579", "volvo.vnl", "volvo.vnl2018", "volvo.vnl2025", "westernstar.49x",
          "westernstar.5700xe", "westernstar.57x")

addon_utils.enable("io_scs_tools", default_set=True)
prefs = bpy.context.preferences.addons["io_scs_tools"].preferences.scs_globals
prefs.scs_project_path = PROJECT
prefs.export_output_type = "5"
prefs.export_scope = "scene"
from io_scs_tools.internals.containers import config as _config  # noqa: E402
from io_scs_tools.utils import path as _paths  # noqa: E402

_config.update_shader_presets_path(_paths.get_shader_presets_filepath())   # headless: load the presets now

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)


def _mesh(name, bm):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def box(name, size, centre, m=Matrix()):
    """A box (size w, d, h around centre), then moved by m; UV: one flat projection (the body texture is plain)."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = m @ (Vector((v.co.x * size[0], v.co.y * size[1], v.co.z * size[2])) + Vector(centre))
    uv = bm.loops.layers.uv.new("uv0")
    for f in bm.faces:
        for lp in f.loops:
            lp[uv].uv = (0.5, 0.5)
    return _mesh(name, bm)


def quad(name, sx, sz, y, m):
    """The screen: one quad facing -Y, UV 0..1 over the whole texture (v up = the top of the screen)."""
    bm = bmesh.new()
    hx, hz = sx / 2, sz / 2
    vs = [bm.verts.new(m @ Vector(c)) for c in ((-hx, y, -hz), (hx, y, -hz), (hx, y, hz), (-hx, y, hz))]
    f = bm.faces.new(vs)
    uv = bm.loops.layers.uv.new("uv0")
    for lp, co in zip(f.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
        lp[uv].uv = co
    return _mesh(name, bm)


def texture(rel_dir, name, w, h, paint, tobj=None):
    """A source TGA (32-bit BGRA, bottom-up like Blender: v = 0 at the bottom) in the project; returns its project path
    ("//..." = relative to the SCS project base). tobj: our own .tobj text, written first (the add-on keeps an existing
    one) - e.g. one uncompressed level for the live screen."""
    folder = os.path.join(PROJECT, rel_dir.strip("/").replace("/", os.sep))
    os.makedirs(folder, exist_ok=True)
    px = bytearray()
    for y in range(h):
        for x in range(w):
            r, g, b = paint(x / (w - 1), y / (h - 1))
            px += bytes((int(b * 255 + 0.5), int(g * 255 + 0.5), int(r * 255 + 0.5), 255))
    head = bytes((0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0, w & 255, w >> 8, h & 255, h >> 8, 32, 8))
    with open(os.path.join(folder, name + ".tga"), "wb") as f:
        f.write(head + bytes(px))
    if tobj:
        with open(os.path.join(folder, name + ".tobj"), "w", newline="\n") as f:
            f.write(tobj)
    return "//" + rel_dir.strip("/") + "/" + name + ".tga"


def screen_test(u, v):
    """Placeholder until the live texture: a dark panel, a lighter top bar (v up = top) and a corner mark."""
    if v > 0.93:
        return 0.25, 0.45, 0.75
    if u < 0.12 and v < 0.06:
        return 0.9, 0.3, 0.2                    # bottom-left = (0, 0): shows the UV orientation in game
    return 0.06 + 0.10 * v, 0.08 + 0.10 * v, 0.12 + 0.12 * v


def icon(u, v):
    """The shop icon: a phone outline on transparent-looking dark grey."""
    inside = 0.34 < u < 0.66 and 0.12 < v < 0.88
    screen = 0.37 < u < 0.63 and 0.17 < v < 0.83
    if screen:
        return 0.25, 0.45, 0.75
    return (0.08, 0.08, 0.09) if inside else (0.18, 0.18, 0.2)


def material(name, preset, tex):
    """As the add-on's preset menu does (properties/addon_preferences.py set_shader_presets_item)."""
    from io_scs_tools.internals import shader_presets as _presets
    from io_scs_tools.utils import material as _mat_utils
    m = bpy.data.materials.new(name)
    section = _presets.get_section(preset)
    assert section, "no shader preset " + preset
    m.scs_props.mat_effect_name = section.get_prop_value("Effect")
    _mat_utils.set_shader_data_to_material(m, section)
    m.scs_props.active_shader_preset_name = preset
    m.scs_props.shader_texture_base = tex
    return m


TEX_BODY = texture(REL.strip("/"), "phone_body", 64, 64, lambda u, v: (0.05, 0.05, 0.06))
# the live screen (probe 0.8.8 screen_stream.hpp): 564 x 1164 - a size nothing else uses - one level, uncompressed,
# so the probe can recognise it and render into it
TEX_SCREEN = texture(REL.strip("/"), "phone_screen", 564, 1164, screen_test,
                     "map\t2d\tphone_screen.tga\naddr\tclamp_to_edge\tclamp_to_edge\nnomips\n")   # 0.6: DXT5, made empty
#                    by the game - the probe (0.8.18) swaps it for a live texture of its own (PrismTextureStreamer's lesson)

# the vent mount (origin = the vent face, like the vanilla toyac air freshener: it reaches ~7 mm into the vent and
# ~4 cm out towards the driver): a clip in the slats, a short arm, the cradle, the phone upright in front of it
CLIP_IN, ARM = 0.008, 0.022
back = -ARM                              # the cradle's back face (Blender -Y = towards the driver)
clip = box("mount_clip", (0.016, CLIP_IN, 0.004), (0, CLIP_IN / 2, 0))
arm = box("mount_arm", (0.012, ARM, 0.012), (0, -ARM / 2, 0))
cradle = box("mount_cradle", (W * 0.6, 0.004, H * 0.45), (0, back - 0.002, 0))
lips = [box(f"mount_lip{i}", (0.010, D + 0.006, 0.010), (sx * (W / 2 + 0.002), back - 0.004 - D / 2, 0))
        for i, sx in enumerate((-1, 1))]
phone_c = (0, back - 0.004 - D / 2, PHONE_UP)
body = box("phone_body", (W, D, H), phone_c)
screen = quad("phone_screen", SW, SH, -D / 2 - 0.0004, Matrix.Translation(phone_c))

m_body = material("tl_phone_body", "dif.spec", TEX_BODY)
m_screen = material("tl_phone_screen", os.environ.get("TL_SCREEN_PRESET", "unlit.tex"), TEX_SCREEN)
# eut2.unlit.tex: aux[5] = the luminance it emits (day, night) in nits - 0 (the preset's default) is a black screen.
# The maximum (600 nits by day, 120 at night like a phone's auto-brightness); the probe scales it live from the app's
# brightness slider (default 65 % = ~400 nits by day).
for item, nits in zip(m_screen.scs_props.shader_attribute_aux5, (600.0, 120.0)):
    item["value"] = nits                 # set without the add-on's UI update callback (headless)
parts = (clip, arm, cradle, *lips, body, screen)
for ob in parts:
    ob.data.materials.append(m_screen if ob is screen else m_body)

bpy.ops.object.select_all(action="DESELECT")
for ob in parts:
    ob.select_set(True)
bpy.context.view_layer.objects.active = body
bpy.ops.object.scs_tools_create_scs_root()
root = bpy.context.view_layer.objects.active
root.name = "phone"                      # the file names (phone.pim / .pit); the add-on's rename hook prints a harmless trace
root.scs_props.scs_root_object_allow_custom_path = True
root.scs_props.scs_root_object_export_filepath = "//" + REL.strip("/")

# the shop icon (ui.rfx material beside its texture, like the vanilla dashboard toys)
ICON_DIR = "material/ui/accessory/trucker_life"
texture(ICON_DIR, "phone", 256, 256, icon)
icon_dir = os.path.join(PROJECT, ICON_DIR.replace("/", os.sep))
with open(os.path.join(icon_dir, "phone.tobj"), "w", newline="\n") as f:
    f.write("map\t2d\tphone.tga\naddr\tclamp_to_edge\tclamp_to_edge\nnomips\n")
with open(os.path.join(icon_dir, "phone.mat"), "w", newline="\n") as f:
    f.write('effect : "ui.rfx" {\n\ttexture : "texture" {\n\t\tsource : "phone.tobj"\n'
            '\t\tu_address : clamp\n\t\tv_address : clamp\n\t\tmip_filter : none\n\t}\n}\n')

# the accessory: one small file per truck in the AC-vent slot (like vanilla dlc_toys toyac/air_freshener.sii)
for truck in TRUCKS:
    def_dir = os.path.join(PROJECT, "def", "vehicle", "truck", truck, "accessory", "toyac")
    os.makedirs(def_dir, exist_ok=True)
    with open(os.path.join(def_dir, "tl_phone.sii"), "w", newline="\n") as f:
        f.write("SiiNunit\n{\n"
                f"accessory_addon_int_data : tl_phone.{truck}.toyac\n{{\n"
                '\tname: "Trucker Life phone"\n'
                "\tprice: 120\n\tunlock: 0\n"
                '\ticon: "trucker_life/phone"\n'
                "\tpart_type: aftermarket\n\n"
                '\tinterior_model: "' + REL + '/phone.pmd"\n}\n}\n')

if os.environ.get("TL_PREVIEW"):             # a quick look from the driver's side (Workbench render to a PNG)
    sc = bpy.context.scene
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    cam.location = (0.18, -0.35, 0.12)
    cam.rotation_euler = (Vector((0, -0.03, 0.01)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    sc.camera = cam
    sc.render.engine = "BLENDER_WORKBENCH"
    sc.display.shading.color_type = "TEXTURE"
    sc.render.resolution_x, sc.render.resolution_y = 640, 640
    for m in (m_body, m_screen):                 # a texture node so Workbench shows the screen picture
        m.use_nodes = True
        nt = m.node_tree
        img = bpy.data.images.load(os.path.join(PROJECT, (TEX_SCREEN if m is m_screen else TEX_BODY)[2:]))
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.image = img
    sc.render.filepath = os.environ["TL_PREVIEW"]
    bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(cam)

from io_scs_tools import exp as _exp  # noqa: E402
from io_scs_tools.utils import printout as _printout  # noqa: E402

_printout.immediate_messenger.report_message_and_redraw = lambda *a, **k: None   # no window to redraw headless


class Op:                                # batch_export only needs report() from its operator
    def report(self, kind, msg):
        print("REPORT", kind, msg)


ok = _exp.batch_export(Op(), tuple(bpy.context.scene.objects))
print("EXPORT:", ok, "root:", root.name)
sys.exit(0 if ok else 1)
