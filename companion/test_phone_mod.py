"""0.74.23.40: the vent phone mod 0.7 (a real game screen) - what it holds, and the app putting it in place of ours."""
import tempfile
import unittest
import zipfile
from pathlib import Path

from companion import phone

TRUCK_DEF = "def/vehicle/truck/volvo.vnl2018/accessory/toyac/tl_phone.sii"


class PhoneModTests(unittest.TestCase):
    def test_shipped_mod_is_a_game_screen(self):
        z = zipfile.ZipFile(phone.PHONE_MOD_ASSET)
        names = set(z.namelist())
        d = z.read(TRUCK_DEF).decode()
        self.assertIn("accessory_addon_int_ui_data : tl_phone.volvo.vnl2018.toyac", d)   # same unit name as before
        self.assertIn('ui_path: "/ui/dashboard/trucker_life_phone.sii"', d)
        self.assertIn('ui_drawable_texture_path: "/vehicle/truck/share/trucker_life/phone_ui.tobj"', d)
        self.assertIn("ui_drawable_size: (512, 1024)", d)
        self.assertIn('interior_model: "/vehicle/truck/share/trucker_life/phone.pmd"', d)
        # the model's screen material shows the drawable; the UI script shows our live picture (the probe's 564 x 1164)
        self.assertIn(b"/automat/8b/8bdf0d5ae71d6eb4.mat", z.read("vehicle/truck/share/trucker_life/phone.pmd"))
        self.assertIn(b'source : "/vehicle/truck/share/trucker_life/phone_ui.tobj"', z.read("automat/8b/8bdf0d5ae71d6eb4.mat"))
        self.assertIn(b"/material/ui/trucker_life/phone_live.mat", z.read("ui/dashboard/trucker_life_phone.sii"))
        self.assertIn(b"/vehicle/truck/share/trucker_life/phone_screen.tobj", z.read("material/ui/trucker_life/phone_live.mat"))
        self.assertTrue({"vehicle/truck/share/trucker_life/phone_ui.tobj", "vehicle/truck/share/trucker_life/phone_ui.dds",
                         "vehicle/truck/share/trucker_life/phone_screen.dds", "manifest.sii"} <= names)
        self.assertTrue(z.read("vehicle/truck/share/trucker_life/phone_ui.tobj").endswith(b"/vehicle/truck/share/trucker_life/phone_ui.dds"))
        self.assertEqual(sum(1 for n in names if n.endswith("/toyac/tl_phone.sii")), 18)

    def test_live_texture_is_uncompressed_one_mip(self):
        # 0.8 (2026-11-07): B8G8R8A8 sRGB, one mip, 564 x 1164 - the core copies the phone into the game's own texture
        # as the game made it (no BC texture, no re-formatted view)
        import struct
        z = zipfile.ZipFile(phone.PHONE_MOD_ASSET)
        dds = z.read("vehicle/truck/share/trucker_life/phone_screen.dds")
        self.assertEqual(dds[:4], b"DDS ")
        h, w, mips = struct.unpack_from("<II", dds, 12) + (struct.unpack_from("<I", dds, 28)[0],)
        self.assertEqual((w, h), (564, 1164))
        self.assertLessEqual(mips, 1)
        self.assertEqual(dds[84:88], b"DX10")
        self.assertEqual(struct.unpack_from("<I", dds, 128)[0], 91)       # DXGI_FORMAT_B8G8R8A8_UNORM_SRGB
        self.assertEqual(len(dds), 148 + 564 * 1164 * 4)
        self.assertIn('package_version: "0.8"', z.read("manifest.sii").decode())

    def test_core_copies_at_bind_on_the_owning_device(self):
        src = (Path(__file__).resolve().parents[1] / "tools" / "spf-probe" / "screen_stream.hpp").read_text()
        self.assertIn("D3D11_RESOURCE_MISC_SHARED_KEYEDMUTEX", src)
        self.assertIn("OpenSharedResource", src)
        self.assertIn("copyhit", src)

    def test_update_in_place_only(self):
        mods = Path(tempfile.mkdtemp())
        self.assertEqual(phone.update_phone_mod(mods), [])                    # none of ours: nothing added
        old = mods / "zz_trucker_life_phone_test.scs"
        old.write_bytes(b"old 0.6")
        (mods / "other_mod.scs").write_bytes(b"x")
        self.assertEqual(phone.update_phone_mod(mods), ["zz_trucker_life_phone_test.scs"])
        self.assertEqual(old.read_bytes(), phone.PHONE_MOD_ASSET.read_bytes())   # same name: stays on in the mod manager
        self.assertEqual((mods / "other_mod.scs").read_bytes(), b"x")
        self.assertEqual(phone.update_phone_mod(mods), [])                    # already current: no write


if __name__ == "__main__":
    unittest.main()
