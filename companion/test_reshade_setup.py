"""0.74.25.34: ReShade set up by the app (reshade_setup.py) - the checked download, the install, the preset, remove."""
import hashlib
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from companion import reshade_link as rl
from companion import reshade_setup as rsu

DLL = b"MZ fake ReShade crosire " * 50


def fake_setup(dll=DLL) -> bytes:
    buf = io.BytesIO()
    buf.write(b"MZ the installer's own exe part " * 20)       # the zip is appended to an exe, like ReShade's
    with zipfile.ZipFile(buf, "a") as z:
        z.writestr("ReShade64.dll", dll)
        z.writestr("ReShade64.json", "{}")
    return buf.getvalue()


class Opener:
    def __init__(self, data):
        self.data, self.calls = data, 0

    def __call__(self, req, timeout=None):
        self.calls += 1
        data = self.data

        class R(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        return R(data)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.bin = root / "bin" / "win_x64"
        self.bin.mkdir(parents=True)
        self.docs = root / "docs"
        self.docs.mkdir()
        self.cache = root / "cache"
        self.setup_bytes = fake_setup()
        self.opener = Opener(self.setup_bytes)
        self.p = [mock.patch.object(rsu, "SETUP_SHA256", hashlib.sha256(self.setup_bytes).hexdigest()),
                  mock.patch.object(rsu, "DLL_SHA256", hashlib.sha256(DLL).hexdigest())]
        for p in self.p:
            p.start()
        self.logs = []

    def tearDown(self):
        for p in self.p:
            p.stop()
        self.tmp.cleanup()

    def run_setup(self):
        return rsu.setup(self.bin, self.docs, self.cache, opener=self.opener, log=self.logs.append)


class FetchTests(Base):
    def test_checked_once_then_cached(self):
        dll = rsu.fetch_dll(self.cache, opener=self.opener, log=self.logs.append)
        self.assertEqual(dll.read_bytes(), DLL)
        self.assertIsNotNone(rsu.fetch_dll(self.cache, opener=self.opener, log=self.logs.append))
        self.assertEqual(self.opener.calls, 1)
        self.assertEqual([p.name for p in self.cache.iterdir()], [dll.name])   # the installer is not kept

    def test_a_different_file_is_refused(self):
        bad = Opener(fake_setup(b"something else"))
        self.assertIsNone(rsu.fetch_dll(self.cache, opener=bad, log=self.logs.append))
        self.assertFalse(any(self.cache.glob("*.dll")) if self.cache.exists() else False)

    def test_offline_is_none(self):
        def boom(req, timeout=None):
            raise OSError("offline")
        self.assertIsNone(rsu.fetch_dll(self.cache, opener=boom, log=self.logs.append))


class SetupTests(Base):
    def test_nothing_there_everything_installed_and_on(self):
        self.assertTrue(rsu.needs_setup(self.bin))
        r = self.run_setup()
        self.assertTrue(r["ok"], r)
        self.assertEqual((self.bin / "dxgi.dll").read_bytes(), DLL)
        ini = (self.bin / "ReShade.ini").read_text(encoding="utf-8")
        self.assertIn("KeyOverlay=35,1,0,0", ini)
        self.assertIn("TutorialProgress=4", ini)
        preset = (self.bin / "ReShadePreset.ini").read_text(encoding="utf-8")
        self.assertIn("Techniques=TL_LiveLight@TL_LiveLight.fx,TL_Look@TL_Look.fx,TL_Fatigue@TL_Fatigue.fx", preset)
        found = rl.find(self.bin)
        self.assertTrue(found["addon"] and found["effect"] and found["light_fx"])
        self.assertEqual(rsu.marker(self.bin)["by"], "trucker_life")
        self.assertFalse(rsu.needs_setup(self.bin))

    def test_another_mods_dxgi_is_kept_and_reshade_goes_in_as_d3d11(self):
        (self.bin / "dxgi.dll").write_bytes(b"MZ snowymoon lighting")
        self.assertTrue(self.run_setup()["ok"])
        self.assertEqual((self.bin / "dxgi.dll").read_bytes(), b"MZ snowymoon lighting")
        self.assertEqual((self.bin / "d3d11.dll").read_bytes(), DLL)
        (self.bin / "d3d11.dll").write_bytes(b"MZ other")
        for n in ("ReShade.ini", rsu.MARKER):
            (self.bin / n).unlink()
        r = self.run_setup()
        self.assertEqual(r["error"], "dll_taken")
        self.assertEqual((self.bin / "d3d11.dll").read_bytes(), b"MZ other")

    def test_vulkan_and_opengl(self):
        (self.docs / "config.cfg").write_text('uset r_device "vulkan"\n', encoding="utf-8")
        self.assertEqual(self.run_setup()["error"], "vulkan")
        (self.docs / "config.cfg").write_text('uset r_device "gl"\n', encoding="utf-8")
        self.assertEqual(rsu.renderer_dlls(self.docs), ("opengl32.dll",))
        (self.docs / "config.cfg").write_text('uset r_device ""\n', encoding="utf-8")
        self.assertEqual(rsu.renderer_dlls(self.docs)[0], "dxgi.dll")

    def test_the_players_own_reshade_and_preset_are_kept(self):
        (self.bin / "dxgi.dll").write_bytes(b"MZ ReShade by crosire, his own")
        (self.bin / "ReShade.ini").write_text("[GENERAL]\nPresetPath=.\\Mine.ini\n", encoding="utf-8")
        (self.bin / "Mine.ini").write_text("Techniques=SMAA@SMAA.fx\nTechniqueSorting=SMAA@SMAA.fx\n\n[SMAA.fx]\nX=1\n",
                                           encoding="utf-8")
        self.assertTrue(self.run_setup()["ok"])
        self.assertEqual(self.opener.calls, 0)
        mine = (self.bin / "Mine.ini").read_text(encoding="utf-8")
        self.assertIn("Techniques=TL_LiveLight@TL_LiveLight.fx,TL_Look@TL_Look.fx,SMAA@SMAA.fx,TL_Fatigue@TL_Fatigue.fx", mine)
        self.assertIn("[SMAA.fx]\nX=1", mine)
        rsu.enable_techniques(self.bin)                         # twice = no duplicates
        self.assertEqual((self.bin / "Mine.ini").read_text(encoding="utf-8").count("TL_LiveLight@"), 2)
        r = rsu.remove(self.bin)
        self.assertFalse(r["reshade_removed"])
        self.assertTrue((self.bin / "dxgi.dll").is_file() and (self.bin / "ReShade.ini").is_file())
        self.assertFalse(rl.find(self.bin)["addon"])

    def test_remove_takes_only_what_the_app_put(self):
        (self.bin / "amtrucks.exe").write_bytes(b"game")
        self.run_setup()
        r = rsu.remove(self.bin)
        self.assertTrue(r["ok"] and r["reshade_removed"], r)
        self.assertEqual(sorted(p.name for p in self.bin.iterdir()), ["amtrucks.exe"])

    def test_an_app_update_recopies_our_files(self):
        self.run_setup()
        found = rl.find(self.bin)
        (Path(found["shader_dir"]) / rl.LIGHT_FX).write_text("old", encoding="utf-8")
        self.assertTrue(rsu.needs_setup(self.bin))
        self.assertTrue(self.run_setup()["ok"])
        self.assertFalse(rsu.needs_setup(self.bin))


class PinnedTests(unittest.TestCase):
    def test_the_pinned_installer_when_it_is_on_this_pc(self):
        setup = Path(r"C:\ade\tools-reshade\dl") / f"ReShade_Setup_{rsu.VERSION}_Addon.exe"
        if not setup.is_file():
            self.skipTest("the downloaded installer is only on the dev PC")
        data = setup.read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(), rsu.SETUP_SHA256)
        body = zipfile.ZipFile(io.BytesIO(data)).read("ReShade64.dll")
        self.assertEqual(hashlib.sha256(body).hexdigest(), rsu.DLL_SHA256)


if __name__ == "__main__":
    unittest.main()
