import random
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from companion import probe_dashboard
from companion.pretrip_findings import FindingsConfig
from companion.spare_tire import MESSAGES, SpareBook, SpareConfig, repaired_at_service
import threading
from types import SimpleNamespace

from companion.test_inspect import App, S


class BookTests(unittest.TestCase):
    def test_swap_minutes_from_the_range_and_messages_vary(self):
        book, cfg, rng = SpareBook(), SpareConfig(swap_min=25, swap_max=50), random.Random(3)
        seen, last = set(), None
        for _ in range(30):
            m, msg = book.swap(rng, cfg, "T1", "low tire", 80)
            self.assertTrue(25 <= m <= 50)
            self.assertIn(str(m), msg)
            self.assertNotEqual(msg.replace(str(m), ""), last)            # never the same words twice in a row
            last = msg.replace(str(m), "")
            seen.add(last)
        self.assertGreater(len(seen), 3)
        self.assertEqual(book.total(), 30 * 80)                           # the catalog's price by default

    def test_own_cost_range_settle_and_save(self):
        book = SpareBook()
        book.swap(random.Random(1), SpareConfig(cost_min=40, cost_max=60), "T1", "leak", 999)
        self.assertTrue(40 <= book.total() <= 60)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "pending_repairs.json"
            book.save(p)
            again = SpareBook.load(p)
        self.assertEqual([x.id for x in again.pending], ["T1"])
        self.assertEqual(len(again.settle()), 1)
        self.assertEqual(again.pending, [])

    def test_a_service_is_the_game_repairing_a_standing_truck(self):
        before = {"truck.wear.wheels": 0.08, "truck.wear.engine": 0.03}
        self.assertTrue(repaired_at_service(before, {"truck.wear.wheels": 0.0, "truck.wear.engine": 0.03}, 0.0))
        self.assertFalse(repaired_at_service(before, {"truck.wear.wheels": 0.0}, 12.0))         # driving
        self.assertFalse(repaired_at_service(before, {"truck.wear.wheels": 0.081}, 0.0))       # more wear
        self.assertFalse(repaired_at_service(before, dict(before), 0.0))

    def test_clean_orders_and_caps(self):
        c = SpareConfig(swap_min=90, swap_max=10, cost_min=-5).clean()
        self.assertEqual((c.swap_min, c.swap_max, c.cost_min), (10, 90, 0))


class SpareApp(App):
    def __init__(self):
        super().__init__()
        self.settings = S(pretrip_foot="on")
        self.data_dir = Path(tempfile.mkdtemp())
        self.expenses = []
        self.f.catalog = {"T1": {"id": "T1", "slug": "tire_mildly_low", "zone": "wheels_tires", "frequency": {},
                                 "repair": {"cost_usd": {"min": 70, "max": 70}}, "phone": {}}}
        self.cfg = FindingsConfig(chance_pct=99)

    def _ow_expense(self, cat, cents, reason, gt):
        self.expenses.append((cat, cents, reason))


class SpareFlowTests(unittest.TestCase):
    def setUp(self):
        self.app = SpareApp()
        p = mock.patch.object(probe_dashboard, "send_command", side_effect=lambda c: self.app.sent.append(c) or True)
        p.start()
        self.addCleanup(p.stop)
        self.events = {}
        q = mock.patch.object(probe_dashboard, "session", SimpleNamespace(_lock=threading.Lock(), last_events=self.events))
        q.start()
        self.addCleanup(q.stop)

    def push(self, **ev):
        self.events["spf.inspect"] = {"seq": (self.events.get("spf.inspect") or {}).get("seq", 0) + 1, **ev}
        self.app._insp_tick()

    def walk_a_bad_tire(self):
        self.app.insp_start()
        from companion import inspect_ui
        real = random.Random                                     # the pre-roll is random: seeded, a tire is found
        with mock.patch.object(inspect_ui.random, "Random", lambda *a: real(1)):
            self.push(started=["drive"])
        self.push(zone="drive_l", step="drive", step_done=1, all=1)

    def test_the_spare_goes_on_and_the_old_tire_waits_for_a_service(self):
        self.walk_a_bad_tire()
        self.assertEqual(self.app.f.open, [])                               # no open defect: the spare is on
        self.assertTrue(any(c.startswith("SKIP ") and 25 <= int(c[5:]) <= 50 for c in self.app.sent))
        self.assertTrue(any(t[0] in MESSAGES or "spare" in t[0].lower() or "tire" in t[0].lower() for t in self.app.toasts))
        self.assertEqual(self.app.expenses, [])                              # nothing paid yet
        self.assertEqual(len(self.app._spare().pending), 1)
        self.app._spare_tick({"truck.wear.wheels": 0.10, "truck.speed": 0.0})
        self.app._spare_tick({"truck.wear.wheels": 0.10, "truck.speed": 0.0})
        self.assertEqual(self.app.expenses, [])
        self.app._spare_tick({"truck.wear.wheels": 0.0, "truck.speed": 0.0})   # the game's repair: a service
        self.assertEqual(len(self.app.expenses), 1)
        self.assertEqual(self.app.expenses[0][1], 7000)
        self.assertEqual(self.app._spare().pending, [])

    def test_switched_off_the_tire_stays_an_open_defect(self):
        self.app.settings["spare_on"] = False
        self.walk_a_bad_tire()
        self.assertEqual([d.id for d in self.app.f.open], ["T1"])
        self.assertFalse(any(c.startswith("SKIP ") for c in self.app.sent))

    def test_not_only_at_a_service_pays_at_once(self):
        self.app.settings["spare_service_only"] = False
        self.walk_a_bad_tire()
        self.assertEqual(len(self.app.expenses), 1)
        self.assertEqual(self.app._spare().pending, [])

    def test_the_driver_says_what_he_finds(self):
        # 0.73.97: 's lines - start, the dead tire, the spare, the end of the walk
        said = []
        self.app.announcer = SimpleNamespace(play=lambda names: said.extend(names))
        self.app.root = SimpleNamespace(after=lambda ms, fn: fn())
        self.app.insp_start()
        # the pre-roll is random (99 % over two steps = ~90 % each): seeded, so the drive tire is always the bad one
        from companion import inspect_ui
        real = random.Random
        with mock.patch.object(inspect_ui.random, "Random", lambda *a: real(1)):
            self.push(started=["drive", "front"])
        bad = next(c[12:] for c in self.app.sent if c.startswith("INSPECT bad "))
        good = "drive_r" if bad == "drive_l" else "drive_l"
        self.push(zone=good, step="drive", step_done=0, all=0, dual=1)
        self.push(zone=bad, step="drive", step_done=1, all=0, dual=1)
        self.app.cfg = FindingsConfig(chance_pct=0)
        self.push(zone="front", step="front", step_done=1, all=1)
        self.assertEqual(said[:5], ["pt_start", "pt_inner_good", "pt_tire_bad", "pt_spare_start", "pt_spare_done"])
        self.assertIn(said[5], ("pt_lights_good", "pt_found"))
        self.assertEqual(said[-1], "pt_all_issues")
        said.clear()
        self.app.settings["pt_voice"] = False
        self.app.insp_start()
        self.push(started=["front"])
        self.assertEqual(said, [])

    def test_no_skip_with_zero_minutes(self):
        self.app.settings.update(spare_min=0, spare_max=0)
        self.walk_a_bad_tire()
        self.assertFalse(any(c.startswith("SKIP ") for c in self.app.sent))


if __name__ == "__main__":
    unittest.main()
