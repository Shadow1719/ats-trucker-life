"""0.56: waits at docks, opening hours, days without loads."""
import unittest

from companion import waits as w

MON, FRI, SAT, SUN = 0, 4, 5, 6


def t(day, hh, mm=0):
    return day * 1440 + hh * 60 + mm


class DwellTests(unittest.TestCase):
    def test_bins_follow_the_table(self):
        for fac in ("grocery_dc", "rail_yard", "drop_hook"):
            n = 4000
            hours = [w.dwell_hours(fac, f"job{k}|pickup") for k in range(n)]
            share_over_2 = sum(h >= 2 for h in hours) / n * 100
            want = sum(w.DWELL[fac][2:])
            self.assertAlmostEqual(share_over_2, want, delta=3, msg=fac)
        self.assertTrue(all(0.17 <= h <= 12 for h in (w.dwell_hours("drop_hook", f"k{k}") for k in range(500))))

    def test_stable_per_job_and_preset_scales(self):
        self.assertEqual(w.dwell_hours("port", "J1|drop"), w.dwell_hours("port", "J1|drop"))
        self.assertNotEqual(w.dwell_hours("port", "J1|drop"), w.dwell_hours("port", "J2|drop"))
        real, easy = w.dwell_hours("port", "J1|drop"), w.dwell_hours("port", "J1|drop", "easy")
        self.assertAlmostEqual(easy, round(real * 0.35, 2), delta=0.02)


class HoursTests(unittest.TestCase):
    def test_day_shift_plant(self):
        self.assertEqual(w.minutes_until_open("manufacturing", t(MON, 10)), 0)
        self.assertEqual(w.minutes_until_open("manufacturing", t(MON, 5)), 120)              # opens 07:00
        self.assertEqual(w.minutes_until_open("manufacturing", t(FRI, 17, 30)), t(MON + 7, 7) - t(FRI, 17, 30))
        self.assertEqual(w.minutes_until_open("manufacturing", t(SAT, 12)), t(MON + 7, 7) - t(SAT, 12))

    def test_retail_saturday_morning_sunday_closed(self):
        self.assertEqual(w.minutes_until_open("retail_dc", t(SAT, 9)), 0)
        self.assertEqual(w.minutes_until_open("retail_dc", t(SAT, 15)), t(MON + 7, 6) - t(SAT, 15))
        self.assertEqual(w.minutes_until_open("retail_dc", t(SUN, 3)), t(MON + 7, 6) - t(SUN, 3))

    def test_24h_and_the_port_night_shift(self):
        for fac in ("grocery_dc", "rail_yard", "fuel_terminal"):
            self.assertEqual(w.minutes_until_open(fac, t(SUN, 3)), 0)
        self.assertEqual(w.minutes_until_open("port", t(1, 1)), 0)                 # Tue 01:00: Monday's night shift
        self.assertEqual(w.minutes_until_open("port", t(1, 3)), 5 * 60)            # 03:00 -> 08:00
        self.assertEqual(w.minutes_until_open("port", t(1, 17, 30)), 30)           # between the shifts
        self.assertEqual(w.minutes_until_open("port", t(SAT, 1)), 0)               # Friday's night shift runs on

    def test_facility_from_names(self):
        self.assertEqual(w.facility_of(None, "frozen_food"), "grocery_dc")
        self.assertEqual(w.facility_of("port_oak", "machinery"), "port")
        self.assertEqual(w.facility_of(None, "diesel"), "fuel_terminal")
        self.assertEqual(w.facility_of(None, "logs"), "lumber")
        self.assertEqual(w.facility_of(None, "gravel"), "construction")
        self.assertEqual(w.facility_of(None, "excavator"), "manufacturing")


class VisitTests(unittest.TestCase):
    def test_pickup_never_makes_the_load_late(self):
        v = w.visit("manufacturing", "J9|pickup", t(MON, 5), pickup=True, job_left_min=600, gps_min=420)
        room = (600 - 420 - 30) / 60                                                # 2.5 h
        self.assertLessEqual(v.total_h, room + 1e-9)
        self.assertEqual(v.wait_open_h, 2.0)
        self.assertTrue(v.capped)
        v = w.visit("grocery_dc", "J9|pickup", t(MON, 5), pickup=True, job_left_min=None, gps_min=None)
        self.assertFalse(v.capped)                                                   # no deadline data: not capped

    def test_delivery_waits_for_the_gate_and_detention_after_two_hours(self):
        v = w.visit("retail_dc", "J3|drop", t(SUN, 20))
        self.assertEqual(v.wait_open_h, (t(MON + 7, 6) - t(SUN, 20)) / 60)
        det = w.Visit("retail_dc", 0, 5.5, False, 3.5)
        self.assertEqual(w.detention_pay(det, "company"), 98.0)
        self.assertEqual(w.detention_pay(det, "owner"), 175.0)
        self.assertEqual(w.visit("drop_hook", "J4|drop", t(MON, 10)).detention_h, 0)


class DayTests(unittest.TestCase):
    def test_no_load_days_by_weekday(self):
        def share(day, preset="real", x=1.0):
            hits = [w.no_load_today(day + 7 * k, "profile", preset, x) for k in range(3000)]
            return sum(h > 0 for h in hits) / len(hits) * 100, hits
        mon, _ = share(MON)
        sat, hits = share(SAT)
        self.assertAlmostEqual(mon, 5, delta=1.5)
        self.assertAlmostEqual(sat, 25, delta=2.5)
        self.assertTrue(all(12 <= h <= 24 for h in hits if h))
        self.assertAlmostEqual(share(SAT, "easy")[0], 10, delta=2)
        self.assertAlmostEqual(share(SAT, x=2.0)[0], 50, delta=3)
        self.assertLessEqual(share(SAT, x=5.0)[0], 63)                              # capped at 60 %

    def test_fuel_stops(self):
        draws = [w.fuel_stop_hours(f"fuel{k}") for k in range(3000)]
        longs = [h for l, h in draws if l]
        self.assertAlmostEqual(len(longs) / len(draws) * 100, 30, delta=2.5)
        self.assertTrue(all(0.5 <= h <= 1.5 for h in longs))
        self.assertTrue(all(0.17 <= h <= 0.33 for l, h in draws if not l))


if __name__ == "__main__":
    unittest.main()
