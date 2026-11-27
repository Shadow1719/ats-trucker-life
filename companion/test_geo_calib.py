import json
import tempfile
import unittest
from pathlib import Path

from companion.geo_calib import Calibration
from companion.radar_weather import ats_latlon
from companion.trail import Trail


class CalibTests(unittest.TestCase):
    def test_a_city_lands_on_its_real_place_and_between_is_smooth(self):
        with tempfile.TemporaryDirectory() as d:
            cal = Calibration(Path(d))
            cal.real = {"testville": [[40.0, -100.0]], "othertown": [[41.0, -101.0]]}
            a = [-20000.0, 0.0, -10000.0]
            pa = ats_latlon(a)
            # put the game cities 0.2 degrees off their real places
            ga = None
            for x in range(-60000, 60000, 500):              # find game x/z whose projection is near the real city
                p = ats_latlon([x, 0.0, -10000.0])
                if ga is None or abs(p[1] + 100.0) < abs(ga[1][1] + 100.0):
                    ga = ([x, 0.0, -10000.0], p)
            (Path(d) / "game_cities.json").write_text(json.dumps({"cities": [
                {"n": "Testville", "x": ga[0][0], "z": ga[0][2]}, {"n": "Nowhere", "x": 0, "z": 0}]}), encoding="utf-8")
            self.assertEqual(cal.refresh(), 1)                    # Nowhere has no real twin
            got = cal.latlon(ga[0])
            self.assertAlmostEqual(got[0], 40.0, delta=0.01)
            self.assertAlmostEqual(got[1], -100.0, delta=0.01)
            far = cal.latlon(a)                                   # elsewhere: the same offset (one anchor)
            self.assertAlmostEqual(far[0] - pa[0], 40.0 - ga[1][0], delta=0.01)

    def test_no_file_is_the_plain_projection(self):
        with tempfile.TemporaryDirectory() as d:
            cal = Calibration(Path(d))
            self.assertEqual(cal.refresh(), 0)
            self.assertEqual(cal.latlon([1000.0, 0, 2000.0]), ats_latlon([1000.0, 0, 2000.0]))


class TrailTests(unittest.TestCase):
    def test_points_every_step_breaks_on_a_jump_new_profile_clears(self):
        with tempfile.TemporaryDirectory() as d:
            t = Trail(Path(d) / "trail.json")
            t.add([40.0, -100.0], "p1", now=0)
            self.assertFalse(t.add([40.001, -100.0], "p1", now=1))      # 0.1 km: not yet
            t.add([40.01, -100.0], "p1", now=2)
            t.add([41.0, -100.0], "p1", now=3)                           # 110 km: a ferry
            self.assertEqual(t.pts[2], None)
            self.assertEqual(len([p for p in t.recent(5000) if p]), 3)
            t.add([40.0, -99.0], "p2", now=4)
            self.assertEqual(t.pts, [[40.0, -99.0]])
            t.save()
            self.assertEqual(Trail(Path(d) / "trail.json").pts, [[40.0, -99.0]])


if __name__ == "__main__":
    unittest.main()
