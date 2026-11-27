import unittest

from companion.trigger_engine import RuleContext, evaluate


class TriggerTests(unittest.TestCase):
    def test_fine_event_emits_record(self):
        r = evaluate(RuleContext(
            {}, {},
            {"_": "player.fined", "fine.offence": "red_signal", "fine.amount": 450},
        ))
        self.assertEqual(r[0].action, "record_fine")

    def test_job_delivery(self):
        r = evaluate(RuleContext(
            {}, {},
            {"_": "job.delivered", "revenue": 12345, "earned.xp": 804},
        ))
        self.assertEqual(r[0].action, "record_job_delivery")

    def test_refuel_requires_real_increase(self):
        r = evaluate(RuleContext(
            {"truck.fuel.amount": 100, "truck.id": "x"},
            {"truck.fuel.amount": 110, "truck.id": "x"},
        ))
        self.assertEqual(r[0].action, "confirm_refuel_payment")
        self.assertTrue(r[0].requires_confirmation)

    def test_fuel_decrease_is_not_refuel(self):
        r = evaluate(RuleContext(
            {"truck.fuel.amount": 100, "truck.id": "x"},
            {"truck.fuel.amount": 90, "truck.id": "x"},
        ))
        self.assertFalse(any(x.action == "confirm_refuel_payment" for x in r))

    def test_time_skip(self):
        r = evaluate(RuleContext({"game.time": 100}, {"game.time": 460}))
        self.assertEqual(r[0].action, "classify_time_skip")

    def test_time_rollback(self):
        r = evaluate(RuleContext({"game.time": 500}, {"game.time": 100}))
        self.assertTrue(any(x.action == "reset_session_state" for x in r))


if __name__ == "__main__":
    unittest.main()
