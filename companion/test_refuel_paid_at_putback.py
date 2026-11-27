"""2026-11-10 (the maintainer: "cardul de bonus, sa apara cand pui pistolul inapoi in pompa. atunci inseamna ca ai terminat. si banii
la fel. tot atunci trebuie sa platesti"): his log 2026-11-09 22:11:53 - "Refuel: 1.4 gal at ..." and a $4 charge while the
nozzle was still in hand (put back 22:12:56). A refuel seen while holding the nozzle now waits, summed, for the put-back."""
import collections
import threading
import unittest

from companion.derived_triggers import DerivedTrigger
from companion.expense_pipeline import ExpensePipeline


class Session:
    def __init__(self):
        self._lock = threading.RLock()
        self.counts = collections.Counter()
        self.last_events, self.state, self.written = {}, {}, []

    def _write(self, kind, rec):
        self.written.append(kind)


class Detector:
    def __init__(self):
        self.out = []

    def on_state(self, before, after):
        out, self.out = self.out, []
        return out

    def on_event(self, *a):
        pass


class RefuelAtPutBackTests(unittest.TestCase):
    def setUp(self):
        self.s = Session()
        self.det = Detector()
        self.p = ExpensePipeline(self.s, detector=self.det)
        self.runs = []
        self.p.run_rules = lambda name, ev, extra, evidence: self.runs.append((name, dict(extra or {})))
        self.holding = True
        self.p.hold_refuel = lambda: self.holding

    def refuel(self, litres):
        self.det.out = [DerivedTrigger("refuel", {"refuel.liters": litres}, {})]
        self.p.on_state({}, {})

    def test_nothing_while_the_nozzle_is_in_hand_then_once_summed(self):
        self.refuel(5.3)
        self.refuel(15.5)
        self.assertEqual(self.runs, [])
        self.assertEqual(self.s.counts["derived_refuel"], 0)   # the card terminal reads this count: nothing yet
        self.holding = False
        self.assertTrue(self.p.release_refuel())
        self.assertEqual(self.runs, [("refuel", {"refuel.liters": 20.8})])
        self.assertEqual(self.s.counts["derived_refuel"], 1)
        self.assertEqual(self.s.last_events["derived_refuel"]["refuel.liters"], 20.8)
        self.assertFalse(self.p.release_refuel())                # once

    def test_the_games_own_refuel_is_not_held(self):
        self.holding = False
        self.refuel(300.0)
        self.assertEqual(self.runs, [("refuel", {"refuel.liters": 300.0})])

    def test_other_triggers_never_wait(self):
        self.det.out = [DerivedTrigger("sleep", {"sleep.minutes": 600}, {})]
        self.p.on_state({}, {})
        self.assertEqual(self.runs, [("sleep", {"sleep.minutes": 600})])


if __name__ == "__main__":
    unittest.main()
