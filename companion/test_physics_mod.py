"""0.40: the brakes layer on top of the physics in use, and the economy mod's slow-days module."""
import tempfile
import unittest
import zipfile
from pathlib import Path

from companion import economy_mod as em
from companion import physics_mod as pm

BASE = """SiiNunit
{
physics_data: .phdata
{
	steering_speed_coef:	5.5
	brake_torque_factor:		1.0
	max_brake_temperature:		250.0
	brake_cooling_rate:		0.015
	brake_friction_warming_rate:	3.5
	cabin_mass: 				1000.0
}
}
"""


class PhysicsLayerTests(unittest.TestCase):
    def test_only_brakes_change(self):
        text, rep = pm.build("real", ("zeemods.physics_mod_v1.5.scs", BASE))
        self.assertEqual(pm.get_key(text, "brake_torque_factor"), "1.0")          # cold brakes: the full force
        self.assertEqual(pm.get_key(text, "max_brake_temperature"), "200.0")
        self.assertEqual(pm.get_key(text, "steering_speed_coef"), "5.5")          # the base mod's tuning stays
        self.assertEqual(pm.get_key(text, "cabin_mass"), "1000.0")
        self.assertEqual(rep["base"], "zeemods.physics_mod_v1.5.scs")
        heavy, _ = pm.build("heavy", ("x", BASE))
        self.assertEqual(pm.get_key(heavy, "brake_torque_factor"), "1.0")
        self.assertLess(float(pm.get_key(heavy, "max_brake_temperature")), 200.0)  # heavy: they fade sooner

    def test_base_found_in_mod_folder_and_written(self):
        mods = Path(tempfile.mkdtemp())
        with zipfile.ZipFile(mods / "other.scs", "w") as z:
            z.writestr("def/vehicle/truck.sii", "x")
        with zipfile.ZipFile(mods / "zeemods.physics_mod_v1.5.scs", "w") as z:
            z.writestr(pm.PHYSICS, BASE)
        with zipfile.ZipFile(mods / pm.OUT_NAME, "w") as z:                       # our own output is never a base
            z.writestr(pm.PHYSICS, BASE.replace("5.5", "9.9"))
        name, text = pm.choose_base(mods, Path(tempfile.mkdtemp()) / "steamapps" / "common" / "ATS")
        self.assertEqual(name, "zeemods.physics_mod_v1.5.scs (active list unknown)")
        out = pm.write(*pm.build("real", (name, text)), mods / pm.OUT_NAME)
        with zipfile.ZipFile(out) as z:
            self.assertIn(pm.PHYSICS, z.namelist())
            self.assertIn("zeemods", z.read("description.txt").decode())
        self.assertTrue(pm.remove(mods))
        self.assertFalse(pm.remove(mods))


class ActiveBaseTests(unittest.TestCase):
    """0.74.23.41 (an audit): the base is the highest-priority ACTIVE mod of the profile, never an installed one
    that is off, never chosen by its file name."""

    def _docs(self, order):
        docs = Path(tempfile.mkdtemp())
        mods = docs / "mod"
        mods.mkdir()
        for name, val in (("active.scs", "1.1"), ("inactive_zeemods.scs", "2.2"), ("second.scs", "3.3")):
            with zipfile.ZipFile(mods / name, "w") as z:
                z.writestr(pm.PHYSICS, BASE.replace("5.5", val))
        prof = docs / "profiles" / "4142"
        prof.mkdir(parents=True)
        lines = "".join(f' active_mods[{i}]: "{m}|{m}"\n' for i, m in enumerate(order))
        (prof / "profile.sii").write_text(f"SiiNunit\n{{\nuser_profile : _nameless.1 {{\n active_mods: {len(order)}\n"
                                          f"{lines}}}\n}}\n", encoding="utf-8")
        return mods

    def test_inactive_mod_is_never_the_base(self):
        mods = self._docs(["active"])
        name, text = pm.choose_base(mods, Path(tempfile.mkdtemp()) / "steamapps" / "common" / "ATS")
        self.assertEqual(name, "active.scs")
        self.assertEqual(pm.get_key(text, "steering_speed_coef"), "1.1")

    def test_top_of_the_mod_manager_wins(self):
        mods = self._docs(["second", "active"])            # index 0 = highest priority
        name, _ = pm.choose_base(mods, Path(tempfile.mkdtemp()) / "steamapps" / "common" / "ATS")
        self.assertEqual(name, "second.scs")

    def test_no_active_physics_mod_means_the_game(self):
        mods = self._docs(["something_else"])
        name, _ = pm.choose_base(mods, Path(tempfile.mkdtemp()) / "steamapps" / "common" / "ATS")
        self.assertIn("vanilla", name)


class SlowDaysTests(unittest.TestCase):
    def test_market_module(self):
        econ = ("economy_data : .economy\n{\n\tno_cargo_prob: 0.1\n\tcargo_validity_min: 180\n\tcargo_validity_max: 1800\n}\n")

        class Src:
            name = "def.scs"

            def list(self, folder):
                return []

            def read(self, path):
                return econ if path == "def/economy_data.sii" else None

        files, rep = em.build("real", ["market"], srcs=[Src()], fuel_override={})
        t = files["def/economy_data.sii"]
        self.assertEqual(em.get_key(t, "no_cargo_prob"), "0.96")          # Real: ~4 % of the slots filled (MARKET_CFG)
        self.assertEqual(em.get_key(t, "cargo_validity_max"), "480")      # offers live 2-8 h
        self.assertEqual(rep["changed"]["market"], 3)


if __name__ == "__main__":
    unittest.main()
