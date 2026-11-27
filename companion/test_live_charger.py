import tempfile
import unittest
from pathlib import Path

from companion.expense_engine import ExpenseCategory, ExpenseTransaction
from companion.expense_store import ExpenseStore
from companion.live_charger import LiveCharger


class Clock:
    t = 0.0
    def __call__(self): return self.t


class LiveChargerTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.store = ExpenseStore(Path(self._td.name) / "e.json")
        self.store.add(ExpenseTransaction("food:1:-:r", ExpenseCategory.FOOD, 1859, 1, "Meal"))
        self.store.add(ExpenseTransaction("misc:2:-:r", ExpenseCategory.MISC, 20, 2, "Tiny"))
        self.sent, self.clock = [], Clock()
        self.c = LiveCharger(self.store, lambda cmd: self.sent.append(cmd) or True, clock=self.clock)

    def tearDown(self):
        self._td.cleanup()

    def test_charges_one_at_a_time_and_marks_applied(self):
        self.c.tick(True, "confirmed", 2725)
        self.assertEqual(self.sent, ["CHARGE food:1:-:r 19 2725"])
        self.assertEqual(self.store.transactions()["food:1:-:r"]["status"], "live_sending")
        self.c.tick(True, "confirmed", 2725)                  # nothing new while in flight
        self.assertEqual(len(self.sent), 1)
        self.c.on_result({"id": "food:1:-:r", "ok": True, "reason": "charged", "before": 2725, "after": 2706})
        self.assertEqual(self.store.transactions()["food:1:-:r"]["status"], "applied")
        self.c.tick(True, "confirmed", 2706)                  # $0.20 rounds to 0: left pending
        self.assertEqual(len(self.sent), 1)

    def test_disabled_or_unconfirmed_sends_nothing(self):
        self.c.tick(False, "confirmed", 2725)
        self.c.tick(True, "candidates", 2725)
        self.assertEqual(self.sent, [])

    def test_money_changed_is_retried_with_fresh_amount(self):
        self.c.tick(True, "confirmed", 2725)
        self.c.on_result({"id": "food:1:-:r", "ok": False, "reason": "money_changed", "before": 2525, "after": 2525})
        self.assertEqual(self.store.transactions()["food:1:-:r"]["status"], "pending")
        self.c.tick(True, "confirmed", 2525)
        self.assertEqual(self.sent[-1], "CHARGE food:1:-:r 19 2525")

    def test_insufficient_drops_unless_charge_later(self):
        self.c.tick(True, "confirmed", 5)
        self.c.on_result({"id": "food:1:-:r", "ok": False, "reason": "insufficient", "before": 5, "after": 5})
        self.assertEqual(self.store.transactions()["food:1:-:r"]["status"], "missed")   # dropped by default
        self.assertIn("not enough money", self.c.last_message)

    def test_no_result_resends_same_id_and_crash_leaves_uncertain(self):
        self.c.tick(True, "confirmed", 2725)
        self.clock.t = 11
        self.c.tick(True, "confirmed", 2725)
        self.assertEqual(self.sent, ["CHARGE food:1:-:r 19 2725"] * 2)   # same id: probe dedupes
        again = ExpenseStore(self.store.path)                          # app restart before the ack
        self.assertEqual(again.uncertain_live(), ["food:1:-:r"])
        self.assertNotIn("food:1:-:r", [k for k, _ in again.pending()])  # never auto re-sent


class MissedTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.store = ExpenseStore(Path(self._td.name) / "e.json")
        self.store.add(ExpenseTransaction("food:1:-:refuel-meal:refuel:then:0", ExpenseCategory.FOOD, 1859, 1, "Meal"))
        self.store.add(ExpenseTransaction("motel:2:-:sleep-motel:sleep:then:0", ExpenseCategory.MOTEL, 8900, 2, "Motel"))
        self.clock = Clock(); self.clock.t = 0.0
        self.sent = []
        self.c = LiveCharger(self.store, lambda cmd: self.sent.append(cmd) or True, clock=self.clock,
                             charge_later=lambda rule: rule == "sleep-motel")

    def tearDown(self):
        self._td.cleanup()

    def test_grace_then_missed_unless_charge_later(self):
        self.c.tick(True, "candidates", None)              # bank not linked yet
        self.clock.t = 10
        self.c.tick(True, "candidates", None)              # still inside the grace window
        self.assertEqual(self.store.transactions()["food:1:-:refuel-meal:refuel:then:0"]["status"], "pending")
        self.clock.t = 16
        self.c.tick(True, "candidates", None)
        tx = self.store.transactions()
        self.assertEqual(tx["food:1:-:refuel-meal:refuel:then:0"]["status"], "missed")
        self.assertEqual(tx["food:1:-:refuel-meal:refuel:then:0"]["missed_reason"], "bank not linked")
        self.assertEqual(tx["motel:2:-:sleep-motel:sleep:then:0"]["status"], "pending")   # this type waits
        self.c.tick(True, "confirmed", 3000)
        self.assertEqual(self.sent, ["CHARGE motel:2:-:sleep-motel:sleep:then:0 89 3000"])   # missed one never sent

    def test_insufficient_waits_for_money_to_rise(self):
        # 0.55.13 regression: with negative money the same charge went out 2,909 times (1/s)
        self.store.mark_missed("food:1:-:refuel-meal:refuel:then:0", "test")      # only the motel is left
        self.c.tick(True, "confirmed", 100)
        self.assertEqual(len(self.sent), 1)
        self.c.on_result({"id": "motel:2:-:sleep-motel:sleep:then:0", "ok": False, "reason": "insufficient",
                          "before": 100, "after": 100})
        self.assertIn("Not enough money", self.c.last_message)
        self.c.last_message = ""
        for t in range(100):
            self.clock.t = t
            self.c.tick(True, "confirmed", 100 if t < 50 else -250)   # same or less money
        self.assertEqual(len(self.sent), 1)                            # never re-sent
        self.assertEqual(self.c.last_message, "")                      # and said only once
        self.assertEqual(self.store.transactions()["motel:2:-:sleep-motel:sleep:then:0"]["status"], "pending")
        self.c.tick(True, "confirmed", 120)                            # money rose: one more try
        self.assertEqual(self.sent[-1], "CHARGE motel:2:-:sleep-motel:sleep:then:0 89 120")
        self.assertEqual(len(self.sent), 2)

    def test_negative_money_does_not_ask_the_probe(self):
        self.store.mark_missed("food:1:-:refuel-meal:refuel:then:0", "test")
        for t in range(30):
            self.clock.t = t
            self.c.tick(True, "confirmed", -500)
        self.assertEqual(self.sent, [])
        self.assertIn("Not enough money", self.c.last_message)
        self.c.last_message = ""
        self.c.tick(True, "confirmed", 50)                             # still not enough: no message again
        self.assertEqual((self.sent, self.c.last_message), ([], ""))
        self.c.tick(True, "confirmed", 5000)
        self.assertEqual(self.sent, ["CHARGE motel:2:-:sleep-motel:sleep:then:0 89 5000"])

    def test_linking_inside_the_grace_window_charges_normally(self):
        self.c.tick(True, "candidates", None)
        self.clock.t = 3
        self.c.tick(True, "confirmed", 3000)
        self.assertTrue(self.sent and self.sent[0].startswith("CHARGE food:1"))


if __name__ == "__main__":
    unittest.main()
