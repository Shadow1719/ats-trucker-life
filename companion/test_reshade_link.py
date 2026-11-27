"""0.74.23.38: ReShade - the fatigue look's block, the finder, install / remove (reshade_link.py)."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from companion import reshade_link as rl

LINK_CHECK = Path(r"C:\ade\reshade-build\Release\link_check.exe")


class LevelTest(unittest.TestCase):
    def test_nothing_until_start_then_smooth_to_full(self):
        self.assertEqual(rl.effect_level(0), 0.0)
        self.assertEqual(rl.effect_level(60), 0.0)
        self.assertAlmostEqual(rl.effect_level(80), 0.5)
        self.assertEqual(rl.effect_level(100), 1.0)
        self.assertEqual(rl.effect_level(130), 1.0)
        self.assertLess(rl.effect_level(65), 0.1)                   # a slow start, not a jump
        self.assertEqual(rl.effect_level(None), 0.0)
        self.assertEqual(rl.effect_level(50, start=50), 0.0)
        self.assertAlmostEqual(rl.effect_level(75, start=50), 0.5)


class BlockTest(unittest.TestCase):
    def test_layout_is_64_bytes_like_the_addon(self):
        self.assertEqual(rl.SIZE, 64)
        b = rl.pack(True, 0.5, 0.7, 3, 123456)
        self.assertEqual(len(b), 64)
        self.assertEqual(b[:4], b"TLRS")
        u = rl.unpack(b)
        self.assertTrue(u["on"])
        self.assertAlmostEqual(u["fatigue"], 0.5)
        self.assertAlmostEqual(u["strength"], 0.7, places=5)
        self.assertEqual((u["seq"], u["beat_ms"], u["version"]), (3, 123456, 2))   # 0.74.25.33: v2 = + the live light

    @unittest.skipUnless(sys.platform == "win32", "named shared memory is Windows")
    def test_write_reaches_a_reader_of_the_same_name(self):
        import mmap
        name = "Local\\TruckerLife_ReShade_test_" + str(id(self))
        link = rl.Link(name)
        self.assertTrue(link.write(True, 0.25, 0.8))
        other = mmap.mmap(-1, rl.SIZE, tagname=name)
        u = rl.unpack(other[:rl.SIZE])
        self.assertTrue(u["on"])
        self.assertAlmostEqual(u["fatigue"], 0.25)
        self.assertGreater(u["beat_ms"], 0)
        link.close()                                               # closing says "off" first
        self.assertFalse(rl.unpack(other[:rl.SIZE])["on"])
        other.close()

    @unittest.skipUnless(sys.platform == "win32" and LINK_CHECK.is_file(), "the C++ link check is not built")
    def test_the_cpp_reader_sees_what_python_wrote(self):
        link = rl.Link()                                           # the real name the add-on opens
        try:
            link.write(True, 0.5, 0.6, blur=1.0, desat=0.5)
            out = subprocess.run([str(LINK_CHECK)], capture_output=True, text=True, timeout=20).stdout
        finally:
            link.close()
        self.assertIn("open=1", out)
        self.assertIn("fatigue=0.300", out)                        # 0.5 x 0.6
        self.assertIn("desat=0.500", out)


class FinderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bin = Path(self.tmp.name) / "bin" / "win_x64"
        self.bin.mkdir(parents=True)
        self.assets = Path(self.tmp.name) / "assets"
        self.assets.mkdir()
        (self.assets / rl.ADDON).write_bytes(b"MZ addon")
        for e in rl.EFFECTS:                                      # 0.74.25.33: TL_Fatigue + TL_LiveLight
            (self.assets / e).write_text("// fx", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_no_reshade_nothing_found_nothing_installed(self):
        self.assertFalse(rl.find(self.bin)["found"])
        (self.bin / "dxgi.dll").write_bytes(b"MZ some other dxgi wrapper")
        self.assertFalse(rl.find(self.bin)["found"])
        r = rl.install(self.bin, self.assets)
        self.assertEqual(r["error"], "no_reshade")
        self.assertFalse((self.bin / rl.ADDON).exists())
        self.assertFalse(rl.find(None)["found"])

    def test_default_places_install_and_remove_only_ours(self):
        (self.bin / "dxgi.dll").write_bytes(b"MZ ... ReShade ... crosire ...")
        r = rl.find(self.bin)
        self.assertTrue(r["found"])
        self.assertEqual(r["dll"].name, "dxgi.dll")
        self.assertEqual(r["shader_dir"], self.bin / "reshade-shaders" / "Shaders")
        self.assertFalse(r["addon"] or r["effect"])
        other = self.bin / "reshade-shaders" / "Shaders" / "Other.fx"
        other.parent.mkdir(parents=True)
        other.write_text("// someone else's", encoding="utf-8")
        r = rl.install(self.bin, self.assets)
        self.assertIsNone(r["error"])
        self.assertTrue(r["addon"] and r["effect"])
        r = rl.uninstall(self.bin)
        self.assertFalse(r["addon"] or r["effect"])
        self.assertTrue(other.is_file())                           # theirs stays
        self.assertTrue((self.bin / "dxgi.dll").is_file())

    def test_ini_paths_are_followed(self):
        (self.bin / "ReShade.ini").write_text(
            "[ADDON]\nAddonPath=.\\addons\n\n[GENERAL]\nEffectSearchPaths=.\\fx\\Shaders\\**,.\\more\\**\n", encoding="utf-8")
        r = rl.find(self.bin)
        self.assertTrue(r["found"])                                # a Vulkan layer install leaves only the INI here
        self.assertIsNone(r["dll"])
        self.assertEqual(Path(r["addon_dir"]), (self.bin / "addons").resolve())
        self.assertEqual(Path(r["shader_dir"]), (self.bin / "fx" / "Shaders").resolve())
        r = rl.install(self.bin, self.assets)
        self.assertTrue((self.bin / "addons" / rl.ADDON).is_file())
        self.assertTrue((self.bin / "fx" / "Shaders" / rl.EFFECT).is_file())

    def test_missing_assets(self):
        (self.bin / "ReShade.ini").write_text("[GENERAL]\n", encoding="utf-8")
        self.assertEqual(rl.install(self.bin, Path(self.tmp.name) / "none")["error"], "no_files")


class ShippedTest(unittest.TestCase):
    def test_the_app_ships_both_files(self):
        self.assertTrue((rl.ASSETS / rl.ADDON).is_file())
        fx = (rl.ASSETS / rl.EFFECT).read_text(encoding="utf-8")
        self.assertIn('source = "trucker_life"', fx)
        self.assertIn("technique TL_Fatigue", fx)


class TickTest(unittest.TestCase):
    class App(rl.ReShadeMixin):
        def __init__(self, bin_dir, on=True):
            self.settings = {"reshade_on": on, "reshade_strength": 50, "reshade_from": 60}
            self.logs = []
            self._bin = bin_dir

            class N:
                level = {"fatigue": 80.0}
            self.needs = N()

        def _rs_bin(self):
            return self._bin

        def _log(self, m):
            self.logs.append(m)

    def test_no_reshade_no_block(self):
        with tempfile.TemporaryDirectory() as d:
            app = self.App(Path(d))
            app._rs_tick()
            self.assertIsNone(getattr(app, "_rs_link", None))

    @unittest.skipUnless(sys.platform == "win32", "named shared memory is Windows")
    def test_on_writes_the_level_off_closes(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "ReShade.ini").write_text("[GENERAL]\n", encoding="utf-8")
            app = self.App(Path(d))
            app._rs_tick()
            try:
                self.assertIsNotNone(app._rs_link)
                self.assertEqual(app._rs_last, (80.0, 0.5, 0.5))
            finally:
                app.settings["reshade_on"] = False
                app._rs_tick()
            self.assertIsNone(app._rs_link)


if __name__ == "__main__":
    unittest.main()
