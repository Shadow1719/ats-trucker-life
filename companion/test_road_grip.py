"""0.74.0: cold roads, slides, crosswind (road_grip.py) and the calendar's real forecast (wx_forecast.py)."""
import unittest

from companion.road_grip import GripConfig, RoadGrip, crosswind, lean
from companion.wx_forecast import Forecast, RateMeter, game_day


class Rng:
    def __init__(self, r=0.0):
        self.r = r

    def random(self):
        return self.r

    def uniform(self, a, b):
        return (a + b) / 2

    def choice(self, s):
        return s[-1]


def drive(g, cfg, temp, rain, speeds, gt0=1000.0, wind=None, heading=0.0):
    out = []
    for i, v in enumerate(speeds):
        out += g.tick(float(i), gt0 + i / 3, temp, rain, v, cfg, wind, heading)
    return out


class GripTests(unittest.TestCase):
    def test_levels_and_one_warning_per_level(self):
        g, cfg = RoadGrip(Rng(0.99)), GripConfig()
        acts = drive(g, cfg, 1.0, 0.3, [20] * 5)
        self.assertEqual([a for a in acts if a[0] in ("warn", "say")], [("warn", "frost"), ("say", "react_frost")])
        acts = drive(g, cfg, -2.0, 0.3, [20] * 5, gt0=1010)
        self.assertIn(("warn", "ice"), acts)
        self.assertEqual(RoadGrip().road(0, 5.0, 0.5), None)                 # warm: no ice
        self.assertEqual(RoadGrip().road(0, -5.0, 0.0), None)                # dry: no ice
        g2 = RoadGrip()
        g2.road(0, -1.0, 0.4)                                                # it rained ...
        self.assertEqual(g2.road(200, -1.0, 0.0), "ice")                     # ... the road is still wet
        self.assertEqual(g2.road(300, -1.0, 0.0), None)                      # dried up

    def test_hard_braking_on_ice_slides_and_the_driver_says_it(self):
        g, cfg = RoadGrip(Rng(0.99)), GripConfig()
        acts = drive(g, cfg, -3.0, 0.5, [25, 25, 21, 17])                    # -4 m/s each second
        fx = [a for a in acts if a[0] == "fx"]
        self.assertEqual(len(fx), 1)                                         # then the cooldown
        self.assertLess(abs(fx[0][1]), 0.2)
        self.assertIn(("say", "react_slip"), acts)
        self.assertEqual([a for a in drive(RoadGrip(Rng(0.99)), GripConfig(effects=False), -3.0, 0.5, [25, 25, 21, 17])
                          if a[0] == "fx"], [])
        self.assertEqual(drive(RoadGrip(Rng(0.0)), GripConfig(enabled=False), -3.0, 0.5, [25, 21]), [])

    def test_crosswind_from_the_side_pushes(self):
        self.assertAlmostEqual(crosswind(60, 90, 0.0), 60)                   # heading north, wind from the east
        self.assertAlmostEqual(crosswind(60, 0, 0.0), 0, places=6)          # head wind
        self.assertAlmostEqual(crosswind(60, 0, 0.75), -60, places=6)       # heading east (CCW 0.75), wind from the north: the left
        g, cfg = RoadGrip(Rng(0.0)), GripConfig()
        acts = drive(g, cfg, 15.0, 0.0, [25, 25], wind={"gust": 70, "dir": 90}, heading=0.0)
        fx = [a for a in acts if a[0] == "fx"]
        self.assertEqual(len(fx), 1)
        self.assertLess(fx[0][1], 0)                                         # from the right: pulled left
        inv = drive(RoadGrip(Rng(0.0)), GripConfig(invert=True), 15.0, 0.0, [25, 25], wind={"gust": 70, "dir": 90})
        self.assertGreater([a for a in inv if a[0] == "fx"][0][1], 0)
        calm = drive(RoadGrip(Rng(0.0)), cfg, 15.0, 0.0, [25, 25], wind={"gust": 20, "dir": 90})
        self.assertFalse([a for a in calm if a[0] == "fx"])


class LeanTests(unittest.TestCase):
    """0.74.25.27: the wind leans the truck - the wheels on its side bigger, the other side smaller."""

    def test_from_the_right_the_right_side_rises(self):
        got = lean(60, 90, 90, 0.0, 6)                                       # north, 60 km/h from the east
        self.assertEqual(got["truck"], (0.97, 1.03))                         # 60 across = half the maximum
        self.assertEqual(got["trailer"], (0.952, 1.048))                     # the box catches more
        left = lean(60, 90, 270, 0.0, 6)
        self.assertGreater(left["truck"][0], 1.0)                            # from the left: the left side up

    def test_a_gust_leans_more_but_never_past_the_cap(self):
        calm, gust = lean(30, 120, 90, 0.0, 6), lean(30, 120, 90, 0.0, 6, gusting=True)
        self.assertGreater(gust["truck"][1], calm["truck"][1])
        self.assertEqual(gust["truck"][1], 1.06)                             # 120 across: capped at 6 %
        self.assertEqual(lean(5, 8, 90, 0.0, 6)["truck"], (1.0, 1.0))        # a breeze: nothing
        self.assertEqual(lean(60, 90, 0, 0.0, 6)["truck"], (1.0, 1.0))       # a head wind: no lean
        self.assertIsNone(lean(None, None, 90, 0.0, 6))


class ForecastTests(unittest.TestCase):
    def hours(self):
        base = 1_800_000_000
        return [{"t": base + i * 3600, "code": 0 if i < 3 else 71, "temp": 5 - i, "pprob": 10 * i, "mm": 0.0 if i < 3 else 1.2,
                 "wind": 20, "gust": 40 + i, "dir": 270} for i in range(10)], base

    def test_a_game_day_is_76_real_minutes(self):
        hours, base = self.hours()
        now_day = game_day(hours, 600, 600, base, 19)                        # today from now: the first hour
        self.assertEqual(now_day["sky"], "clear")
        k3 = game_day(hours, 600, 600 + 3 * 1440, base, 19)                 # 3 game days ahead ~ 3.8 h real
        self.assertEqual(k3["sky"], "snow")
        self.assertTrue(k3["freezing"])
        self.assertIsNone(game_day(hours, 600, 600 + 40 * 1440, base, 19))   # past the forecast: climate takes over
        self.assertIsNone(game_day([], 0, 0, base))

    def test_cache_and_offline(self):
        calls = []
        f = Forecast(fetch=lambda url: calls.append(url) or {"hourly": {"time": [1, 2], "weather_code": [0, 3],
                                                                       "temperature_2m": [1, 2]}})
        self.assertEqual(len(f.hours((45.0, -93.0), now=0)), 2)
        f.hours((45.0, -93.0), now=60)
        self.assertEqual(len(calls), 1)
        bad = Forecast(fetch=lambda url: (_ for _ in ()).throw(OSError("offline")))
        self.assertEqual(bad.hours((1, 1), now=0), [])

    def test_rate_meter(self):
        m = RateMeter()
        m.feed(0, 0)
        self.assertEqual(m.feed(19 * 3, 180), round(0.7 * 19 + 0.3 * 19, 2))
        m.feed(19 * 3 + 600, 300)                                            # a sleep: ignored
        self.assertAlmostEqual(m.rate, 19, places=1)


if __name__ == "__main__":
    unittest.main()
