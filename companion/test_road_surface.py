"""0.46: road surface lookup (nearest road segment, side of the road, nothing off road)."""
import json
import tempfile
import unittest
from pathlib import Path

from companion.road_surface import Surfaces, classify

# an east-going road along y = 100 from x 0 to 200: right side (south, y > 100) fresh, left side granulated
DATA = {"version": 1, "cell": 250.0, "looks": ["asph_fresh", "asph_gran", "asph_con", "mat:asphalt_old"],
        "cells": {"0,0": [[0.0, 100.0, 200.0, 100.0, 0, 1]]}}


class RoadSurfaceTests(unittest.TestCase):
    def test_sides_and_distance(self):
        s = Surfaces(DATA)
        self.assertEqual(s.at(50, 103), ("fresh", "asph_fresh"))     # right of the direction of travel
        self.assertEqual(s.at(50, 97), ("asphalt", "asph_gran"))     # the other carriageway
        self.assertIsNone(s.at(50, 130))                              # 30 m away: not on that road
        self.assertIsNone(s.at(None, 5))

    def test_neighbour_cell_and_load(self):
        s = Surfaces({**DATA, "cells": {"1,0": [[240.0, 100.0, 400.0, 100.0, 2, 3]]}})
        self.assertEqual(s.at(245, 101)[0], "concrete")              # the segment lives in the next cell
        self.assertEqual(s.at(245, 99)[0], "worn")                   # plain road material asphalt_old
        f = Path(tempfile.mkdtemp()) / "road_surface.json"
        f.write_text(json.dumps(DATA), encoding="utf-8")
        self.assertEqual(Surfaces.load(f).at(10, 101)[1], "asph_fresh")
        self.assertFalse(Surfaces.load(f.with_name("missing.json")))

    def test_classify(self):
        self.assertEqual(classify("asph_gen"), "asphalt")
        self.assertEqual(classify("gravel_dark"), "gravel")
        self.assertEqual(classify("wooden"), "rail")
        self.assertEqual(classify("mat:asphalt2_plates"), "concrete")
        self.assertEqual(classify("something_new"), "unknown")


if __name__ == "__main__":
    unittest.main()
