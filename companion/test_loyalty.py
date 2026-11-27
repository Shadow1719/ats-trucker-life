"""0.48: fuel loyalty cards - points per gallon, shower credits that expire, the card pays the app's own charges."""
import tempfile
import unittest
from pathlib import Path

from companion.expense_store import ExpenseStore
from companion.loyalty import DAY, LITERS_PER_GALLON, Loyalty

STATIONS = [{"x": 0.0, "y": 0.0, "chain": "Gallon Oil"}, {"x": 5000.0, "y": 0.0, "chain": "independent"}]


class LoyaltyTests(unittest.TestCase):
    def test_chain_at_and_no_card_no_points(self):
        lo = Loyalty(STATIONS)
        self.assertEqual(lo.chain_at(40, 30), "Gallon Oil")
        self.assertIsNone(lo.chain_at(5000, 10))                   # independent: no program
        self.assertIsNone(lo.chain_at(600, 0))                     # not at a station
        self.assertEqual(lo.chain_at(250, 0, 300), "Gallon Oil")       # on the truck stop lot
        self.assertIsNone(lo.on_refuel(400, "Gallon Oil", 100))        # no card yet
        self.assertEqual(lo.chains(), ["Gallon Oil"])
        self.assertIsNone(lo.join("Buc-ee's"))                           # big rigs not allowed, like the real chain

    def test_points_and_showers(self):
        lo = Loyalty(STATIONS)
        lo.join("Gallon Oil", 0)
        ev = lo.on_refuel(120 * LITERS_PER_GALLON, "Gallon Oil", 1000)   # 120 gallons
        self.assertEqual(ev["points"], 120)
        self.assertEqual(ev["showers"], 2)                            # one per 50 gallons
        card = lo.cards["Gallon Oil"]
        self.assertAlmostEqual(card.toward_shower, 20, places=3)
        self.assertEqual(lo.cover("shower", 1500, "Gallon Oil", 2000), 1500)     # a credit pays the shower
        self.assertEqual(lo.cover("food", 900, "Gallon Oil", 2000), 120)         # 120 points = $1.20 of the meal
        self.assertEqual(lo.cover("food", 900, "Gallon Oil", 2000), 0)           # points used up
        self.assertEqual(lo.cover("fuel", 9000, "Gallon Oil", 2000), 0)          # fuel price never changes
        self.assertEqual(lo.cover("shower", 1500, "Gallon Oil", 1000 + 8 * DAY), 0)   # the last credit expired

    def test_store_cover_and_save(self):
        d = Path(tempfile.mkdtemp())
        store = ExpenseStore(d / "store.json")
        from companion.expense_engine import ExpenseCategory, ExpenseTransaction
        store.add(ExpenseTransaction("a", ExpenseCategory("shower"), 1500, 10, "Truck stop shower"))
        store.add(ExpenseTransaction("b", ExpenseCategory("food"), 900, 10, "Meal"))
        self.assertTrue(store.cover_loyalty("a", 1500, "Gallon Oil card"))
        self.assertTrue(store.cover_loyalty("b", 120, "Gallon Oil card"))
        pend = dict(store.pending())
        self.assertNotIn("a", pend)                                   # fully covered: never charged
        self.assertEqual(pend["b"]["amount_cents"], 780)
        lo = Loyalty(STATIONS)
        lo.join("Gallon Oil", 0)
        lo.on_refuel(60 * LITERS_PER_GALLON, "Gallon Oil", 0)
        lo.save(d / "loyalty.json")
        again = Loyalty.load(Path("missing.json"), d / "loyalty.json")
        self.assertEqual(int(again.cards["Gallon Oil"].points), 60)
        again.remove("Gallon Oil", 500)                               # removed: no card, stats kept
        again.save(d / "loyalty.json")
        third = Loyalty.load(Path("missing.json"), d / "loyalty.json")
        self.assertNotIn("Gallon Oil", third.cards)
        self.assertEqual(third.removed[0]["chain"], "Gallon Oil")
        self.assertEqual(int(third.removed[0]["gallons"]), 60)
        self.assertIsNone(third.on_refuel(100, "Gallon Oil", 600))    # no points without a card
        self.assertEqual(third.join("Gallon Oil", 700).points, 0)    # a new card starts from zero


class ProgramTests(unittest.TestCase):
    def test_chains_differ_and_tiers(self):
        from companion.loyalty import program, tier
        lo = Loyalty([])
        for c in ("Hearts", "GP", "Vortex"):
            lo.join(c, 0)
        self.assertEqual(lo.cover("food", 1000, "Hearts", 0), 100)          # 10% off food, no points yet
        lo.on_refuel(50 * LITERS_PER_GALLON, "Hearts", 0)
        self.assertEqual(lo.cards["Hearts"].showers, [])                     # Hearts: no showers
        ev = lo.on_refuel(80 * LITERS_PER_GALLON, "GP", 0)
        self.assertEqual(ev["points"], 160)                                  # GP: double points ...
        self.assertEqual(ev["showers"], 1)                                   # ... a shower per 75 gal
        self.assertEqual(lo.cover("food", 1000, "GP", 0), 80)                # ... worth half a cent each
        ev = lo.on_refuel(40 * LITERS_PER_GALLON, "Vortex", 0)
        self.assertEqual(ev["showers"], 1)                                   # Vortex: a shower per 40 gal
        self.assertEqual(lo.cards["Vortex"].showers[0], 14 * DAY)            # kept 14 days
        self.assertEqual(tier(0)[0], "bronze"); self.assertEqual(tier(800)[0], "silver"); self.assertEqual(tier(2500)[0], "gold")
        card = lo.cards["GP"]
        card.recent = [[DAY, 745.0]]                                         # 745 gal at GP in the last 30 days
        ev = lo.on_refuel(10 * LITERS_PER_GALLON, "GP", 2 * DAY)
        self.assertEqual(ev["tier_up"], "silver")
        self.assertEqual(tier(card.window_gallons(40 * DAY))[0], "bronze")    # stopped buying there: it slips back
        card.gallons = 50000                                                 # a big lifetime total does not count
        self.assertEqual(tier(card.window_gallons(40 * DAY))[0], "bronze")


if __name__ == "__main__":
    unittest.main()
