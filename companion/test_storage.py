import json
import unittest

from companion.expense_rules import RuleSet
from companion.needs import DriverNeeds, NeedsConfig

CLOCK = [0.0]


def stand(n, seconds, t=1000):
    for _ in range(seconds):
        CLOCK[0] += 1
        n.update(t, 0, now=CLOCK[0])


class StorageTests(unittest.TestCase):
    def test_quick_job_truck_is_not_yours(self):
        n = DriverNeeds(NeedsConfig(capacity={"water": 6, "soda": 6, "snacks": 4, "coffee": 3}, grid_storage=False))
        n.set_cabin({"water", "coffee"}, "big_sleeper", "quick_job", "volvo:s860")
        self.assertEqual((n.have, n.hidden_cap, n.stock_text()), (set(), {}, ""))
        ctx = n.context()
        self.assertEqual((ctx["can_stock.water"], ctx["stock.water"], ctx["carry_missing.water"]), (False, 0, 1))

    def test_own_truck_stores_by_cab_size(self):
        n = DriverNeeds(NeedsConfig(capacity={"water": 6, "soda": 6, "snacks": 4, "coffee": 3}, grid_storage=False))
        n.set_cabin(set(), "big_sleeper", "my_truck", "pete:579")
        # 0.55.8: fixed amounts by cab (needs.STORAGE_CAP) - a big sleeper holds about two weeks
        self.assertEqual(n.hidden_cap, {"water": 42, "soda": 8, "meal": 28, "snacks": 42, "coffee": 10})
        self.assertEqual(n.hidden, n.hidden_cap)                                          # full with the truck
        d = DriverNeeds(NeedsConfig(capacity={"water": 6, "soda": 6, "snacks": 4, "coffee": 3}, grid_storage=False))
        d.set_cabin(set(), "daycab", "my_truck", "kw:t680_day")
        self.assertEqual(d.hidden_cap["water"], 6)                                         # a day cab: little room
        n.set_cabin({"water"}, "big_sleeper", "my_truck", "pete:579")                       # same truck: no refill
        n.hidden["water"] = 1
        n.set_cabin({"water"}, "big_sleeper", "my_truck", "pete:579")
        self.assertEqual((n.hidden["water"], n.stock["water"]), (1, 6))
        ctx = n.context()
        self.assertEqual((ctx["stock.water"], ctx["stock_missing.water"], ctx["can_stock.water"]), (7, 41, True))

    def test_stored_stock_only_when_stopped(self):
        n = DriverNeeds(NeedsConfig(cruise_chance=100, cruise_every_seconds=60, consume_chance=100, auto_use=True, grid_storage=False))
        n.update(1000, 25, now=CLOCK[0])
        n.set_cabin(set(), "big_sleeper", "my_truck", "pete:579")
        n.level["thirst"] = 70
        t = 1000.0
        for _ in range(300):                         # cruising: no visible water, nothing for the road
            CLOCK[0] += 1
            t += 1 / 3
            n.update(int(t), 25, now=CLOCK[0], cruising=True)
        self.assertEqual(n.hidden["water"], n.hidden_cap["water"])
        stand(n, 40, int(t))                         # a stop: he reaches back for a bottle
        self.assertEqual(n.hidden["water"], n.hidden_cap["water"] - 1)

    def test_refuel_refills_storage_and_buys_one_for_the_road(self):
        rules = RuleSet.from_mapping(json.load(open("companion/rules.example.json", encoding="utf-8")))
        n = DriverNeeds(NeedsConfig(grid_storage=False))   # the counter model
        n.set_cabin(set(), "small_sleeper", "my_truck", "kw:t680")
        n.hidden["water"] = 0
        ctx = dict(n.context(), **{"game.time": 2000, "economy.percent": 100, "meal.minutes_since": 0})
        every = {o.rule_id: o for o in rules.evaluate("refuel", ctx)}
        out = {k: o for k, o in every.items() if o.transactions}
        self.assertIn("supply-water", out)                                    # stored water ran out: refill it
        self.assertEqual(every["carry-water"].status, "MATCHED_THEN")         # one at hand too (bought 70 % of the time)
        n.update(2000, 0, now=CLOCK[0], purchases={"supply-water": 2000})
        n.update(2001, 0, now=CLOCK[0], purchases={"supply-water": 2001})
        self.assertEqual(n.hidden["water"], n.hidden_cap["water"])


if __name__ == "__main__":
    unittest.main()
