import tempfile
import unittest
from pathlib import Path

from companion.maintenance import KM_PER_MI, Maintenance, MaintConfig, items_for


class MaintenanceTests(unittest.TestCase):
    def test_intervals_by_engine_and_gearbox(self):
        self.assertEqual(items_for("d13_455tc", "ishift_ato2612g"),
                         {"oil": 50_000, "gearbox": 500_000, "dpf": 350_000, "brakes": 250_000})
        self.assertEqual(items_for("x15_565", "endurant_hd")["oil"], 60_000)
        self.assertEqual(items_for("mx13_510", "13_speed")["gearbox"], 250_000)
        self.assertNotIn("dpf", items_for("c15_550", "18_speed"))         # an old CAT: no DPF

    def test_due_overdue_once_and_service(self):
        m = Maintenance(MaintConfig())
        t = ("p|AB 123", "volvo.vnl2018", "d13_455tc", "ishift_ato2612g")
        odo = 100_000.0
        self.assertEqual(m.news(*t, odo), [])                               # first seen: counted from now
        news = m.news(*t, odo + 50_000 * KM_PER_MI)
        self.assertEqual([(s["item"], s["state"]) for s in news], [("oil", "due")])
        self.assertEqual(m.news(*t, odo + 50_100 * KM_PER_MI), [])          # said once
        self.assertEqual(m.overdue(*t, odo + 56_000 * KM_PER_MI), ["oil"])
        self.assertEqual(m.serviced(*t, "oil", odo + 56_000 * KM_PER_MI), 450)
        self.assertEqual(m.overdue(*t, odo + 56_100 * KM_PER_MI), [])

    def test_scale_and_save(self):
        m = Maintenance(MaintConfig(scale=50))
        t = ("p|X 1", "x", "dd15", "dt12")
        m.status(*t, 1000.0)
        self.assertEqual([s["state"] for s in m.status(*t, 1000.0 + 25_000 * KM_PER_MI) if s["item"] == "oil"], ["due"])
        p = Path(tempfile.mkdtemp()) / "m.json"
        m.save(p)
        self.assertIn("p|X 1", Maintenance.load(p).trucks)


class AuditBookTests(unittest.TestCase):
    """0.74.23.41: a audit 2026-10-30 D01-D03 ( 2.3, 10 A.2 / A.6, 11.5)."""
    CFG = ("volvo.vnl2018", "d13_455tc", "ishift_ato2612g")

    def test_d01_two_identical_trucks_keep_their_own_books(self):
        m = Maintenance(MaintConfig())
        m.status("p|A", *self.CFG, 100_000.0)
        m.status("p|B", *self.CFG, 100_000.0)
        m.serviced("p|A", *self.CFG, "oil", 100_000.0 + 49_000 * KM_PER_MI)
        oil_b = [s for s in m.status("p|B", *self.CFG, 100_000.0 + 49_000 * KM_PER_MI) if s["item"] == "oil"][0]
        self.assertEqual(oil_b["since_mi"], 49_000)                           # A's oil change is not B's

    def test_d02_an_engine_swap_keeps_the_brakes_history(self):
        m = Maintenance(MaintConfig())
        m.serviced("p|A", *self.CFG, "brakes", 0.0 + 1)
        odo = 1 + 260_000 * KM_PER_MI
        self.assertIn("brakes", m.overdue("p|A", *self.CFG, odo + 20_000 * KM_PER_MI))
        swapped = ("volvo.vnl2018", "d13_500tc", "ishift_ato2612g")
        st = {s["item"]: s for s in m.status("p|A", *swapped, odo + 20_000 * KM_PER_MI)}
        self.assertEqual(st["brakes"]["state"], "overdue")                    # was "ok, 0 mi" after the swap
        self.assertEqual((st["oil"]["state"], st["oil"]["since_mi"]), ("ok", 0))   # the new engine: fresh oil

    def test_d03_first_seen_is_unknown_not_ok(self):
        m = Maintenance(MaintConfig())
        st = {s["item"]: s for s in m.status("p|SH", *self.CFG, 900_000 * KM_PER_MI)}
        self.assertEqual({s["state"] for s in st.values()}, {"unknown"})
        self.assertEqual(m.news("p|SH", *self.CFG, 900_000 * KM_PER_MI), [])  # no reminder from a guess

    def test_an_old_shared_book_is_carried_over_once(self):
        m = Maintenance(MaintConfig())
        m.trucks[Maintenance.key(*self.CFG)] = {"last": {"oil": 5000.0}, "told": {}}
        st = {s["item"]: s for s in m.status("p|A", *self.CFG, 5000.0 + 10_000 * KM_PER_MI)}
        self.assertEqual((st["oil"]["since_mi"], st["oil"]["known"]), (10_000, False))
        self.assertNotIn(Maintenance.key(*self.CFG), m.trucks)


if __name__ == "__main__":
    unittest.main()
