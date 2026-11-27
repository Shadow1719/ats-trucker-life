"""0.74.16: the sleep hours dial (sleep_menu.py)."""
import unittest

from companion.sleep_menu import clock, default_hours, options


class SleepMenuTests(unittest.TestCase):
    def test_clock(self):
        self.assertEqual(clock(0), "MON 12:00 AM")
        self.assertEqual(clock(1440 + 22 * 60 + 35), "TUE 10:35 PM")

    def test_options(self):
        o = {x["h"]: x for x in options(600, 90.0, None)}
        self.assertEqual(len(o), 14)
        self.assertEqual(o[10]["wake"], "Wake up MON 8:00 PM")
        self.assertEqual(o[8]["l1"], "Fully rested")
        self.assertIn("Still tired", o[2]["l1"])
        self.assertIn("driving day reset", o[10]["l2"])
        self.assertIn("not reset", o[9]["l2"])
        late = {x["h"]: x for x in options(600, 0, 180)}
        self.assertEqual(late[4]["level"], 2)
        self.assertIn("LATE", late[4]["l2"])
        self.assertIn("1 h 00 left", late[2]["l2"])

    def test_default_respects_the_delivery(self):
        self.assertEqual(default_hours(50, 10, None), 10)
        self.assertEqual(default_hours(50, 10, 250), 4)
        self.assertEqual(default_hours(50, 10, 20), 1)


class MinuteSteps(unittest.TestCase):
    def test_every_15_minutes_from_half_an_hour_to_14_hours(self):
        # 0.74.23.34 (the maintainer: "a slider - drag it where you need it"): the dial in minutes
        from companion.sleep_menu import MINUTES, hm, options
        opts = options(0, 80.0, None, steps=MINUTES)
        self.assertEqual((opts[0]["h"], opts[-1]["h"], len(opts)), (30, 840, 55))
        self.assertEqual((hm(570), hm(600)), ("9 h 30", "10 h"))
        o = next(x for x in opts if x["h"] == 570)
        self.assertIn("Wake up MON 9:30 AM", o["wake"])
