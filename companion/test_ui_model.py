import unittest

from companion.needs import DriverNeeds, NeedsConfig
from companion.ui_model import hm, need_state, supplies, verdict


def tacho(left=400, day=260, resting=False, rest=0, signed=None):
    return {"known": True, "drive_left": max(0, left), "drive_left_signed": left if signed is None else signed,
            "day": day, "day_max": 660, "resting": resting, "rest": rest, "day_rest_needed": 600}


def driver(**levels):
    n = DriverNeeds(NeedsConfig())
    n.level.update(levels)
    return n


class VerdictTests(unittest.TestCase):
    def test_no_game_is_idle(self):
        self.assertEqual(verdict(connected=False).key, "v5_wait")

    def test_all_fine_keeps_rolling_with_hours_left(self):
        v = verdict(connected=True, tacho=tacho(430), needs=driver())
        self.assertEqual((v.level, v.key, v.params["left"], v.more), ("ok", "v5_roll", "7:10", 0))

    def test_hours_beat_needs_and_the_rest_is_counted(self):
        n = driver(thirst=80, hunger=78)
        v = verdict(connected=True, tacho=tacho(-15), needs=n)
        self.assertEqual((v.level, v.key, v.params["over"]), ("bad", "v5_over", "0:15"))
        self.assertEqual(v.more, 2)

    def test_max_sleepy_says_rest_never_coffee(self):
        n = driver(fatigue=100)
        n.set_cabin({"coffee"})
        v = verdict(connected=True, tacho=tacho(300), needs=n)
        self.assertEqual(v.key, "v5_sleep_now")
        n.level["fatigue"] = 80
        self.assertEqual(verdict(connected=True, tacho=tacho(300), needs=n).key, "v5_tired_coffee")
        n.stock["coffee"] = 0
        self.assertEqual(verdict(connected=True, tacho=tacho(300), needs=n).key, "v5_tired")

    def test_red_beats_amber_whatever_the_order(self):
        n = driver(thirst=80)
        v = verdict(connected=True, tacho=tacho(20), needs=n)        # 20 min left: red, before the amber thirst
        self.assertEqual((v.key, v.level, v.more), ("v5_hours_out", "bad", 1))

    def test_thirst_advice_follows_what_is_in_reach(self):
        n = driver(thirst=80)
        n.set_cabin({"water"})
        v = verdict(connected=True, tacho=tacho(), needs=n)
        self.assertEqual((v.key, v.params["item"], v.params["n"]), ("v5_need_reach", "water", n.stock["water"]))
        n.stock["water"] = 0
        n.carry = {"water": 1}
        self.assertEqual(verdict(connected=True, tacho=tacho(), needs=n).params["n"], 1)       # the bag
        n.carry = {}
        n.hidden = {"water": 5}
        self.assertEqual(verdict(connected=True, tacho=tacho(), needs=n, moving=True).key, "v5_need_stored")
        self.assertEqual(verdict(connected=True, tacho=tacho(), needs=n, moving=False).key, "v5_need_reach")
        n.hidden = {}
        self.assertEqual(verdict(connected=True, tacho=tacho(), needs=n).key, "v5_need_buy")

    def test_highest_need_first(self):
        n = driver(thirst=76, hunger=90)
        v = verdict(connected=True, tacho=tacho(), needs=n)
        self.assertEqual((v.params["need"], v.more), ("hunger", 1))

    def test_plan_stop_resting_and_food(self):
        self.assertEqual(verdict(connected=True, tacho=tacho(75), needs=driver()).key, "v5_plan_stop")
        v = verdict(connected=True, tacho=tacho(0, resting=True, rest=240), needs=driver())
        self.assertEqual((v.key, v.params["left"]), ("v5_resting", "6:00"))
        self.assertEqual(verdict(connected=True, tacho=tacho(resting=True, rest=650), needs=driver()).key, "v5_rested")
        n = driver()
        n.food_pending = True
        self.assertEqual(verdict(connected=True, tacho=tacho(), needs=n).key, "v5_food_waiting")

    def test_condition_and_speeding_and_multiplayer(self):
        cond = {"issues": [{"cause": "stretch_missed", "level": "bad", "value": "+0:20"}]}
        self.assertEqual(verdict(connected=True, tacho=tacho(), needs=driver(), condition=cond).key, "v5_stretch_missed")
        self.assertEqual(verdict(connected=True, tacho=tacho(), needs=driver(), speeding=True).key, "v5_speeding")
        v = verdict(connected=True, multiplayer="TruckersMP", tacho=tacho(), needs=driver())
        self.assertEqual((v.key, v.params["mp"]), ("v5_mp", "TruckersMP"))

    def test_needs_off_are_ignored(self):
        n = driver(thirst=99)
        n.config.enabled = False
        self.assertEqual(verdict(connected=True, tacho=tacho(), needs=n).key, "v5_roll")


class HelperTests(unittest.TestCase):
    def test_timeline_clips_to_the_last_day(self):
        from companion.ui_model import timeline
        now = 3000.0
        iv = [[1000, 1500], [1500, 1700], [2400, 2700], [2900, 3000]]
        got = timeline(iv, now)
        self.assertEqual(got[0], (0.0, (1700 - 1560) / 1440))        # cut at now - 24 h
        self.assertEqual(got[-1], ((2900 - 1560) / 1440, 1.0))
        self.assertEqual(len(got), 3)
        self.assertEqual(timeline(iv, None), [])

    def test_hm_and_state(self):
        self.assertEqual((hm(430), hm(5), hm(-75), hm(None)), ("7:10", "0:05", "-1:15", "–"))
        self.assertEqual((need_state(40, 75), need_state(80, 75), need_state(97, 75)), ("ok", "warn", "bad"))

    def test_supplies_never_offers_a_meal_at_the_wheel(self):
        n = driver()
        n.set_cabin({"meal"})
        n.stock["meal"] = 3
        n.hidden = {"meal": 4}
        self.assertEqual(supplies(n, "hunger"), ("stored", "meal", 4))


if __name__ == "__main__":
    unittest.main()
