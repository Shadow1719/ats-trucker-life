"""0.46.1: effective def files = the game's + every active mod's units (our overrides must never drop a unit)."""
import unittest

from companion import mod_sources as ms

GAME = """SiiNunit
{
parked_vehicle : truck.parked
{
	allowed_vehicle[]: "truck"
}

parked_vehicle : car.parked
{
	allowed_vehicle[]: "car"
}
}
"""
MOD = """SiiNunit\r
{\r
parked_vehicle : truck.parked\r
{\r
	allowed_vehicle[]: "truck"\r
	probability_day: 0.5\r
}\r
\r
parked_vehicle : c2c.truck.yard\r
{\r
	allowed_vehicle[]: "truck"\r
}\r
}\r
"""
SUI_GAME = """
traffic_rule_data : traffic_rule.s_car_l
{
	rule: "density"
}
"""
SUI_MOD = """### a traffic mod
traffic_rule_data : traffic_rule.s_truck_x //by cip
{
	rule: "density"
}
"""


class MergeTests(unittest.TestCase):
    def test_mod_units_kept_and_replaced(self):
        text, rep = ms.merge([("base.scs", GAME), ("c2c.scs", MOD)])
        u = ms.units(text)
        self.assertEqual(sorted(u), ["c2c.truck.yard", "car.parked", "truck.parked"])
        self.assertIn("probability_day: 0.5", u["truck.parked"])          # the mod's version wins
        self.assertEqual(rep["added"], {"c2c.scs": ["c2c.truck.yard"]})
        self.assertTrue(text.startswith("SiiNunit\n{\n"))
        self.assertNotIn("\r", text)
        self.assertEqual(ms.check_complete(text, [("base.scs", GAME), ("c2c.scs", MOD)]), [])

    def test_included_sui_stays_unwrapped(self):
        text, rep = ms.merge([("def.scs", SUI_GAME), ("rtd", SUI_MOD)])
        self.assertFalse(text.lstrip().startswith("SiiNunit"))         # an @include'd file has no header
        self.assertEqual(sorted(ms.units(text)), ["traffic_rule.s_car_l", "traffic_rule.s_truck_x"])

    def test_missing_detected(self):
        self.assertEqual(ms.check_complete(GAME, [("base.scs", GAME), ("c2c.scs", MOD)]), ["c2c.truck.yard"])

    def test_workshop_name(self):
        self.assertEqual(ms.workshop_package("1247532088"), "mod_workshop_package.000000004a5bd438")



class FileHandleTests(unittest.TestCase):
    """0.47.3: reading a mod must not keep it open (Windows refused to replace the traffic mod)."""

    def test_archive_replaceable_after_read_and_own_mods_skipped(self):
        import tempfile
        import zipfile
        from pathlib import Path
        d = Path(tempfile.mkdtemp())
        other = d / "some_map_mod.scs"
        with zipfile.ZipFile(other, "w") as z:
            z.writestr("unit/hookup/parked_vehicle.sii", GAME)
        ours = d / "zz_trucker_life_traffic.scs"
        with zipfile.ZipFile(ours, "w") as z:
            z.writestr("unit/hookup/parked_vehicle.sii", MOD)
        names = [n for n, _ in ms.mod_packages(d, d / "no_game", own=())]
        self.assertIn("some_map_mod.scs", names)
        self.assertNotIn("zz_trucker_life_traffic.scs", names)          # our generated mods are never a source
        self.assertEqual(ms._read(other, "unit/hookup/parked_vehicle.sii"), GAME)
        new = d / "some_map_mod.tmp"
        new.write_bytes(b"x")
        ms.replace_file(new, other, tries=1)                             # would raise "Access is denied" if open
        self.assertEqual(other.read_bytes(), b"x")


class OnlyActiveTests(unittest.TestCase):
    """0.64.1: warnings name only the mods that are on (a Workshop leftover is not a conflict)."""

    def test_filter(self):
        from unittest import mock
        import companion.mod_sources as ms
        on = {ms.workshop_package("2164516577"), "mymap"}
        with mock.patch.object(ms, "_active", return_value=on):
            self.assertEqual(ms.only_active(["Workshop 2164516577", "workshop 999/x.zip", "mymap.scs", "old.scs"]),
                             ["Workshop 2164516577", "mymap.scs"])
        with mock.patch.object(ms, "_active", return_value=None):           # no game.log: say everything
            self.assertEqual(ms.only_active(["old.scs"]), ["old.scs"])


if __name__ == "__main__":
    unittest.main()
