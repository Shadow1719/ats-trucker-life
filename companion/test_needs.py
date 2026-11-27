import tempfile
import unittest
from pathlib import Path

from companion.needs import CruiseDetector, DriverNeeds, NeedsConfig


CLOCK = [0.0]


def run(n, start, minutes, speed, real_per_minute=3.0, **kw):
    """Advance ``minutes`` game minutes; real time runs 3 s per game minute while driving
    (ATS 1.60) and, by default, 19 s per game minute while standing."""
    if speed == 0 and real_per_minute == 3.0:
        real_per_minute = 19.0
    t = start
    out = []
    for _ in range(minutes):
        t += 1
        steps = max(1, int(real_per_minute))
        for k in range(steps):           # one update per real second, as the app does
            CLOCK[0] += real_per_minute / steps
            out += n.update(t if k == steps - 1 else t - 1 + 1e-9 * 0, speed, now=CLOCK[0], **kw)
    return t, out


class NeedsTests(unittest.TestCase):
    def test_driving_raises_fatigue_and_stretch_standing_still_relieves_stretch(self):
        n = DriverNeeds(NeedsConfig(stretch_full=100, fatigue_full=200, stretch_delay_seconds=30, stretch_seconds=60,
                                     light_stretch=False))
        n.update(1000, 20)
        t, crossed = run(n, 1000, 80, 20)
        self.assertAlmostEqual(n.level["stretch"], 80)
        self.assertAlmostEqual(n.level["fatigue"], 40)
        self.assertEqual(crossed, ["stretch"])            # warned once at 75 %
        t, _ = run(n, t, 1, 0, real_per_minute=30)        # first 30 real seconds: not yet
        self.assertAlmostEqual(n.level["stretch"], 80, delta=1)
        t, _ = run(n, t, 1, 0, real_per_minute=30)        # 30 s of stretching: 50 points off
        self.assertAlmostEqual(n.level["stretch"], 30, delta=2)
        t, _ = run(n, t, 2, 0, real_per_minute=19)
        self.assertEqual(n.level["stretch"], 0)
        self.assertAlmostEqual(n.level["fatigue"], 40)    # standing still does not rest you

    def test_food_is_eaten_only_at_a_stop_after_buying(self):
        n = DriverNeeds(NeedsConfig(hunger_full=100, eat_seconds=60))
        n.update(1000, 20)
        t, _ = run(n, 1000, 60, 20)
        self.assertAlmostEqual(n.level["hunger"], 60)
        CLOCK[0] += 1
        n.update(t + 1, 20, purchases={"refuel-meal": t}, now=CLOCK[0])  # charged at the gas station, then driving on
        t += 1
        self.assertTrue(n.food_pending)
        t, _ = run(n, t, 30, 20)
        self.assertGreater(n.level["hunger"], 60)          # still driving: not eaten yet
        t, _ = run(n, t, 2, 0, real_per_minute=19)
        self.assertTrue(n.food_pending)                    # 38 real seconds: not yet
        t, _ = run(n, t, 2, 0, real_per_minute=19)
        self.assertLess(n.level["hunger"], 2)              # eaten (it starts rising again right away)
        self.assertFalse(n.food_pending)

    def test_without_stock_a_purchase_relieves_at_once(self):
        n = DriverNeeds(NeedsConfig(thirst_full=100, fatigue_full=100, coffee_relief=30, stock_enabled=False))
        n.update(1000, 20)
        t, _ = run(n, 1000, 50, 20)
        n.update(t + 1, 0, purchases={"supply-water": t, "supply-coffee": t})
        self.assertEqual(n.level["thirst"], 0)
        self.assertAlmostEqual(n.level["fatigue"], 50 - 30)               # standing still: no extra fatigue
        self.assertEqual(n.context()["need.thirst"], 0)

    def test_old_purchase_from_a_previous_run_is_ignored_and_daily_rest_resets_fatigue(self):
        n = DriverNeeds(NeedsConfig(thirst_full=100))
        n.update(5000, 0)
        t, _ = run(n, 5000, 40, 0)
        n.update(t + 1, 0, purchases={"supply-water": 100})
        self.assertGreater(n.level["thirst"], 39)
        n.level["fatigue"] = 90
        n.update(t + 2, 0, day_reset=True)
        self.assertEqual(n.level["fatigue"], 0)

    def test_reload_or_pause_does_not_jump_and_state_survives_restart(self):
        n = DriverNeeds()
        n.update(1000, 20)
        n.update(1010, 20)
        before = dict(n.level)
        n.update(500, 20)                                   # older save loaded
        n.update(9000, 20)                                  # long skip
        n.update(9001, 20, paused=True)
        self.assertEqual(n.level, before)
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "needs.json"
            n.config.warn_at = 60
            n.save(p)
            again = DriverNeeds.load(p)
            self.assertEqual((again.level, again.config.warn_at), (n.level, 60))


class CruiseAndCarryTests(unittest.TestCase):
    def test_cruise_detector(self):
        c = CruiseDetector()
        self.assertFalse(any(c.feed(t, 25.0) for t in range(40)))          # 90 km/h, not long enough yet
        self.assertTrue(c.feed(50, 25.5))                                   # steady for 45 s
        self.assertFalse(c.feed(51, 25.0, brake=0.5))                      # braking ends it
        self.assertFalse(c.feed(60, 25.0))
        c2 = CruiseDetector()
        for t in range(60):                                                 # speeding up and down: no cruise
            self.assertFalse(c2.feed(t, 18.0 + (t % 20)))
        c3 = CruiseDetector()
        for t in range(60):                                                 # cruise control on: speed may vary
            ok = c3.feed(t, 18.0 + (t % 6), cruise_ms=22.0)
        self.assertTrue(ok)
        self.assertFalse(CruiseDetector().feed(0, 25.0, paused=True))
        c4 = CruiseDetector()
        self.assertFalse(any(c4.feed(t, 12.0) for t in range(100)))        # 43 km/h in town: never

    def _cruise(self, n, seconds, cruising=True, t0=1000.0, stretches=None):
        t = t0
        for _ in range(seconds):
            CLOCK[0] += 1
            t += 1 / 3
            n.update(int(t), 25, now=CLOCK[0], cruising=cruising)
            if n.stretched and stretches is not None:
                stretches.append(n.stretched)
        return t

    def test_cruising_uses_what_the_driver_has_and_stretches_a_bit(self):
        n = DriverNeeds(NeedsConfig(cruise_chance=100, cruise_every_seconds=60, consume_at=40,
                                    cruise_thr_min=40, cruise_thr_max=40))
        n.update(1000, 25, now=CLOCK[0])
        n.level.update(thirst=70, stretch=80, hunger=10, fatigue=10)
        n.carry = {"water": 1}
        stretches = []
        self._cruise(n, 360, stretches=stretches)
        self.assertEqual(n.carry.get("water"), 0)           # the bottle was drunk on the road
        self.assertLess(n.level["thirst"], 40)
        self.assertTrue(stretches)                           # stretched in the seat, 10-15 % each time
        self.assertTrue(all(15 <= v <= 25 for v in stretches), stretches)
        self.assertGreater(n.level["stretch"], 20)           # never a full stretch while driving (0.55.3: bigger, more often)
        m = DriverNeeds(NeedsConfig(cruise_chance=100, cruise_every_seconds=60))
        m.update(1000, 25, now=CLOCK[0])
        m.level.update(thirst=60, stretch=80)                # under 90 % for the whole run (0.65.4: above it he drinks anyway)
        m.carry = {"water": 1}
        self._cruise(m, 300, cruising=False)                 # not cruising: nothing happens
        self.assertEqual((m.carry["water"], round(m.level["stretch"]) >= 80), (1, True))

    def test_road_threshold_is_personal_and_rolled_again_after_use(self):
        # 0.55.13: on the road each need waits for its own threshold (50-100 %), a new one after every use
        n = DriverNeeds(NeedsConfig(cruise_chance=100, cruise_every_seconds=60, thirst_full=100000))
        n.rng.seed(7)
        n.update(1000, 25, now=CLOCK[0])
        thr = n._road_thr("thirst")
        self.assertTrue(50 <= thr <= 100)
        self.assertEqual(n._road_thr("thirst"), thr)          # kept until used
        n.level.update(thirst=thr - 1, stretch=0, hunger=0, fatigue=0)
        n.carry = {"water": 1}
        self._cruise(n, 61, t0=1000.0)
        self.assertEqual(n.carry["water"], 1)                 # just below his threshold: not yet
        n.level["thirst"] = thr + 0.5
        n.cruise_real = 59.0
        self._cruise(n, 2, t0=1021.0)
        self.assertEqual(n.carry["water"], 0)                 # above it: drunk
        self.assertNotIn("thirst", n.cruise_thr)              # and next time another threshold
        seen = set()
        for _ in range(40):
            n.cruise_thr.pop("thirst", None)
            seen.add(round(n._road_thr("thirst")))
        self.assertTrue(all(50 <= v <= 100 for v in seen) and len(seen) > 10, seen)
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "needs.json"
            n.save(p)
            self.assertEqual(DriverNeeds.load(p).cruise_thr, n.cruise_thr)

    def test_cruise_detector_tells_why(self):
        c = CruiseDetector()
        c.feed(0, 10.0)
        self.assertTrue(c.state.startswith("off: slow"), c.state)
        c.feed(1, 25.0)
        self.assertTrue(c.state.startswith("settling: steady 90 km/h"), c.state)
        c.feed(50, 25.0)
        self.assertTrue(c.state.startswith("on: steady"), c.state)
        c.feed(51, 25.0, brake=0.5)
        self.assertEqual(c.state, "off: braking")
        c.feed(52, 25.0, cruise_ms=25.0)
        self.assertIn("cruise control", c.state)
        c.feed(53, 25.0, paused=True)
        self.assertEqual(c.state, "paused")

    def test_carry_is_bought_at_refuel_only_when_missing_and_used_at_stops(self):
        from companion.expense_rules import RuleSet
        import json
        rules = RuleSet.from_mapping(json.load(open("companion/rules.example.json", encoding="utf-8")))
        n = DriverNeeds(NeedsConfig(consume_chance=100, auto_use=True))
        n.update(1000, 0, now=CLOCK[0])

        def bought(ctx):                                      # the extras are random: any of 40 stops
            out = set()
            for t in range(1000, 1040):
                c = dict(ctx, **{"game.time": t, "economy.percent": 100, "meal.minutes_since": 0})
                out |= {o.rule_id for o in rules.evaluate("refuel", c) if o.transactions and o.rule_id.startswith(("carry", "need"))}
            return out
        self.assertEqual(bought(n.context()), {"carry-water", "carry-coffee", "carry-snacks"})
        n.update(1001, 0, now=CLOCK[0], purchases={"carry-water": 1001, "carry-coffee": 1001, "carry-snacks": 1001})
        self.assertEqual(n.carry, {"water": 1, "coffee": 1, "snacks": 1})
        self.assertEqual(bought(n.context()), set())          # already has one of each: buys nothing
        ctx = dict(n.context(), **{"need.thirst": 80})
        self.assertNotIn("need-water", bought(ctx))           # thirsty, but has water: no extra drink
        n.level["thirst"] = 60
        for _ in range(40):                                   # a stop: drinks the carried water
            CLOCK[0] += 1
            n.update(1001, 0, now=CLOCK[0])
        self.assertEqual(n.carry["water"], 0)
        self.assertEqual(bought(n.context()), {"carry-water"})
        n.config.carry_enabled = False
        self.assertNotIn("carry.water", n.context())
        ctx = dict(n.context(), **{"need.thirst": 80})
        self.assertIn("need-water", bought(ctx))               # carry off: need-* rules work as before
        n.reset()                                              # a new quick job: the driver keeps his bag
        self.assertEqual(n.carry, {"water": 0, "snacks": 1, "coffee": 1})


class ShortStopAndFoodTests(unittest.TestCase):
    def _stand(self, n, seconds, t=1000):
        for _ in range(seconds):
            CLOCK[0] += 1
            n.update(t, 0, now=CLOCK[0])
            yield n

    def test_red_light_quick_stretch_once_per_stop(self):
        n = DriverNeeds(NeedsConfig(light_chance=100, light_seconds=8))
        n.update(1000, 20, now=CLOCK[0])
        n.level["stretch"] = 60
        acts = []
        for x in self._stand(n, 20):                 # a 20 s red light: under the 30 s stop stretching
            acts += x.actions
        self.assertEqual([a for a in acts if not a.startswith("relief_")], ["act_stretch"])
        self.assertTrue(35 <= n.level["stretch"] <= 45, n.level["stretch"])
        n.update(1000, 20, now=CLOCK[0])            # drive off, next light
        n.config.light_chance = 0
        list(self._stand(n, 20))
        self.assertTrue(35 <= n.level["stretch"] <= 45)
        n2 = DriverNeeds(NeedsConfig(light_stretch=False))
        n2.update(1000, 20, now=CLOCK[0]); n2.level["stretch"] = 60
        list(self._stand(n2, 20))
        self.assertEqual(n2.level["stretch"], 60)

    def test_long_stop_cue_when_stretching_starts(self):
        n = DriverNeeds(NeedsConfig(light_chance=0))
        n.update(1000, 20, now=CLOCK[0]); n.level["stretch"] = 60
        acts = [a for x in self._stand(n, 40) for a in x.actions if not a.startswith("relief_")]
        self.assertEqual([a for a in acts if not a.startswith("relief_")], ["act_stretch"])

    def test_meal_food_and_snack_relieve_differently(self):
        for rule, lo, hi, sound in (("refuel-meal", 100, 100, "act_meal"), ("need-food", 50, 60, "act_food"),
                                    ("supply-snacks", 20, 30, "act_snack")):
            n = DriverNeeds(NeedsConfig(stock_enabled=False))
            n.update(1000, 20, now=CLOCK[0])
            n.level["hunger"] = 100
            n.update(1001, 0, now=CLOCK[0], purchases={rule: 1001})
            self.assertTrue(n.food_pending)
            acts = [a for x in self._stand(n, 70, 1001) for a in x.actions if not a.startswith("relief_")]
            self.assertIn(sound, acts)
            self.assertTrue(100 - hi - 0.01 <= n.level["hunger"] <= 100 - lo + 0.01, (rule, n.level["hunger"]))

    def test_bigger_food_wins_and_state_survives_restart(self):
        n = DriverNeeds(NeedsConfig(stock_enabled=False))
        n.update(1000, 20, now=CLOCK[0])
        n.update(1001, 20, now=CLOCK[0], purchases={"need-food": 1001})
        n.update(1002, 20, now=CLOCK[0], purchases={"refuel-meal": 1002})
        n.update(1003, 20, now=CLOCK[0], purchases={"supply-snacks": 1003})
        self.assertEqual(n.food_kind, "meal")
        with tempfile.TemporaryDirectory() as td:
            n.save(Path(td) / "n.json")
            self.assertEqual(DriverNeeds.load(Path(td) / "n.json").food_kind, "meal")

    def test_cab_and_cruise_actions_have_cues(self):
        n = DriverNeeds(NeedsConfig(consume_chance=100, auto_use=True))
        n.set_cabin({"water"})
        n.update(1000, 20, now=CLOCK[0]); n.level["thirst"] = 70
        acts = [a for x in self._stand(n, 35) for a in x.actions if not a.startswith("relief_")]
        self.assertIn("act_water", acts)


class StopRetryTests(unittest.TestCase):
    def test_dying_of_thirst_drinks_and_long_stop_retries(self):
        n = DriverNeeds(NeedsConfig(consume_chance=0, retry_seconds=90, auto_use=True))
        n.update(1000, 20, now=CLOCK[0])
        n.carry = {"water": 1}
        n.level["thirst"] = 95
        for _ in range(40):
            CLOCK[0] += 1
            n.update(1000, 0, now=CLOCK[0])
        self.assertEqual(n.carry["water"], 0)               # at 90 %+ he always drinks
        m = DriverNeeds(NeedsConfig(consume_chance=0, retry_seconds=90, auto_use=True))
        m.update(1000, 20, now=CLOCK[0])
        m.carry = {"water": 1}
        m.level["thirst"] = 60
        for _ in range(40):                                  # first try at 30 s fails (chance 0)
            CLOCK[0] += 1
            m.update(1000, 0, now=CLOCK[0])
        m.config.consume_chance = 100
        for _ in range(60):                                  # 70 s into the stop: not yet
            CLOCK[0] += 1
            m.update(1000, 0, now=CLOCK[0])
        self.assertEqual(m.carry["water"], 1)
        for _ in range(40):                                  # 120 s: second try
            CLOCK[0] += 1
            m.update(1000, 0, now=CLOCK[0])
        self.assertEqual(m.carry["water"], 0)

    def test_quick_stretch_cooldown(self):
        n = DriverNeeds(NeedsConfig(light_chance=100, light_seconds=8, stretch_cooldown=300))
        n.update(1000, 20, now=CLOCK[0])
        n.level["stretch"] = 80
        stretches = 0
        for _ in range(5):                                   # five red lights, 20 s each, 30 s apart
            for _ in range(20):
                CLOCK[0] += 1
                n.update(1000, 0, now=CLOCK[0])
                stretches += bool(n.stretched)
            CLOCK[0] += 30
            n.update(1000, 20, now=CLOCK[0])
        self.assertEqual(stretches, 1)


class LongStopTests(unittest.TestCase):
    """0.55.13: sleep / an hour-long stop - eat and drink from the stored stock, pack the bag from it; after waking
    no 3 meals in 35 s and no thirst at 100 % (playtest bug)."""

    MEALS = ("act_meal", "act_food", "act_snack")

    def _driver(self, **kw):
        kw.setdefault("grid_storage", False)          # the counter model (0.73.49: the grids have tests of their own)
        n = DriverNeeds(NeedsConfig(consume_chance=100, **kw))
        n.set_cabin({"water", "snacks", "coffee"}, "big_sleeper", "assigned_vehicles", "volvo.vnl:s860")
        n.rng.seed(3)
        CLOCK[0] += 10
        n.update(5000, 20, now=CLOCK[0])
        return n

    def _sleep(self, n, minutes=540, t=5000.0, park_seconds=40, after_seconds=35, purchases_at=5):
        """Park, then the clock jumps ``minutes`` (sleep), then ``after_seconds`` real seconds awake.
        ``purchases_at``: real second after waking when the shop-after-sleep charge arrives (refuel-meal)."""
        meals, crossed = [], []
        for _ in range(park_seconds):                      # parking: ~1 game minute per 19 real s
            CLOCK[0] += 1
            t += 1 / 19
            crossed += n.update(t, 0, now=CLOCK[0])
            meals += [a for a in n.actions if a in self.MEALS]
        meals.clear()                                     # what happened before the sleep does not count
        CLOCK[0] += 1
        t += minutes
        crossed += n.update(t, 0, now=CLOCK[0])            # the sleep: one big jump
        meals += [a for a in n.actions if a in self.MEALS]
        woke = t
        for k in range(after_seconds):
            CLOCK[0] += 1
            t += 1 / 19
            buy = {"refuel-meal": woke} if k == purchases_at else None
            crossed += n.update(t, 0, now=CLOCK[0], purchases=buy)
            meals += [a for a in n.actions if a in self.MEALS]
        return t, meals, crossed

    def test_after_sleep_one_meal_and_no_thirst_at_100(self):
        n = self._driver()
        n.level.update(thirst=30, hunger=40, fatigue=90)
        _, meals, _ = self._sleep(n)
        self.assertLessEqual(len(meals), 1, meals)        # was 3 meals in 35 s
        self.assertLess(n.level["thirst"], 50)
        self.assertNotIn("thirst", n.penalty_due)
        self.assertFalse(n.maxed_now)
        self.assertTrue(n.food_pending)                   # the meal bought after sleeping waits for later

    def test_sleep_grows_needs_slower_but_still_grows(self):
        n = self._driver(stock_enabled=False, carry_enabled=False)
        n.level.update(thirst=10, hunger=10)
        self._sleep(n, minutes=540, after_seconds=0)
        thirst = 10 + 0.40 * 100 * 540 / 470                # 40 % of the awake growth
        self.assertAlmostEqual(n.level["thirst"], thirst, delta=1.5)
        self.assertLess(n.level["thirst"], 99)            # was 100 % at once
        self.assertNotIn("thirst", n.penalty_due)

    def test_eats_from_stored_stock_first_and_packs_the_bag_from_it(self):
        n = self._driver()
        n.level.update(thirst=30, hunger=40)
        n.carry = {}
        hidden, visible = dict(n.hidden), dict(n.stock)
        self._sleep(n, park_seconds=5, after_seconds=0)   # straight to bed: nothing eaten before
        self.assertEqual(n.hidden["meal"], hidden["meal"] - 1)          # breakfast from the fridge
        self.assertEqual(n.hidden["water"], hidden["water"] - 2)        # a drink + one for the bag
        self.assertEqual(n.stock, visible)                               # the visible stock is not touched
        self.assertEqual(n.carry, {"water": 1, "snacks": 1, "coffee": 1})
        self.assertEqual(n.hidden["snacks"], hidden["snacks"] - 1)
        self.assertEqual(n.hidden["coffee"], hidden["coffee"] - 1)
        self.assertEqual(sorted(n.packed), ["coffee", "snacks", "water"])

    def test_bag_with_something_in_it_is_topped_up_only_sometimes(self):
        filled = 0
        for seed in range(200):
            n = self._driver(stock_enabled=True)
            n.rng.seed(seed)
            n.level.update(thirst=0, hunger=0, fatigue=0)
            n.carry = {"water": 1}
            self._sleep(n, minutes=90, park_seconds=1, after_seconds=0)
            self.assertEqual(n.carry.get("water"), 1)
            filled += bool(n.carry.get("snacks"))
        self.assertTrue(10 <= filled <= 55, filled)       # ~15 % of 200

    def test_once_per_stop_and_again_after_driving(self):
        n = self._driver()
        n.carry = {}
        t, _, _ = self._sleep(n, after_seconds=0)
        n.carry = {}
        CLOCK[0] += 1
        n.update(t + 120, 0, now=CLOCK[0])                # still the same stop
        self.assertEqual(n.carry, {})
        for _ in range(5):
            CLOCK[0] += 1
            t += 1
            n.update(t, 20, now=CLOCK[0])                 # drove away
        self._sleep(n, t=t, after_seconds=0)
        self.assertEqual(n.carry, {"water": 1, "snacks": 1, "coffee": 1})

    def test_short_stop_is_not_a_long_stop(self):
        n = self._driver()
        n.carry = {}
        self._sleep(n, minutes=20, park_seconds=40, after_seconds=0)
        self.assertEqual(n.carry, {})


if __name__ == "__main__":
    unittest.main()


class StockTests(unittest.TestCase):
    def setUp(self):
        self.n = DriverNeeds(NeedsConfig(thirst_full=100, hunger_full=100, stop_seconds=30, consume_at=40,
                                         consume_chance=100, capacity={"water": 2, "soda": 6, "snacks": 4, "coffee": 3}))
        self.n.set_cabin({"water", "snacks", "pet"})
        self.n.update(1000, 20)

    def test_stop_uses_cab_stock_free_one_unit_per_need_per_stop(self):
        n = self.n
        n.config.auto_use = True
        t, _ = run(n, 1000, 50, 20)                       # thirst 50, hunger 50
        self.assertEqual(n.stock, {"water": 2, "snacks": 4})
        t, _ = run(n, t, 2, 0)                            # a ~40 s real stop
        self.assertEqual(n.stock, {"water": 1, "snacks": 3})
        self.assertLess(n.level["thirst"], 10)
        self.assertLess(n.level["hunger"], 5)                           # 0.55.8: a snack takes 50 % off
        t, _ = run(n, t, 30, 0)                           # same stop: no second bottle
        self.assertEqual(n.stock["water"], 1)
        ctx = n.context()
        self.assertEqual((ctx["stock.water"], ctx["stock_missing.water"], ctx["stock.coffee"], ctx["stock.drinks"]), (1, 1, 0, 1))

    def test_below_threshold_nothing_is_used_and_refill_only_by_purchase(self):
        n = self.n
        t, _ = run(n, 1000, 20, 20)
        t, _ = run(n, t, 10, 0)
        self.assertEqual(n.stock["water"], 2)             # not thirsty enough
        n.stock["water"] = 0
        n.update(t + 1, 0, purchases={"supply-water": t})
        self.assertEqual(n.stock["water"], 2)             # gas station refilled the cab
        self.assertEqual(n.context()["stock_missing.water"], 0)

    def test_item_removed_from_cab_means_no_stock(self):
        self.n.set_cabin({"snacks"})
        self.assertEqual(self.n.context()["stock.water"], 0)
        self.assertNotIn("water", self.n.stock_text())


class MaximumTests(unittest.TestCase):
    def test_at_100_penalty_is_due_until_paid_and_complaint_repeats(self):
        n = DriverNeeds(NeedsConfig(stretch_full=50, nag_seconds=120))
        n.update(1000, 20, now=0)
        maxed, nags = [], []
        for i in range(1, 400):                         # 400 real seconds of driving, 2 game min per tick
            n.update(1000 + i * 2, 20, now=i)
            maxed += n.maxed_now
            nags += n.nags
        self.assertEqual(maxed[0], "stretch")              # first to the maximum (50 game min of driving)
        self.assertEqual(len(maxed), len(set(maxed)))      # each need reported once when it gets there
        self.assertEqual(nags.count("stretch"), 3)      # complained again every 120 s
        self.assertTrue(n.context()["penalty.stretch"])
        n.update(2000, 0, purchases={"penalty-stretch": 1990}, now=401)
        self.assertFalse(n.context()["penalty.stretch"])

    def test_penalties_off_means_no_penalty_context(self):
        n = DriverNeeds(NeedsConfig(penalties=False))
        n.level["hunger"] = 100
        n.update(1000, 0, now=0)
        n.update(1001, 0, now=1)
        self.assertNotIn("penalty.hunger", n.context())


class QuickJobResetTests(unittest.TestCase):
    def test_reset_clears_needs_keeps_settings(self):
        n = DriverNeeds(NeedsConfig(warn_at=60))
        n.level.update(fatigue=50, thirst=80, hunger=90, stretch=40)
        n.food_pending = True
        n.penalty_due.add("hunger")
        n.set_cabin({"water"})
        n.stock["water"] = 1
        n.reset()
        self.assertEqual(set(n.level.values()), {0.0})
        self.assertEqual((n.food_pending, n.penalty_due, n.stock, n.config.warn_at), (False, set(), {}, 60))
        n.set_cabin({"water"})
        self.assertEqual(n.stock["water"], 6)                 # the new truck's cab starts full

    def test_only_changed_settings_are_saved(self):
        import json
        n = DriverNeeds(NeedsConfig(warn_at=60))
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "needs.json"
            n.save(p)
            self.assertEqual(json.loads(p.read_text())["config_changed"], {"warn_at": 60})
            old = {"config": {"fatigue_full": 660, "thirst_full": 300}}   # 0.17 file: 660 was the default
            p.write_text(json.dumps(old))
            c = DriverNeeds.load(p).config
            self.assertEqual((c.fatigue_full, c.thirst_full), (990, 300))


class FoodLogicTests(unittest.TestCase):
    """0.55.8: meals only when stopped (fridge), soda wakes you up, storage by cab, eating at the store key."""

    def test_storage_meals_and_soda(self):
        from companion.needs import DriverNeeds, NeedsConfig
        n = DriverNeeds(NeedsConfig(grid_storage=False))
        n.set_cabin({"water", "soda", "snacks"}, "big_sleeper", "assigned_vehicles", "volvo.vnl2018:s860")
        self.assertEqual(n.hidden_cap, {"water": 42, "soda": 8, "meal": 28, "snacks": 42, "coffee": 10})
        self.assertEqual(n.hidden["meal"], 28)
        n.level.update(hunger=80, fatigue=40, stretch=40)
        n._consume("meal", stopped=True)                                  # noqa: SLF001
        self.assertEqual((n.level["hunger"], n.hidden["meal"]), (0.0, 27))
        n.level["thirst"] = 70
        n._consume("soda")                                                # noqa: SLF001
        self.assertEqual((n.level["fatigue"], n.level["stretch"]), (25.0, 30.0))
        d = DriverNeeds(NeedsConfig())
        d.set_cabin(set(), "daycab", "quick_job")
        self.assertEqual(d.hidden_cap, {})                                # not your truck: no storage

    def test_eat_at_the_store(self):
        from companion.needs import DriverNeeds, NeedsConfig
        n = DriverNeeds(NeedsConfig(shop_eat_chance=100))
        n.level.update(hunger=60, thirst=50, fatigue=10)
        self.assertEqual(n.eat_at_stop(), ["food", "water"])
        self.assertEqual((n.level["hunger"], n.level["thirst"]), (0.0, 0.0))
        self.assertEqual(DriverNeeds(NeedsConfig(shop_eat_chance=0)).eat_at_stop(), [])


class UrgentDrinkTests(unittest.TestCase):
    """0.65.4: thirst at 100 % with water in reach and no drink, because the road never counted as cruising."""

    def test_drinks_above_90_without_cruise(self):
        import random
        n = DriverNeeds(NeedsConfig())
        n.rng = random.Random(3)
        n.have = {"water"}                       # the cab has a water holder
        n.stock["water"] = 6
        n.level["thirst"] = 95
        t, gt = 0.0, 1000.0
        n.update(gt, 20, now=t)
        for _ in range(200):
            t += 1
            gt += 0.33
            n.update(gt, 20, now=t, cruising=False)
            if "water" in n.consumed:
                break
        self.assertLess(t, 120)
        self.assertEqual(n.stock["water"], 5)

    def test_no_meal_while_driving(self):
        import random
        n = DriverNeeds(NeedsConfig())
        n.rng = random.Random(1)
        n.have = {"meal"}
        n.stock["meal"] = 3
        n.level["hunger"] = 99
        t, gt = 0.0, 1000.0
        for _ in range(300):
            t += 1
            gt += 0.33
            n.update(gt, 20, now=t, cruising=False)
            self.assertNotIn("meal", n.consumed)
