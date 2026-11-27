import random
import unittest

from companion.inspection import InspectionConfig, Inspections, fine_units


def drive(ins, minutes, over, start=1000.0, moving=True):
    hits = []
    t = start
    for _ in range(minutes):
        t += 1
        r = ins.tick(t, over, moving)
        if r:
            hits.append((t, r))
    return hits


class InspectionTests(unittest.TestCase):
    def test_never_checked_when_legal_or_parked(self):
        ins = Inspections(InspectionConfig(roadside_per_hour=99), random.Random(1))
        self.assertEqual(drive(ins, 600, over=0), [])
        self.assertEqual(drive(ins, 600, over=30, start=2000, moving=False), [])

    def test_roadside_rate_and_cooldown(self):
        total = 0
        for seed in range(200):                       # 200 drivers, 2 h over the limit each
            ins = Inspections(InspectionConfig(roadside_per_hour=6), random.Random(seed))
            total += len(drive(ins, 120, over=45))
        self.assertTrue(10 <= total <= 40, total)     # ~6 %/h -> ~23 of 200 for 2 hours
        ins = Inspections(InspectionConfig(roadside_per_hour=99, cooldown_minutes=360), random.Random(3))
        hits = drive(ins, 600, over=45)
        self.assertTrue(len(hits) >= 1)
        self.assertTrue(all(b[0] - a[0] >= 360 for a, b in zip(hits, hits[1:])))

    def test_police_stop_checks_the_logbook_cameras_do_not(self):
        ins = Inspections(InspectionConfig(police_check=100), random.Random(2))
        ins.tick(1000, 20, True)
        self.assertIsNone(ins.tick(1001, 20, True, fined_offence="speeding_camera"))
        self.assertEqual(ins.tick(1002, 20, True, fined_offence="speeding")["kind"], "police")
        self.assertIsNone(Inspections(InspectionConfig(police_check=100)).tick(1000, 0, True, fined_offence="speeding"))

    def test_off_switch_and_units(self):
        self.assertEqual(drive(Inspections(InspectionConfig(enabled=False, roadside_per_hour=99)), 300, 60), [])
        self.assertEqual((fine_units(5), fine_units(31), fine_units(1000)), (1, 2, 10))


if __name__ == "__main__":
    unittest.main()
