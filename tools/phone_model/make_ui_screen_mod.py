"""Phone mod 0.7 (the maintainer 2026-10-30: "do it like Prism - no more testing, it has to work"): the vent phone becomes a real
game screen, the way the game's own cellphone GPS (dlc_toys cellphone_gps.sii) is made:

- the accessory is an `accessory_addon_int_ui_data`: the game renders a UI script (ui_path) into a drawable texture
  (ui_drawable_texture_path, ui_drawable_size) and the model's screen material shows that texture - the same path
  every working screen in the game takes (GPS, dashboards, digital mirrors);
- our UI script holds one full-screen image: /material/ui/trucker_life/phone_live.mat -> phone_screen.tobj (564 x 1164
  DXT5, the size nothing else uses). The probe (screen_stream.hpp) puts the live phone into that picture; the game draws
  it into its own screen texture itself.

Made from the converted 0.6 package (Blender export + resconvert, build.bat): its model, body and shop icon are kept;
the screen material, the accessory definitions and the manifest are rewritten, the drawable, the UI script and the UI
material are added. Unit names and file paths stay the same, so a phone already in a truck stays there.

Run: py -3 tools/phone_model/make_ui_screen_mod.py <0.6 package> <out .scs>"""
from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

REL = "/vehicle/truck/share/trucker_life"
SCREEN_MAT = "automat/8b/8bdf0d5ae71d6eb4.mat"     # the screen's material in phone.pmd (e4... = the body)
STALE = ("automat/27/27b5c55907a8e2b1.mat",)       # an older screen material nothing uses
DRAWABLE = REL + "/phone_ui.tobj"                  # the game renders our UI script into it; the screen shows it
DRAWABLE_SIZE = (512, 1024)                        # powers of two; ~ the phone's 282 x 582 shape, 1.8 px per unit
UI_PATH = "/ui/dashboard/trucker_life_phone.sii"
LIVE_MAT = "/material/ui/trucker_life/phone_live.mat"
LIVE_TOBJ = REL + "/phone_screen.tobj"            # 564 x 1164 - the probe's live picture goes here
LIVE_DDS = REL + "/phone_screen.dds"
LIVE_W, LIVE_H = 564, 1164
DXGI_B8G8R8A8_UNORM_SRGB = 91
VERSION = "0.8"

# the screen: as before (eut2.unlit.tex, 600 / 120 nits - the probe's brightness slider scales the picture), but it
# shows the game's drawable now instead of a texture file
SCREEN_MAT_TEXT = f'''effect : "eut2.unlit.tex.rfx" {{
\tdiffuse : {{ 1.000000 , 1.000000 , 1.000000 }}
\tluminance_night : 120.000000
\tluminance_output : 600.000000
\ttexture : "texture_base" {{
\t\tsource : "{DRAWABLE}"
\t\tu_address : clamp
\t\tv_address : clamp
\t}}
}}
'''

LIVE_MAT_TEXT = f'''effect : "ui.rfx" {{
\ttexture : "texture" {{
\t\tsource : "{LIVE_TOBJ}"
\t\tu_address : clamp
\t\tv_address : clamp
\t\tmip_filter : none
\t}}
}}
'''

# the UI script: a window of the phone's screen units (282 x 582, like the drawn phone), stretched by the game over the
# drawable; one image over all of it (the vanilla cellphone GPS's own elements are laid out the same way)
UI_TEXT = f'''SiiNunit
{{
ui::window : _nameless.wnd {{
 window_handler: null
 clip_children: true
 keep_aspect: none
 user_string_data: ""
 first_direction_focus_id: 0
 fitting: false
 my_children: 2
 my_children[0]: _nameless._.live
 my_children[1]: _nameless._.background
 coords_l: 0
 coords_r: 282
 coords_t: 582
 coords_b: 0
 area_l: 0
 area_r: 282
 area_t: 582
 area_b: 0
 id: 0
 layer: 0
 tab: -1
 pointer: -1
 my_parent: null
}}

ui::text : _nameless._.live {{
 text: "<img src={LIVE_MAT} xscale=stretch yscale=stretch>"
 coords_l: 0
 coords_r: 282
 coords_t: 582
 coords_b: 0
 area_l: 1
 area_r: 0
 area_t: 0
 area_b: 1
 id: 0
 layer: 1
 tab: -1
 pointer: -1
 my_parent: _nameless.wnd
}}

ui::text : _nameless._.background {{
 text: "<img src=/material/ui/white.mat color=ff000000 xscale=stretch yscale=stretch>"
 coords_l: 0
 coords_r: 282
 coords_t: 582
 coords_b: 0
 area_l: 1
 area_r: 0
 area_t: 0
 area_b: 1
 id: 0
 layer: 0
 tab: -1
 pointer: -1
 my_parent: _nameless.wnd
}}

}}
'''

MANIFEST = f'''SiiNunit
{{
mod_package : .package_name
{{
\tpackage_version: "{VERSION}"
\tdisplay_name: "Trucker Life - cab phone"
\tauthor: "Trucker Life"
\tcategory[]: "interior"
\tdescription_file: ""
\tmp_mod_optional: true
}}
}}
'''


def accessory(text: str) -> str:
    """accessory_addon_int_data -> accessory_addon_int_ui_data with the screen's three lines (name, price, icon, model
    kept)."""
    m = re.search(r"accessory_addon_int(?:_ui)?_data\s*:\s*(\S+)", text)
    assert m, text
    out = text.replace(m.group(0), f"accessory_addon_int_ui_data : {m.group(1)}", 1)
    out = re.sub(r'\n\s*ui_(?:path|drawable_texture_path|drawable_size):[^\n]*', "", out)
    i = out.rindex("}", 0, out.rindex("}"))                  # the unit's own closing brace
    lines = (f'\n\tui_path: "{UI_PATH}"\n\tui_drawable_texture_path: "{DRAWABLE}"\n'
             f"\tui_drawable_size: ({DRAWABLE_SIZE[0]}, {DRAWABLE_SIZE[1]})\n")
    return out[:i].rstrip("\n") + "\n" + lines + out[i:]


def live_dds(bgra=(0x21, 0x11, 0x0A, 0xFF)) -> bytes:
    """0.8 (2026-11-07, the lesson of a public in-cab screen mod - ideas only): the live picture is an UNCOMPRESSED
    B8G8R8A8 sRGB texture with ONE mip (it was DXT5), so the core copies the phone into the game's own texture as the
    game made it - no texture of another format in its place, no re-formatted view (the step that read black).
    A DX10 header like the old file's; filled with the dark stand-in (the game shows it when the core is off)."""
    import struct
    head = struct.pack("<4sIIIIIII44x", b"DDS ", 124, 0x100F, LIVE_H, LIVE_W, LIVE_W * 4, 0, 1)
    pf = struct.pack("<II4s20x", 32, 0x4, b"DX10")
    caps = struct.pack("<IIII4x", 0x1000, 0, 0, 0)
    dx10 = struct.pack("<IIIII", DXGI_B8G8R8A8_UNORM_SRGB, 3, 0, 1, 0)
    return head + pf + caps + dx10 + bytes(bgra) * (LIVE_W * LIVE_H)


def patch_live(src: Path, out: Path) -> None:
    """An existing 0.7 package -> 0.8: the uncompressed live texture and the new version (all else as it is)."""
    zin = zipfile.ZipFile(src)
    tmp = out.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for n in zin.namelist():
            data = zin.read(n)
            if n == "manifest.sii":
                data = MANIFEST.encode()
            elif n == LIVE_DDS.lstrip("/"):
                data = live_dds()
            z.writestr(n, data)
    tmp.replace(out)


def retarget_tobj(tobj: bytes, dds_path: str) -> bytes:
    """A converted (binary) .tobj with another .dds: the path is the last field, an 8-byte length before it."""
    old = tobj[tobj.index(b"/"):]
    n = len(old)
    head = tobj[:-n]
    assert int.from_bytes(head[-8:], "little") == n, "unexpected tobj layout"
    p = dds_path.encode()
    return head[:-8] + len(p).to_bytes(8, "little") + p


def build(src: Path, out: Path) -> list[str]:
    zin = zipfile.ZipFile(src)
    names = zin.namelist()
    assert SCREEN_MAT in names and "vehicle/truck/share/trucker_life/phone.pmd" in names, "not the 0.6 phone package"
    assert SCREEN_MAT.encode() in zin.read("vehicle/truck/share/trucker_life/phone.pmd"), "the model uses another material"
    done = []
    tmp = out.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for n in names:
            if n in STALE or n == LIVE_DDS.lstrip("/"):
                continue
            data = zin.read(n)
            if n == "manifest.sii":
                data = MANIFEST.encode()
            elif n == SCREEN_MAT:
                data = SCREEN_MAT_TEXT.encode()
            elif n.endswith("/accessory/toyac/tl_phone.sii"):
                data = accessory(data.decode("utf-8")).encode()
                done.append(n.split("/")[3])
            z.writestr(n, data)
        # the drawable's own file (the game makes the real texture at ui_drawable_size): a tiny dark picture, like the
        # body's, so the path always resolves
        z.writestr(DRAWABLE.lstrip("/"), retarget_tobj(zin.read("vehicle/truck/share/trucker_life/phone_body.tobj"),
                                                       REL + "/phone_ui.dds"))
        z.writestr((REL + "/phone_ui.dds").lstrip("/"), zin.read("vehicle/truck/share/trucker_life/phone_body.dds"))
        z.writestr(LIVE_MAT.lstrip("/"), LIVE_MAT_TEXT.encode())
        z.writestr(LIVE_DDS.lstrip("/"), live_dds())          # 0.8: uncompressed, one mip (over the 0.6 DXT5 one)
        z.writestr(UI_PATH.lstrip("/"), UI_TEXT.encode())
    tmp.replace(out)
    return done


if __name__ == "__main__":
    if sys.argv[1] == "--live-rgba":                 # py -3 make_ui_screen_mod.py --live-rgba <0.7 .scs> <out .scs>
        patch_live(Path(sys.argv[2]), Path(sys.argv[3]))
        print(f"phone mod {VERSION}: live texture uncompressed -> {sys.argv[3]}")
        raise SystemExit(0)
    trucks = build(Path(sys.argv[1]), Path(sys.argv[2]))
    print(f"phone mod {VERSION}: {len(trucks)} trucks -> {sys.argv[2]}")
