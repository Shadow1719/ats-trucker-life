"""0.74.26 (the maintainer: "our brakes + the physics mod I use - kept apart they do not get along"): the brakes layer in Base -
built again when the physics in use changes, the Mod Manager order checked, our mod put on top (physics_ui.py)."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from companion import physics_mod as pm
from companion import physics_ui as pu
from companion import profile_config as pc
from companion.test_profile_config import _write_profile

PHYS = "physics_data : physics.data {\n brake_torque_factor: 1.0\n max_brake_temperature: 400\n}\n"


class Settings(dict):
    def set(self, k, v):
        self[k] = v


class App(pu.PhysicsMixin):
    def __init__(self, part):
        self.settings, self.logs, self._part = Settings(phys_preset="real"), [], part

    def _physics_part(self):
        return self._part

    def t(self, key, **kw):
        return key + (":" + ",".join(f"{k}={v}" for k, v in sorted(kw.items())) if kw else "")

    def _log(self, text):
        self.logs.append(text)


class PhysicsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.part = Path(self.tmp.name) / "zz_trucker_life_physics.scs"
        self.written = []
        p = mock.patch.object(pm, "write", side_effect=lambda text, rep, out: self.written.append(text) or out)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_built_again_only_when_the_physics_in_use_changes(self):
        a = App(self.part)
        with mock.patch.object(pm, "choose_base", return_value=("zeemods.physics_mod_v1.5.scs", PHYS)):
            self.assertIsNotNone(a._physics_build())
            self.assertIsNone(a._physics_build())                    # the same base: nothing to do
        with mock.patch.object(pm, "choose_base", return_value=("zeemods.physics_mod_v1.6.scs", PHYS + "#v1.6\n")):
            self.assertIsNotNone(a._physics_build())
        self.assertEqual(len(self.written), 2)
        self.assertIn("max_brake_temperature: 320", self.written[0])   # only the brake keys change

    def order(self, order, base_label="zeemods.physics_mod_v1.5.scs"):
        pkgs = [(base_label, Path("zeemods.physics_mod_v1.5.scs"))]
        with mock.patch.object(pm, "choose_base", return_value=(base_label, PHYS)), \
                mock.patch("companion.mod_sources.active_order", return_value=order), \
                mock.patch("companion.mod_sources.mod_packages", return_value=pkgs):
            return App(self.part)._physics_order()["order"]

    def test_the_mod_order(self):
        self.assertEqual(self.order(["zz_trucker_life", "zeemods.physics_mod_v1.5"]), "ok")
        self.assertEqual(self.order(["zeemods.physics_mod_v1.5", "zz_trucker_life"]), "below")
        self.assertEqual(self.order(["zeemods.physics_mod_v1.5"]), "off")
        self.assertEqual(self.order(None), "unknown")
        self.assertEqual(self.order(["zz_trucker_life"], "def.scs (vanilla)"), "ok")   # the game's own physics

    def test_our_mod_goes_to_the_top_of_the_profile(self):
        root = Path(self.tmp.name)
        prof = _write_profile(root, "41", "P", ["zeemods.physics_mod_v1.5|Physics", "other|O", "zz_trucker_life|ATS Trucker Life"])
        self.assertTrue(pc.mod_to_top(prof, "zz_trucker_life"))
        mods = pc._mods(pc._payload((prof / "profile.sii").read_bytes()))
        self.assertEqual(mods[0], "zz_trucker_life|ATS Trucker Life")
        self.assertEqual(len(mods), 3)
        self.assertTrue(list(prof.glob("profile.sii.profcfg-*.bak")))       # the old one kept
        self.assertFalse(pc.mod_to_top(prof, "zz_trucker_life"))              # already on top

    def test_base_has_the_brakes_and_no_economy(self):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "deploy"))
        import base_build
        fw = base_build.modules()
        short = {m.split(".")[-1] for m in fw + base_build.addon_modules(fw)["physics"]}
        self.assertTrue({"physics_ui", "physics_mod", "mod_bundle", "sii_text"} <= short)
        self.assertNotIn("economy_mod", short)


if __name__ == "__main__":
    unittest.main()
