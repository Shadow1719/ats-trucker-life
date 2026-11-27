"""0.41: full truck stops (occupancy by hour / weekday / slider, one decision per spot and day, illegal night)."""
import json
import tempfile
import unittest
from pathlib import Path

from companion.condition import Condition
from companion.parking import Parking, ParkingConfig, curve_value

SPOTS = [{"x": 0.0, "y": 0.0, "type": "truck_stop"}, {"x": 20000.0, "y": 0.0, "type": "rest_area"},
         {"x": 9000.0, "y": 0.0, "type": "motel"}]
NIGHT = 2 * 1440 + 3 * 60          # day 2 (weekday), 03:00


class ParkingTests(unittest.TestCase):
    def test_curve(self):
        self.assertEqual(curve_value("truck_stop", 3, False), 96)
        self.assertEqual(curve_value("rest_area", 12, False), 35)
        self.assertAlmostEqual(curve_value("truck_stop", 1.5, False), 94)          # between 0 h (92) and 3 h (96)
        self.assertLess(curve_value("parking", 3, False), curve_value("rest_area", 3, False))

    def test_slider_scales(self):
        p = Parking(SPOTS)
        mid = p.occupancy(SPOTS[0], NIGHT)
        p.config.busy = 0
        low = p.occupancy(SPOTS[0], NIGHT)
        p.config.busy = 100
        high = p.occupancy(SPOTS[0], NIGHT)
        self.assertLess(low, mid)
        self.assertLess(mid, high)

    def test_left_a_lot_at_night_and_stopped_on_a_ramp_means_it_was_full(self):
        """0.74.17: the game fills the lot, the app follows what the player did - never a guess."""
        p = Parking(SPOTS)
        self.assertIsNone(p.tick(NIGHT, 30.0, 0.0, 3.0, False, "truck_stop", now=0))     # rolling in, slowly
        self.assertIsNone(p.tick(NIGHT, 40.0, 0.0, 3.0, False, "truck_stop", now=40))    # looking for a spot
        self.assertIsNone(p.tick(NIGHT, 400.0, 0.0, 20.0, False, "road", now=60))        # left without parking
        ev = p.tick(NIGHT + 5, 900.0, 0.0, 0.0, True, "road", now=200)                   # parked on the ramp
        self.assertEqual(ev["event"], "lot_full")
        self.assertEqual(ev["spot"]["type"], "truck_stop")
        self.assertEqual(ev["next"]["type"], "motel")                                     # nearest other, not itself
        self.assertAlmostEqual(ev["dist_mi"], round(8100 / 1609.344, 1))
        self.assertTrue(p.illegal)
        self.assertIsNone(p.tick(NIGHT + 6, 900.0, 0.0, 0.0, True, "road", now=210))     # once
        p.tick(NIGHT + 7, 950.0, 0.0, 12.0, False, "road", now=220)                       # drove away
        self.assertFalse(p.illegal)

    def test_parked_on_the_lot_found_a_spot_and_quiet_cases(self):
        p = Parking(SPOTS)
        p.tick(NIGHT, 30.0, 0.0, 3.0, False, "truck_stop", now=0)
        self.assertIsNone(p.tick(NIGHT, 30.0, 0.0, 0.0, True, "truck_stop", now=40))
        self.assertTrue(p.found_spot)
        self.assertFalse(p.illegal)
        day = Parking(SPOTS)                                         # noon: leaving a lot is just leaving it
        day.tick(2 * 1440 + 720, 30.0, 0.0, 3.0, False, "truck_stop", now=0)
        day.tick(2 * 1440 + 720, 400.0, 0.0, 20.0, False, "road", now=60)
        self.assertIsNone(day.tick(2 * 1440 + 725, 900.0, 0.0, 0.0, True, "road", now=200))
        quick = Parking(SPOTS)                                       # drove straight through (fuel): not looking
        quick.tick(NIGHT, 30.0, 0.0, 3.0, False, "truck_stop", now=0)
        quick.tick(NIGHT, 400.0, 0.0, 20.0, False, "road", now=5)
        self.assertIsNone(quick.tick(NIGHT + 5, 900.0, 0.0, 0.0, True, "road", now=100))
        late = Parking(SPOTS)                                        # stopped much later: another story
        late.tick(NIGHT, 30.0, 0.0, 3.0, False, "truck_stop", now=0)
        late.tick(NIGHT, 400.0, 0.0, 20.0, False, "road", now=60)
        self.assertIsNone(late.tick(NIGHT + 60, 900.0, 0.0, 0.0, True, "road", now=5000))
        off = Parking(SPOTS, ParkingConfig(enabled=False))
        self.assertIsNone(off.tick(NIGHT, 30.0, 0.0, 0.0, True, "truck_stop"))

    def test_load_missing_file_and_illegal_night(self):
        self.assertEqual(Parking.load(Path(tempfile.mkdtemp()) / "none.json").spots, [])
        f = Path(tempfile.mkdtemp()) / "sleep_spots.json"
        f.write_text(json.dumps({"version": 1, "spots": SPOTS}), encoding="utf-8")
        self.assertEqual(len(Parking.load(f).spots), 3)
        c = Condition()
        c.on_sleep("big_sleeper", "illegal", 60)
        self.assertEqual(c.penalty, 50)                                            # a sleeper on a ramp: bad night
        c.on_sleep("big_sleeper")
        self.assertEqual(c.penalty, 0)


if __name__ == "__main__":
    unittest.main()
