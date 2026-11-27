"""0.74.25.50: the station tour (station_tour.py) and its data."""
import tempfile
import unittest
from pathlib import Path

from companion import station_tour as st

STOPS = [{"id": "a", "kind": "prefab", "name": "us_gas_a", "x": 10.0, "h": 5.0, "z": -20.0, "a": 1.5, "city": "Barstow",
          "state": "California", "count": 3},
         {"id": "b", "kind": "trigger", "name": "layout b", "x": 1.0, "h": 2.0, "z": 3.0},
         {"id": "c", "kind": "model", "name": "gas_shop_c", "x": 0.0, "h": 0.0, "z": 0.0}]


class TourTests(unittest.TestCase):
    def test_marks_persist_and_next_skips_ticked(self):
        with tempfile.TemporaryDirectory() as td:
            t = st.Tour(Path(td), STOPS)
            self.assertEqual(t.next_open(1), 2)
            t.mark(2, "ok")
            self.assertEqual(t.next_open(1), 3)
            self.assertEqual(t.next_open(1, -1), 3)               # wraps backwards past the ticked one
            t2 = st.Tour(Path(td), STOPS)
            self.assertEqual(t2.marks, {"b": "ok"})
            self.assertEqual(t2.counts(), {"ok": 1, "bad": 0, "skip": 0, "open": 2})
            t2.mark(2, "")
            self.assertEqual(st.Tour(Path(td), STOPS).marks, {})
            t2.mark(1, "nonsense")
            self.assertEqual(t2.marks, {})

    def test_all_ticked_stays_put_and_clamps(self):
        with tempfile.TemporaryDirectory() as td:
            t = st.Tour(Path(td), STOPS)
            for i in (1, 2, 3):
                t.mark(i, "skip")
            self.assertEqual(t.next_open(2), 2)
            self.assertEqual(t.clamp(99), 3)
            self.assertEqual(t.clamp("x"), 1)
            self.assertEqual(st.Tour(Path(td), []).clamp(5), 0)

    def test_teleport_command_and_text(self):
        with tempfile.TemporaryDirectory() as td:
            t = st.Tour(Path(td), STOPS)
            self.assertEqual(t.command(1), "TELEPORT 10.00 5.50 -20.00 1.5000 0")
            self.assertIn("near Barstow, California", t.describe(1))
            self.assertIn("a landmark of this one place", t.describe(1))
            self.assertIsNone(st.Tour(Path(td), []).command(1))

    def test_shipped_data_is_well_formed(self):
        stops = st.load_stops()
        self.assertGreater(len(stops), 100)
        self.assertEqual(len({s["id"] for s in stops}), len(stops))
        for s in stops:
            for k in ("x", "h", "z", "a"):
                self.assertIsInstance(s[k], (int, float))
            self.assertIn(s["kind"], ("prefab", "trigger", "model"))


if __name__ == "__main__":
    unittest.main()
