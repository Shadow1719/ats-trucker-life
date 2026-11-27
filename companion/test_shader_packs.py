"""0.74.26 (the maintainer 2026-11-03: "graphics close to Snowymoon, without its ghosting and weight"): the Light & visuals
addon's shader packs - only files that match their pinned SHA-256 go in, the levels' effects in ReShade's preset in
order, nothing of ours left when it is switched off (shader_packs.py)."""
import hashlib
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from companion import shader_packs as sp

FX = {"Shaders/A.fx": b"technique A {}", "Shaders/Includes/a.fxh": b"// a", "Textures/X/t.png": b"PNG"}
PACK = {"t": {"repo": "o/r", "commit": "c0ffee", "folder": "TL_T", "licence": "MIT",
              "files": {k: hashlib.sha256(v).hexdigest() for k, v in FX.items()}}}


def zipped(files: dict, root="r-c0ffee") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for k, v in files.items():
            z.writestr(f"{root}/{k}", v)
        z.writestr(f"{root}/Shaders/Unlisted.fx", b"never copied")
    return buf.getvalue()


class ShaderPacksTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bin = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def test_only_the_pinned_files_go_in_where_reshade_finds_them(self):
        with mock.patch.object(sp, "PACKS", PACK):
            self.assertEqual(sp.install(self.bin, get=lambda url: zipped(FX)), ["t"])
            self.assertTrue(sp.installed(self.bin))
            sh = self.bin / "reshade-shaders" / "Shaders" / "TL_T"
            self.assertEqual((sh / "A.fx").read_bytes(), FX["Shaders/A.fx"])
            self.assertTrue((sh / "Includes" / "a.fxh").is_file())             # the .fx's own relative includes
            self.assertTrue((self.bin / "reshade-shaders" / "Textures" / "TL_T" / "t.png").is_file())
            self.assertFalse((sh / "Unlisted.fx").exists())
            self.assertEqual(sp.install(self.bin, get=lambda url: 1 / 0), [])   # in place: nothing downloaded

    def test_a_changed_file_installs_nothing(self):
        bad = dict(FX, **{"Shaders/A.fx": b"technique A { evil }"})
        with mock.patch.object(sp, "PACKS", PACK):
            with self.assertRaises(ValueError):
                sp.install(self.bin, get=lambda url: zipped(bad))
            self.assertFalse((self.bin / "reshade-shaders").exists())

    def test_the_levels_in_the_preset_and_out_again(self):
        pre = self.bin / "ReShadePreset.ini"
        pre.write_text("Techniques=TL_LiveLight@TL_LiveLight.fx,Mine@Mine.fx,TL_Fatigue@TL_Fatigue.fx\n"
                       "TechniqueSorting=TL_LiveLight@TL_LiveLight.fx,Mine@Mine.fx,TL_Fatigue@TL_Fatigue.fx\n\n[Mine.fx]\nA=1\n")
        self.assertTrue(sp.apply_preset(pre, "medium"))
        techs = pre.read_text().splitlines()[0].split("=", 1)[1].split(",")
        self.assertEqual(techs[0], "TL_LiveLight@TL_LiveLight.fx")
        self.assertEqual(techs[-1], "TL_Fatigue@TL_Fatigue.fx")                 # tired eyes stays last
        self.assertEqual(techs[2], "BaBa_Launcher@BaBa_Launcher.fx")             # the Launcher feeds the rest
        self.assertTrue(set(sp.LEVELS["medium"]) <= set(techs))
        sp.apply_preset(pre, "low")
        self.assertNotIn("BaBa_XeGTAO@BaBa_XeGTAO.fx", pre.read_text())
        self.assertFalse(sp.apply_preset(pre, "low"))                            # already so: unchanged
        sp.apply_preset(pre, None)
        self.assertEqual(pre.read_text().splitlines()[0],
                         "Techniques=TL_LiveLight@TL_LiveLight.fx,Mine@Mine.fx,TL_Fatigue@TL_Fatigue.fx")
        self.assertIn("[Mine.fx]", pre.read_text())                              # the player's settings stay

    def test_no_taa_and_no_motion_blur_in_any_level(self):
        # the maintainer: the ghosting and the smeared wheels - motion blur comes later, done properly
        for techs in sp.LEVELS.values():
            self.assertFalse([t for t in techs if any(w in t.lower() for w in ("taa", "dlaa", "flow", "motion"))])
        for pack in sp.PACKS.values():
            self.assertFalse([f for f in pack["files"] if "Flow_Lite" in f or "NIS" in f])   # NC / no licence: never

    def test_reshade_learns_that_the_depth_is_reversed_once(self):
        ini = self.bin / "ReShade.ini"
        ini.write_text("[GENERAL]\nPreprocessorDefinitions=FOO=1\n[INPUT]\nKeyOverlay=35,1,0,0\n")
        self.assertTrue(sp.depth_reversed(ini))
        self.assertIn("PreprocessorDefinitions=FOO=1,RESHADE_DEPTH_INPUT_IS_REVERSED=1", ini.read_text())
        self.assertFalse(sp.depth_reversed(ini))

    def test_switched_off_leaves_nothing_of_ours(self):
        with mock.patch.object(sp, "PACKS", PACK):
            sp.install(self.bin, get=lambda url: zipped(FX))
            sp._write_marker(self.bin, {"level": "low"})
            sp.remove(self.bin)
        self.assertFalse(any(p.is_file() for p in (self.bin / "reshade-shaders").rglob("*")))
        self.assertEqual(sp.marker(self.bin), {})


if __name__ == "__main__":
    unittest.main()
