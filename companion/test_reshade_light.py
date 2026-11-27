"""0.74.25.33: the live light through ReShade - what the weather and the sun ask of TL_LiveLight.fx."""
import unittest

from companion import reshade_light as rl
from companion.reshade_link import pack, unpack


class LightTests(unittest.TestCase):
    def test_a_clear_noon_leaves_the_picture_alone(self):
        t = rl.targets("clear", 0, 0.0, 55.0, 1.0)
        self.assertTrue(all(abs(v) < 0.02 for v in t.values()), t)

    def test_overcast_is_flatter_cooler_darker(self):
        t = rl.targets("cloudy", 100, 0.0, 40.0, 1.0)
        self.assertLess(t["contrast"], 0)
        self.assertLess(t["sat"], 0)
        self.assertLess(t["warmth"], 0)
        self.assertLess(t["exposure"], 0)

    def test_fog_and_rain_haze_the_distance(self):
        self.assertGreater(rl.targets("fog", 100, 0.0, 30.0, 1.0)["haze"], 0.5)
        self.assertGreater(rl.targets("rain", 100, 1.0, 30.0, 1.0)["haze"], 0.2)   # 2026-11-01: softer (washed out)

    def test_the_low_sun_is_warm_unless_behind_clouds(self):
        clear = rl.targets("clear", 0, 0.0, 4.0, 1.0)["warmth"]
        grey = rl.targets("cloudy", 100, 0.0, 4.0, 1.0)["warmth"]
        self.assertGreater(clear, 0.3)
        self.assertLess(grey, clear)

    def test_a_storm_is_dark_and_strength_scales_within_limits(self):
        s = rl.targets("thunder", 100, 1.0, 20.0, 1.0)
        self.assertLess(s["exposure"], -0.4)
        half = rl.targets("thunder", 100, 1.0, 20.0, 0.5)
        self.assertAlmostEqual(half["exposure"], s["exposure"] / 2, places=3)
        self.assertEqual(rl.targets("thunder", 100, 1.0, 20.0, 0.0), rl.NEUTRAL)
        self.assertGreaterEqual(s["exposure"], -1.0)

    def test_sun_elevation(self):
        self.assertGreater(rl.sun_elevation(40.0, 12 * 60, 172), 70)     # June noon at 40 N
        self.assertLess(rl.sun_elevation(40.0, 0, 172), -20)             # midnight


class BlockTests(unittest.TestCase):
    def test_version_2_carries_the_light_and_its_flag(self):
        b = unpack(pack(False, 0.0, 0.5, 7, 123, light={"exposure": -0.3, "haze": 0.4}))
        self.assertEqual((b["version"], b["on"], b["light"]), (2, False, True))
        self.assertAlmostEqual(b["exposure"], -0.3, places=5)
        self.assertAlmostEqual(b["haze"], 0.4, places=5)
        off = unpack(pack(True, 0.2, 0.5, 8, 124))
        self.assertEqual((off["on"], off["light"]), (True, False))
        self.assertEqual(len(pack(True, 0, 0, 1, 1)), 64)


if __name__ == "__main__":
    unittest.main()
