"""The engine smoke part (companion/smoke_mod.py): the hookup unit in the game's fields with our sprite, the converted
sprite files shipped, the part written as a mod file."""
import tempfile
import unittest
import zipfile
from pathlib import Path

from companion import smoke_mod as sm


class UnitTest(unittest.TestCase):
    def test_unit_text(self):
        t = sm.unit_text(sm.params(None))
        self.assertTrue(t.startswith("SiiNunit\n{\n"))
        self.assertIn("model_particle : model.particle.smoke_new {", t)
        self.assertEqual(t.count("particle_gen : "), 3)
        self.assertEqual(t.count(' model_path: "/model/particle/tl_smoke.pmd"'), 3)
        self.assertEqual(t.count(" model_look: tl"), 3)
        self.assertEqual(t.count(" key_color[4]: 4294967295"), 3)        # opaque white: the texture's own colour
        self.assertIn(" particles_max_count: 40\n", t)
        self.assertIn(" relative_space: true\n", t)                        # the tip rides with the truck
        self.assertEqual(t.count("{"), t.count("}"))

    def test_params_scale_and_clamp(self):
        p = sm.params({"density": 9, "size": "x", "rise": 0.5})
        self.assertEqual((p["density"], p["size"], p["rise"]), (2.5, 1.0, 0.5))
        t = sm.unit_text(p)
        self.assertIn(" particles_max_count: 100\n", t)
        self.assertIn(" flow_speed: (0.00, 0.65, -2.20)\n", t)

    def test_assets_shipped(self):
        a = sm.assets()
        for name in ("model/particle/tl_smoke.pmd", "model/particle/tl_smoke.pmg", "model/particle/tl_pipe.tobj",
                     "model/particle/tl_pipe.dds"):
            self.assertIn(name, a)
        self.assertTrue(any(n.startswith("automat/") and n.endswith(".mat") for n in a))
        mat = next(v for n, v in a.items() if n.endswith(".mat"))
        self.assertIn(b"/model/particle/tl_pipe.tobj", mat)
        dds = a["model/particle/tl_pipe.dds"]
        self.assertEqual(dds[:4], b"DDS ")
        self.assertEqual(int.from_bytes(dds[12:16], "little"), 260)     # height
        self.assertEqual(int.from_bytes(dds[16:20], "little"), 260)     # width: the probe's marker

    def test_apply_writes_the_part(self):
        with tempfile.TemporaryDirectory() as tmp:
            mods = Path(tmp)
            out, rep = sm.apply({"density": 1.2}, mods=mods)
            self.assertTrue(rep["ok"])
            self.assertEqual(out, mods / sm.OUT_NAME)
            with zipfile.ZipFile(out) as z:
                names = set(z.namelist())
                self.assertIn("manifest.sii", names)
                self.assertIn("unit/hookup/smoke_new.sii", names)
                self.assertIn("model/particle/tl_smoke.pmd", names)
                self.assertIn(b"particles_max_count: 48", z.read("unit/hookup/smoke_new.sii"))
            self.assertTrue(sm.remove(mods))
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
