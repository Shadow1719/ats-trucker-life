import copy
import unittest
from pathlib import Path

from companion.expense_engine import ExpenseCategory
from companion.expense_rules import RuleSet, RuleSetError, evaluate_condition

EXAMPLE = Path(__file__).resolve().parent / "rules.example.json"


def ruleset(rules, cabs=None):
    return RuleSet.from_mapping({"schema": 1, "currency": "USD", "cabs": cabs or {}, "rules": rules})


MOTEL = {
    "id": "motel",
    "on": "sleep",
    "if": {"var": "truck.cab", "eq": "daycab"},
    "then": {"charge": {"category": "motel", "amount": 89, "label": "Motel"}},
    "else": {"charge": {"category": "shower", "amount": 12.5, "label": "Shower"}},
}


class LoadingTests(unittest.TestCase):
    def test_example_file_is_valid(self):
        rs = RuleSet.from_file(EXAMPLE)
        self.assertGreaterEqual(len(rs.rules), 3)

    def test_native_categories_are_refused(self):
        for cat in ("fuel", "fines"):
            bad = copy.deepcopy(MOTEL)
            bad["then"] = {"charge": {"category": cat, "amount": 1}}
            with self.assertRaisesRegex(RuleSetError, "natively"):
                ruleset([bad])

    def test_validation_errors(self):
        cases = [
            dict(MOTEL, on="slept"),                                     # unknown trigger
            dict(MOTEL, **{"if": {"var": "x", "like": 1}}),              # unknown operator
            dict(MOTEL, **{"if": {"var": "x", "eq": 1, "ne": 2}}),       # two operators
            dict(MOTEL, then={"charge": {"category": "food", "amount": 1, "min": 1, "max": 2}}),
            dict(MOTEL, then={"charge": {"category": "food", "min": 5, "max": 2}}),
            dict(MOTEL, then={"charge": {"category": "food", "amount": -1}}),
            dict(MOTEL, then={"charge": {"category": "food", "amount": 1, "chance": 1.5}}),
            dict(MOTEL, then={"pay": 1}),
            dict(MOTEL, id="bad:id"),
            dict(MOTEL, extra=True),
        ]
        for rule in cases:
            with self.subTest(rule=rule), self.assertRaises(RuleSetError):
                ruleset([rule])

    def test_duplicate_ids(self):
        with self.assertRaisesRegex(RuleSetError, "duplicate"):
            ruleset([MOTEL, MOTEL])

    def test_schema_and_currency(self):
        with self.assertRaises(RuleSetError):
            RuleSet.from_mapping({"schema": 2, "rules": []})
        with self.assertRaises(RuleSetError):
            RuleSet.from_mapping({"schema": 1, "currency": "EUR", "rules": []})

    def test_disabled_rules_are_skipped(self):
        rs = ruleset([dict(MOTEL, enabled=False)])
        self.assertEqual(rs.rules, ())


class EvaluationTests(unittest.TestCase):
    def test_then_and_else_branches(self):
        rs = ruleset([MOTEL], cabs={"by_truck_id": {"kenworth.t680": "daycab"}})
        then = rs.evaluate("sleep", rs.build_context({"game.time": 900, "truck.id": "kenworth.t680"}))
        self.assertEqual(then[0].status, "MATCHED_THEN")
        self.assertEqual(then[0].transactions[0].amount_cents, 8900)
        self.assertEqual(then[0].transactions[0].category, ExpenseCategory.MOTEL)

        other = rs.evaluate("sleep", rs.build_context({"game.time": 900, "truck.id": "volvo.vnl"}))
        self.assertEqual(other[0].status, "MATCHED_ELSE")
        self.assertEqual(other[0].transactions[0].amount_cents, 1250)

    def test_other_triggers_do_not_fire(self):
        rs = ruleset([MOTEL])
        self.assertEqual(rs.evaluate("refuel", {"game.time": 1}), [])

    def test_missing_game_time_fails_closed(self):
        rs = ruleset([MOTEL])
        out = rs.evaluate("sleep", rs.build_context({}))
        self.assertEqual(out[0].status, "NOT_EVALUATED")
        self.assertEqual(out[0].transactions, ())

    def test_ids_and_rolls_are_deterministic(self):
        rule = {"id": "snack", "on": "refuel",
                "then": {"charge": {"category": "commodities", "min": 8, "max": 20, "chance": 0.5}}}
        rs = ruleset([rule])
        results = set()
        charged = 0
        for t in range(200):
            a = rs.evaluate("refuel", {"game.time": t})
            b = rs.evaluate("refuel", {"game.time": t})
            self.assertEqual(a[0].as_dict(), b[0].as_dict())
            for tx in a[0].transactions:
                self.assertTrue(800 <= tx.amount_cents <= 2000)
                results.add(tx.amount_cents)
                charged += 1
        self.assertTrue(60 < charged < 140, charged)  # roughly half at chance 0.5
        self.assertGreater(len(results), 20)

    def test_chance_extremes(self):
        never = ruleset([{"id": "n", "on": "refuel",
                          "then": {"charge": {"category": "food", "amount": 5, "chance": 0}}}])
        always = ruleset([{"id": "a", "on": "refuel",
                           "then": {"charge": {"category": "food", "amount": 5, "chance": 1}}}])
        for t in range(50):
            self.assertEqual(never.evaluate("refuel", {"game.time": t})[0].transactions, ())
            self.assertEqual(len(always.evaluate("refuel", {"game.time": t})[0].transactions), 1)

    def test_event_attributes_and_multiple_charges(self):
        rule = {"id": "meal", "on": "job.delivered",
                "if": {"var": "event.delivery.time", "gt": 480},
                "then": [{"charge": {"category": "food", "amount": 18}},
                         {"charge": {"category": "misc", "amount": 3, "label": "Coffee"}}]}
        rs = ruleset([rule])
        ctx = rs.build_context({"game.time": 5}, {"_": "job.delivered", "delivery.time": 600})
        out = rs.evaluate("job.delivered", ctx)[0]
        self.assertEqual([t.amount_cents for t in out.transactions], [1800, 300])
        self.assertEqual(len({t.transaction_id for t in out.transactions}), 2)
        self.assertEqual(ctx["event.type"], "job.delivered")

    def test_cab_by_name(self):
        rs = ruleset([MOTEL], cabs={"default": "sleeper", "by_name": {"Peterbilt 579": "daycab"}})
        self.assertEqual(rs.build_context({"truck.brand": "Peterbilt", "truck.name": "579"})["truck.cab"], "daycab")
        self.assertEqual(rs.build_context({})["truck.cab"], "sleeper")


class ConditionTests(unittest.TestCase):
    def test_operators(self):
        ctx = {"a": 5, "s": "x", "b": False}
        self.assertTrue(evaluate_condition({"var": "a", "gte": 5}, ctx))
        self.assertFalse(evaluate_condition({"var": "a", "lt": 5}, ctx))
        self.assertTrue(evaluate_condition({"var": "s", "in": ["x", "y"]}, ctx))
        self.assertTrue(evaluate_condition({"var": "b", "eq": False}, ctx))
        self.assertFalse(evaluate_condition({"var": "s", "gt": 1}, ctx))  # type mismatch

    def test_missing_variable_is_false_even_for_ne(self):
        self.assertFalse(evaluate_condition({"var": "nope", "ne": 1}, {}))
        self.assertTrue(evaluate_condition({"var": "nope", "exists": False}, {}))
        self.assertFalse(evaluate_condition({"var": "nope", "exists": True}, {"nope": None}))

    def test_combinators(self):
        ctx = {"a": 1}
        self.assertTrue(evaluate_condition({"all": []}, ctx))
        self.assertFalse(evaluate_condition({"any": []}, ctx))
        self.assertTrue(evaluate_condition({"not": {"var": "a", "eq": 2}}, ctx))
        self.assertTrue(evaluate_condition(
            {"any": [{"var": "a", "eq": 2}, {"all": [{"var": "a", "eq": 1}]}]}, ctx))


if __name__ == "__main__":
    unittest.main()
