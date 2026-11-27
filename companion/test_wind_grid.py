"""0.74.26: the wind / temperature grid (NOAA GFS via ERDDAP) - parsing, a value anywhere, the road ahead."""
import json
import unittest

from companion import wind_grid as wg


def table(u=0.0, v=0.0, tk=283.15, lats=(30, 31, 32), lons=(260, 261, 262)):
    rows = [["2026-11-02T12:00:00Z", la, lo, u, v, tk] for la in reversed(lats) for lo in lons]
    return json.dumps({"table": {"columnNames": ["time", "latitude", "longitude", "ugrd10m", "vgrd10m", "tmp2m"],
                                 "rows": rows}})


class GridTests(unittest.TestCase):
    def test_parse_turns_the_table_into_an_ascending_grid(self):
        g = wg.parse(table(u=3, v=-4, tk=273.15))
        self.assertEqual(g.lats, [30.0, 31.0, 32.0])
        self.assertEqual(g.lons, [-100.0, -99.0, -98.0])             # 0..360 east -> -180..180
        u, v, t = g.sample(31.5, -99.5)
        self.assertAlmostEqual(u, 3); self.assertAlmostEqual(v, -4); self.assertAlmostEqual(t, 0.0)
        self.assertIsNone(g.sample(40, -99))
        w = g.web()
        self.assertEqual((w["nx"], w["ny"], len(w["u"])), (3, 3, 9))

    def test_the_step_and_the_request(self):
        self.assertEqual(wg.step_time(1762084800 + 3600), "2025-11-02T12:00:00Z")   # rounds to the 3-hour step
        u = wg.url("2026-11-02T12:00:00Z")
        self.assertIn("ugrd10m%5B(2026-11-02T12:00:00Z)%5D", u)
        self.assertIn("tmp2m", u)

    def test_a_west_wind_driving_north_is_a_crosswind(self):
        g = wg.parse(table(u=12.5, v=0.0))                            # 45 km/h from the west
        a = wg.ahead(g, [(30.2, -99.0), (31.8, -99.0)])               # northbound
        self.assertEqual(a["cross_from"], "W")
        self.assertGreaterEqual(a["cross_kmh"], 44)
        self.assertLess(abs(a["along_kmh"]), 2)
        self.assertIn("Crosswind up to", wg.summary_text(a)[0])

    def test_a_tailwind_and_freezing(self):
        g = wg.parse(table(u=0.0, v=5.0, tk=270.15))                  # from the south, -3 C
        a = wg.ahead(g, [(30.2, -99.0), (31.8, -99.0)])
        self.assertGreater(a["along_kmh"], 15)                        # driving north: the wind pushes
        self.assertTrue(a["freezing"])
        lines = wg.summary_text(a, metric=False)
        self.assertTrue(any("Tailwind" in x for x in lines))
        self.assertTrue(any("freezing" in x and "°F" in x for x in lines))
        self.assertIsNone(wg.ahead(g, [(50, -50), (51, -50)]))        # off the grid


class WorldTests(unittest.TestCase):
    """the maintainer: "it is not over the whole globe" - the world grid (CSV) wraps round 180 deg; the fine one comes first."""

    def test_csv_and_the_wrap_across_180(self):
        rows = ["time,latitude,longitude,ugrd10m,vgrd10m,tmp2m", "UTC,degrees_north,degrees_east,m s-1,m s-1,K"]
        for la in (0.0, 10.0):
            for lo in range(0, 360, 120):                         # 0, 120, 240 -> 0, 120, -120
                rows.append(f"2026-11-02T12:00:00Z,{la},{lo}.0,{lo / 10},0,{273.15 + lo / 10}")
        g = wg.parse(chr(10).join(rows))
        self.assertTrue(g.wrap)
        self.assertEqual(g.lons, [-120.0, 0.0, 120.0])
        u, _v, _t = g.sample(5, 180)                              # half way between 120 (u 12) and -120 (u 24)
        self.assertAlmostEqual(u, 18, places=4)
        self.assertIsNotNone(g.sample(5, -179))

    def test_the_fine_grid_first_then_the_world(self):
        fine = wg.parse(table(u=1.0))                             # 30..32 N, -100..-98
        rows = ["time,latitude,longitude,ugrd10m,vgrd10m,tmp2m", "x,x,x,x,x,x"]
        for la in (-10.0, 50.0):
            for lo in range(0, 360, 90):
                rows.append(f"t,{la},{lo}.0,9,0,280")
        world = wg.parse(chr(10).join(rows))
        self.assertEqual(wg.sample_any([fine, world], 31, -99)[0], 1.0)
        self.assertEqual(wg.sample_any([fine, world], 45, 25)[0], 9.0)    # Europe: the world grid
        self.assertEqual({r[0] for r in wg.REGIONS}, {"na", "world"})
        self.assertIn(".csv?", wg.url("2026-11-02T12:00:00Z", "world"))


if __name__ == "__main__":
    unittest.main()
