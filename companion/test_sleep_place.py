"""0.74.17: where the driver sleeps - legal or not, bunk / seat / motel room (sleep_place.py)."""
import unittest

from companion import sleep_place as sp
from companion.road_surface import Surfaces
from companion.sleep_menu import options


class ClassifyTests(unittest.TestCase):
    def test_places(self):
        self.assertEqual(sp.classify("truck_stop", 60, None), "truck_stop")
        self.assertEqual(sp.classify("truck_stop", 60, 40.0), "truck_stop")          # a road beyond the lot edge
        self.assertEqual(sp.classify("truck_stop", 60, 5.0), "road")                 # the ramp beside a full lot
        self.assertEqual(sp.classify("rest_area", 400, 18.0), "road")                # a wide road's shoulder
        self.assertEqual(sp.classify("motel", 90, None), "motel")
        self.assertEqual(sp.classify(None, None, None), "off_road")
        self.assertEqual(sp.classify("parking", 900, None, at_company=True, dock_closed=True), "closed_dock")
        self.assertEqual(sp.classify("parking", 900, None, at_company=True), "company_lot")

    def test_bed_and_lines(self):
        self.assertEqual(sp.bed("truck_stop", "big_sleeper"), "bunk")
        self.assertEqual(sp.bed("truck_stop", "daycab"), "seat")
        self.assertEqual(sp.bed("motel", "big_sleeper"), "room")                      # a motel lot is for guests
        self.assertEqual(sp.bed("motel", "daycab", motel_room=False), "seat")
        s = sp.summary("truck_stop", "big_sleeper")
        self.assertEqual((s["legal"], s["level"]), (True, 0))
        s = sp.summary("truck_stop", "daycab")
        self.assertEqual((s["legal"], s["bed"], s["level"]), (True, "seat", 1))       # legal, poor rest
        self.assertIn("seat", s["line"])
        s = sp.summary("road", "big_sleeper")
        self.assertEqual((s["legal"], s["level"]), (False, 2))
        s = sp.summary("rest_area", "big_sleeper", "kentucky")
        self.assertEqual(s["limit_h"], 4)
        self.assertIn("4 h limit", s["line"])
        self.assertEqual(sp.summary("rest_area", "big_sleeper", "california")["limit_h"], 10)   # the truck threshold
        self.assertIsNone(sp.summary("rest_area", "big_sleeper", "colorado")["limit_h"])   # not verified: no claim
        s = sp.summary("motel", "daycab", room_usd=92)
        self.assertEqual((s["bed"], s["room_usd"], s["level"]), ("room", 92, 0))

    def test_night_where(self):
        self.assertEqual(sp.night_where("motel", "room"), "motel")
        self.assertEqual(sp.night_where("road", "bunk"), "illegal")
        self.assertIsNone(sp.night_where("truck_stop", "seat"))                       # the cab decides (day cab 50 %)

    def test_motel_price_by_region_fixed_per_motel(self):
        a, b = {"x": 100.0, "y": 200.0}, {"x": 5100.0, "y": 9200.0}
        self.assertEqual(sp.motel_price(a, "texas"), sp.motel_price(a, "texas"))     # same motel, same price
        for spot in (a, b):
            for reg, base in (("california", 110), ("plains", 75), (None, 85)):
                self.assertTrue(base * 0.84 <= sp.motel_price(spot, reg) <= base * 1.16)
        self.assertGreater(sp.motel_price(a, "texas", base=170), sp.motel_price(a, "texas") * 1.9)


class RoadDistanceTests(unittest.TestCase):
    def test_road_m(self):
        s = Surfaces({"cell": 250, "looks": ["asph_gen"], "cells": {"0,0": [[0, 0, 200, 0, 0, 0]]}})
        self.assertAlmostEqual(s.road_m(50, 10), 10.0)
        self.assertIsNone(s.road_m(50, 100))                                          # inside a lot, far from a road
        self.assertIsNone(Surfaces().road_m(1, 1))


class DialTests(unittest.TestCase):
    def test_seat_and_limit_in_the_dial(self):
        seat = {o["h"]: o for o in options(600, 0, None, place=sp.summary("truck_stop", "daycab"))}
        self.assertIn("seat", seat[10]["l1"])
        self.assertEqual(seat[10]["level"], 1)
        ca = {o["h"]: o for o in options(600, 0, None, place=sp.summary("rest_area", "big_sleeper", "montana"))}
        self.assertNotIn("limit", ca[12]["l2"])
        self.assertIn("past the 12 h limit", ca[14]["l2"])
        self.assertEqual(ca[14]["level"], 1)
        plain = {o["h"]: o for o in options(600, 0, None)}
        self.assertEqual(plain[10]["level"], 0)


if __name__ == "__main__":
    unittest.main()
