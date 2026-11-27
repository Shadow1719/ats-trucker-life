"""0.56: the air-ride seat layer (def/vehicle/physics_interior_camera.sii)."""
import tempfile
import unittest
import zipfile
from pathlib import Path

from companion import seat_mod as sm

BASE = """SiiNunit
{
physics_interior_camera_data : .picdata
{
	height_limit: 0.16
	driver_height_stiffness_factor: 0.55	# spring
	driver_height_damping_factor: 0.4
	pitch_limit_up: 5
	pitch_limit_down: 8
	pitch_stiffness_factor: 1.0
	pitch_damping_factor: 0.5
	restitution: 0.8
}
}
"""


class SeatTests(unittest.TestCase):
    def test_air_seat_changes_only_the_three_keys(self):
        text, rep = sm.build("air", base=("def.scs (vanilla)", BASE))
        self.assertEqual(sm.get_key(text, "height_limit"), "0.04")
        self.assertEqual(sm.get_key(text, "driver_height_stiffness_factor"), "3.0")
        self.assertEqual(sm.get_key(text, "driver_height_damping_factor"), "0.1")
        self.assertIn("# spring", text)                                     # comments kept
        for k, v in (("pitch_limit_up", "5"), ("pitch_damping_factor", "0.5"), ("restitution", "0.8")):
            self.assertEqual(sm.get_key(text, k), v)
        self.assertEqual(rep["changed"]["height_limit"], "0.16 -> 0.04")
        self.assertEqual(rep["missing"], [])

    def test_custom_values_clamped_and_bad_ones_fall_back(self):
        v = sm.values_for("custom", {"height_limit": 0.9, "driver_height_stiffness_factor": "x",
                                     "driver_height_damping_factor": 0.25, "other": 5})
        self.assertEqual(v, {"height_limit": 0.25, "driver_height_stiffness_factor": 3.0,
                             "driver_height_damping_factor": 0.25})
        self.assertEqual(sm.values_for("game"), sm.PRESETS["game"])

    def test_missing_keys_are_never_invented(self):
        base = BASE.replace("\theight_limit: 0.16\n", "")
        text, rep = sm.build("air", base=("x", base))
        self.assertNotIn("height_limit", text)
        self.assertEqual(rep["missing"], ["height_limit"])
        with self.assertRaises(RuntimeError):
            sm.build("air", base=("x", "SiiNunit\n{\n}\n"))

    def test_game_preset_removes_the_mod_and_others_write_it(self):
        mods = Path(tempfile.mkdtemp())
        out, rep = sm.apply("air", mods=mods, base=("def.scs (vanilla)", BASE))
        with zipfile.ZipFile(out) as z:
            self.assertIn(sm.SEAT, z.namelist())
            self.assertIn("Air seat", z.read("manifest.sii").decode())
        out, rep = sm.apply("game", mods=mods)
        self.assertIsNone(out)
        self.assertTrue(rep["removed"])
        self.assertFalse((mods / sm.OUT_NAME).exists())

    def test_base_found_in_mod_folder_our_own_ignored(self):
        mods = Path(tempfile.mkdtemp())
        with zipfile.ZipFile(mods / "momo_air_seat.scs", "w") as z:
            z.writestr(sm.SEAT, BASE.replace("0.16", "0.04"))
        with zipfile.ZipFile(mods / sm.OUT_NAME, "w") as z:
            z.writestr(sm.SEAT, BASE.replace("0.16", "0.99"))
        name, text = sm.choose_base(mods, Path(tempfile.mkdtemp()) / "steamapps" / "common" / "ATS")
        self.assertEqual(name, "momo_air_seat.scs (active list unknown)")    # no profile, no game.log: said so
        self.assertIn("0.04", text)


if __name__ == "__main__":
    unittest.main()
