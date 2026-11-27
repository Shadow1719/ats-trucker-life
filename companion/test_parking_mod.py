"""0.43: the generated parking mod - only truck places change, odds follow the slider, the game's units all stay."""
import tempfile
import unittest
import zipfile
from pathlib import Path

from companion import parking_mod as pk

BASE = """SiiNunit
{
parked_vehicle : car.parked
{
	low_poly_only: true
	allowed_vehicle[]: "car"
}

parked_vehicle : truck_only.parked.physics.day
{
	allowed_vehicle[]: "truck"
	probability_day: 1.0
    probability_night: 0.0
}

parked_vehicle : truck_trlr.always.parked.physics
{
	always_visible: true
	allowed_trailer[]: "traffic.trailer.scs_box_53"
}

parked_vehicle : truck_only.always.parked.physics.a_cab
{
	always_visible: true
	driver: true
}

parked_vehicle : truck_trlr.always.parked.physics.event
{
	always_visible: true
}
}
"""


class ParkingModTests(unittest.TestCase):
    def test_probabilities_follow_slider(self):
        lo, mid, hi = pk.probabilities(0), pk.probabilities(50), pk.probabilities(100)
        self.assertLess(lo[0], mid[0]); self.assertLess(mid[0], hi[0])
        self.assertLess(mid[0], mid[1])                         # truck stops are fuller at night
        self.assertLessEqual(hi[1], 1.0)

    def test_only_truck_places_change(self):
        text, rep = pk.build(50, ("base.scs", BASE))
        day, night = pk.probabilities(50)
        self.assertEqual(sorted(rep["units"]), ["truck_only.parked.physics.day", "truck_trlr.always.parked.physics"])
        self.assertIn(f"probability_day: {day}", text)
        self.assertIn("probability_night: 0.0", text)           # a day place stays empty at night
        trlr = text.split("truck_trlr.always.parked.physics\n")[1].split("}")[0]
        self.assertIn("always_visible: false", trlr)
        self.assertIn(f"probability_night: {night}", trlr)
        self.assertIn('allowed_trailer[]: "traffic.trailer.scs_box_53"', trlr)
        a_cab = text.split("a_cab")[1].split("}")[0]
        self.assertIn("always_visible: true", a_cab)             # a driver in the cab: untouched
        self.assertEqual(text.count("parked_vehicle :"), 5)
        self.assertIn('allowed_vehicle[]: "car"', text)

    def test_write_and_read_back(self):
        d = Path(tempfile.mkdtemp())
        text, rep = pk.build(70, ("base.scs", BASE))
        out = pk.write(text, rep, d / pk.OUT_NAME)
        with zipfile.ZipFile(out) as z:
            self.assertEqual(z.read(pk.PARKED).decode(), text)
        self.assertEqual(pk.built_busy(d), 70)
        self.assertTrue(pk.remove(d))
        self.assertIsNone(pk.built_busy(d))


if __name__ == "__main__":
    unittest.main()
