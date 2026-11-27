"""End to end at a gas station: cab type, cabin items, driver needs, price profile, purchase memory."""
import json
import tempfile
import unittest
from pathlib import Path

from companion.expense_rules import RuleSet
from companion.expense_store import ExpenseStore
from companion.spf_session import SpfSession

RULES = json.loads(Path("companion/rules.example.json").read_text(encoding="utf-8"))


def session(td, state):
    s = SpfSession(rules=RuleSet.from_mapping(RULES), store=ExpenseStore(Path(td) / "expenses.json"),
                   memory_path=Path(td) / "purchase_times.json")
    s.state.update(state)
    return s


def charged(s, game_time):
    s.state["game.time"] = game_time
    before = set(s.new_intents)
    s._run_rules("refuel", None, None, None)  # noqa: SLF001
    return {tx.split(":")[3] for tx in s.new_intents if tx not in before}


class RefuelPipelineTests(unittest.TestCase):
    def test_cab_items_needs_and_memory(self):
        with tempfile.TemporaryDirectory() as td:
            s = session(td, {"truck.cab_auto": "daycab", "acc.coffee": True, "acc.pet": True,
                             "need.thirst": 70, "need.fatigue": 10})
            first = charged(s, 10000)
            self.assertIn("supply-coffee", first)          # coffee cup in the cab
            self.assertIn("supply-pet", first)             # cat in the cab
            self.assertIn("need-water", first)             # thirsty
            self.assertNotIn("need-coffee", first)         # not sleepy
            self.assertNotIn("supply-water", first)        # no water item in the cab
            # app restart: a new session with the same memory file does not buy the coffee again
            s2 = session(td, {"truck.cab_auto": "daycab", "acc.coffee": True, "acc.pet": True})
            self.assertNotIn("supply-coffee", charged(s2, 10060))
            self.assertIn("supply-coffee", charged(s2, 10000 + 361))   # after its 6 h interval
            # an older save loaded (time went back): not blocked
            s3 = session(td, {"acc.coffee": True})
            self.assertIn("supply-coffee", charged(s3, 5000))

    def test_cab_type_changes_the_gas_station_price_branch(self):
        rs = RuleSet.from_mapping(RULES)
        for cab, branch in (("daycab", "MATCHED_THEN"), ("big_sleeper", "MATCHED_ELSE")):
            ctx = rs.build_context({"game.time": 100, "truck.cab_auto": cab}, None, {"since.refuel-commodities": 10 ** 9})
            out = [o for o in rs.evaluate("refuel", ctx) if o.rule_id == "refuel-commodities"][0]
            self.assertEqual(out.status, branch, cab)

    def test_price_profile_scales_every_charge(self):
        rs = RuleSet.from_mapping({"schema": 1, "rules": [{"id": "x", "on": "refuel", "then": {"charge": {
            "category": "food", "amount": 10, "label": "x"}}}]})
        for pct, cents in ((100, 1000), (150, 1500), (50, 500)):
            ctx = rs.build_context({"game.time": 1, "economy.percent": pct})
            self.assertEqual(rs.evaluate("refuel", ctx)[0].transactions[0].amount_cents, cents)



class StockAtTheGasStationTests(unittest.TestCase):
    def test_refill_pays_per_missing_unit_and_no_drink_when_the_cab_has_one(self):
        rs = RuleSet.from_mapping(RULES)
        state = {"game.time": 100, "acc.water": True, "need.thirst": 80, "can_stock.water": True, "stock_low.water": True,
                 "stock.water": 1, "stock_missing.water": 5, "stock.soda": 0, "stock.drinks": 1}
        out = {o.rule_id: o for o in rs.evaluate("refuel", rs.build_context(state))}
        tx = out["supply-water"].transactions[0]
        self.assertTrue(500 <= tx.amount_cents <= 1000)          # $1-2 per bottle x 5 missing
        self.assertEqual(out["need-water"].transactions, ())      # still one bottle in the cab
        full = dict(state, **{"stock.water": 6, "stock_missing.water": 0, "stock.drinks": 6, "stock_low.water": False})
        out = {o.rule_id: o for o in rs.evaluate("refuel", rs.build_context(full))}
        self.assertEqual(out["supply-water"].transactions, ())    # cab stock is full: nothing bought
        empty = dict(state, **{"stock.water": 0, "stock_missing.water": 6, "stock.drinks": 0})
        out = {o.rule_id: o for o in rs.evaluate("refuel", rs.build_context(empty))}
        self.assertTrue(out["need-water"].transactions)           # thirsty, nothing in the cab


class PenaltyTests(unittest.TestCase):
    def test_penalty_charged_only_when_due(self):
        rs = RuleSet.from_mapping(RULES)
        out = {o.rule_id: o for o in rs.evaluate("refuel", rs.build_context({"game.time": 9, "penalty.hunger": True,
                                                                              "penalty.fatigue": False}))}
        self.assertTrue(out["penalty-hunger"].transactions)
        self.assertEqual(out["penalty-fatigue"].transactions, ())
        self.assertEqual(out["penalty-stretch"].transactions, ())        # not set at all (penalties off)


if __name__ == "__main__":
    unittest.main()
