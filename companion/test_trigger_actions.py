import unittest

from companion.trigger_actions import TriggerActionDispatcher


class TriggerActionDispatcherTests(unittest.TestCase):
    def test_fine_is_recorded_locally_not_in_ats(self):
        dispatcher = TriggerActionDispatcher()
        result = dispatcher.dispatch(
            "record_fine",
            {"fine.offence": "red_signal", "fine.amount": 450},
            {"game.time": 1234, "truck.world.placement": [10.0, 20.0, 30.0]},
        )
        self.assertEqual(result.status, "RECORDED")
        self.assertEqual(len(dispatcher.ledger.transactions), 1)
        tx = dispatcher.ledger.transactions[0]
        self.assertEqual(tx.category.value, "fines")
        self.assertEqual(tx.amount_cents, 450)

    def test_duplicate_fine_is_idempotent(self):
        dispatcher = TriggerActionDispatcher()
        args = (
            "record_fine",
            {"fine.offence": "speeding", "fine.amount": 200},
            {"game.time": 500, "truck.world.placement": [0, 0, 0]},
        )
        self.assertEqual(dispatcher.dispatch(*args).status, "RECORDED")
        self.assertEqual(dispatcher.dispatch(*args).status, "DUPLICATE_OR_REJECTED")
        self.assertEqual(len(dispatcher.ledger.transactions), 1)

    def test_refuel_never_creates_ledger_entry(self):
        dispatcher = TriggerActionDispatcher()
        result = dispatcher.dispatch(
            "confirm_refuel_payment",
            {"gain_l": 30.0},
            {"game.time": 500, "truck.world.placement": [0, 0, 0]},
        )
        self.assertEqual(result.status, "PENDING_CONFIRMATION")
        self.assertEqual(len(dispatcher.ledger.transactions), 0)


if __name__ == "__main__":
    unittest.main()
