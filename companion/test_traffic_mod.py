"""0.44: the generated traffic mod - only the ceilings change (total + count limits), trains untouched."""
import tempfile
import unittest
from pathlib import Path

from companion import traffic_mod as tm

DATA = """SiiNunit
{
traffic_data : .traffic.data {
	max_vehicle_count: 50 	# Total AI vehicle count limit
	spawn_distance_forward: 600.0
}
}
"""
SPAWN = """traffic_rule_data : traffic_rule.s_car_h
{
	# name: "Spawn density car high"

	rule: "density"

	str_params[]: "car"

	num_params[]: 7.0	# 7:00
	num_params[]: 0.4	# frequency
	num_params[]: 30	# count limit

	num_params[]: 0.0	# 00:00
	num_params[]: 0.2	# frequency
	num_params[]: 15	# count limit
}

traffic_rule_data : traffic_rule.s_train
{
	rule: "density"
	str_params[]: "train cargo"
	num_params[]: 0.0
	num_params[]: 0.5
	num_params[]: 3
}

traffic_rule_data : traffic_rule.x_cross
{
	rule: "crossing"
	num_params[]: 4
}
"""


class TrafficModTests(unittest.TestCase):
    def test_ceilings_only(self):
        files, rep = tm.build(250, ("def.scs", DATA), ("def.scs", SPAWN))
        d, s = files[tm.DATA], files[tm.SPAWN]
        self.assertIn("max_vehicle_count: 250", d)
        self.assertIn("# Total AI vehicle count limit", d)
        self.assertIn("spawn_distance_forward: 600.0", d)
        self.assertIn("num_params[]: 150\t# count limit", s)       # 30 x 5
        self.assertIn("num_params[]: 75\t# count limit", s)        # 15 x 5
        self.assertIn("num_params[]: 0.4\t# frequency", s)         # frequencies stay
        self.assertIn("num_params[]: 3\n", s)                       # trains stay
        self.assertIn("num_params[]: 4\n", s)                       # other rules stay
        self.assertEqual(rep["rules"], ["traffic_rule.s_car_h"])
        self.assertEqual(len(s.splitlines()), len(SPAWN.splitlines()))

    def test_limits_and_file(self):
        files, rep = tm.build(9999, ("def.scs", DATA), ("def.scs", SPAWN))
        self.assertEqual(rep["max"], 500)
        self.assertIn("num_params[]: 300\t# count limit", files[tm.SPAWN])   # 30 x 10, under the cap
        d = Path(tempfile.mkdtemp())
        files, rep = tm.build(200, ("def.scs", DATA), ("def.scs", SPAWN))
        tm.write(files, rep, d / tm.OUT_NAME)
        self.assertEqual(tm.built_max(d), 200)
        self.assertTrue(tm.remove(d))



class DriverMixTests(unittest.TestCase):
    def test_sliders(self):
        game = tm.drivers(50, 50)
        self.assertEqual(game["ai_safety_modifier"], 0.0)                # 50 = the game's own drivers
        wild = tm.drivers(100, 100)
        self.assertLess(wild["ai_safety_modifier"], 0)
        self.assertLess(wild["ai_patience_modifier"], 0)
        self.assertGreater(tm.drivers(0, 0)["ai_safety_modifier"], 0)
        lo, hi = wild["ai_speed_coef_preferred"]
        self.assertLess(lo, 1.0); self.assertGreater(hi, 1.3)
        self.assertGreater(wild["ai_speed_coef_wetness"][0], game["ai_speed_coef_wetness"][0])   # slow down less

    def test_in_file(self):
        files, rep = tm.build(200, ("def.scs", DATA), ("def.scs", SPAWN), reckless=80, spread=60)
        d = files[tm.DATA]
        self.assertIn("ai_safety_modifier: -0.36", d)
        self.assertIn("ai_speed_coef_preferred: (", d)
        self.assertLess(d.index("ai_safety_modifier"), d.index("\n}"))   # inside the traffic_data unit
        self.assertEqual(rep["sig"], "200/r80/s60")
        out = Path(tempfile.mkdtemp())
        tm.write(files, rep, out / tm.OUT_NAME)
        self.assertEqual(tm.built_sig(out), "200/r80/s60")


class ShapeTests(unittest.TestCase):
    """0.64: hours by road type, a wider spawn window."""

    def test_day_shape_and_reach(self):
        data = DATA.replace("spawn_distance_forward: 600.0", "spawn_distance_forward: 600.0 # the game's comment")
        files, rep = tm.build(250, ("def.scs", data), ("def.scs", SPAWN), shape="normal", reach=150)
        s, d = files[tm.SPAWN], files[tm.DATA]
        self.assertEqual(rep["shaped"], ["traffic_rule.s_car_h"])
        # 2026-11-10 ( runtime curve mode): the car rule is flat - its daytime value all day, the app's
        # g_traffic carries the hours
        self.assertIn("num_params[]: 0.0\t# 00:00 (ATS Trucker Life flat)", s)
        self.assertIn("num_params[]: 0.4\t# frequency", s)                 # the 7:00 frequency, at every hour
        self.assertIn("num_params[]: 150\t# count limit", s)                # 30 x 5
        self.assertEqual(s.count("(ATS Trucker Life flat)"), 1)             # one knot: no hours in the car rule
        self.assertIn("num_params[]: 3\n", s)                               # trains stay
        self.assertIn("spawn_distance_forward: 900.0 # the game's comment", d)
        self.assertTrue(rep["sig"].endswith("/hnormal/d150"))

    def test_strong_preset_with_real_curves_builds_normal(self):
        # 2026-11-10 (audit T05): "real" sets How strong = strong; with the real curves on it must not reach the mod
        from unittest import mock
        from companion.actions_gamemods import GamemodsActionsMixin
        seen = []

        class Stop(Exception):
            pass

        class App(GamemodsActionsMixin):
            def __init__(self, s):
                self.settings = s

            def _run(self, work, done):
                try:
                    work()
                except Stop:
                    pass

        def build(cap, **kw):
            seen.append(kw["shape"])
            raise Stop
        with mock.patch.object(tm, "build", build):
            for real in (True, None, False):
                App({"traffic_mod": True, "traffic_strength": "strong", "traffic_real": real})._traffic_mod_sync()
            App({"traffic_mod": True, "traffic_strength": "strong", "traffic_shape": False})._traffic_mod_sync()
        self.assertEqual(seen, ["normal", "normal", "strong", None])

    def test_no_shape_keeps_the_game_hours(self):
        files, rep = tm.build(250, ("def.scs", DATA), ("def.scs", SPAWN))
        self.assertNotIn("ATS Trucker Life", files[tm.SPAWN])
        self.assertEqual(rep["shaped"], [])


if __name__ == "__main__":
    unittest.main()
