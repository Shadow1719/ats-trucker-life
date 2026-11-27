import unittest

from companion import weather_mod as wm

GLASS = """SiiNunit
{
core_interior_glass_config : .glass.config.rain
{
	drop_count_per_meter: 5000
	minimal_lifetime: 1
	maximal_lifetime: 8
}
}
"""
SPRAY = """SiiNunit
{
vehicle_particle : .a
{
	particle_size: (&3e8a3d71, &3e6147ae)
	time_to_live: &3f000000
	time_to_live_rand: &3f199999
	particles_max_count: 20
}
}
"""


class WeatherModTests(unittest.TestCase):
    def test_glass_count_only_and_spray_preset(self):
        srcs = {wm.GLASS: GLASS, "unit/hookup/vehicle/particle/wheel_particle_rain.sii": SPRAY}
        files, rep = wm.build(200, True, srcs, spray_pct=150)
        g = files[wm.GLASS]
        self.assertIn("drop_count_per_meter: 10000", g)
        self.assertIn("maximal_lifetime: 8", g)                          # every other key stays the game's
        s = files["unit/hookup/vehicle/particle/wheel_particle_rain.sii"]
        self.assertIn("particles_max_count: 30", s)
        self.assertIn("particle_size: (0.3375, 0.275)", s)            # x1.25 at 150 %
        self.assertIn("time_to_live: 0.625", s)
        self.assertIn("time_to_live_rand: &3f199999", s)                  # the random part untouched
        self.assertEqual(rep["spray_files"], 1)

    def test_nothing_to_change_writes_nothing(self):
        files, _ = wm.build(100, False, {wm.GLASS: GLASS})
        self.assertEqual(files, {})
        files, _ = wm.build(900, False, {wm.GLASS: GLASS})                # capped at x4
        self.assertIn("drop_count_per_meter: 20000", files[wm.GLASS])
        self.assertIn("maximal_lifetime: 10", files[wm.GLASS])             # 0.67.1: drops stay longer from 300 %


if __name__ == "__main__":
    unittest.main()
