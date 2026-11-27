"""0.39: driver condition (bad sleep, stretch breaks)."""
import random
import unittest

from companion.condition import Condition, ConditionConfig


def drive(c, t0, gt0, minutes, step_real=3.0, speed=20.0, brake=False):
    """Simulate driving: 1 game minute per ``step_real`` real seconds. Returns events and the end times."""
    ev, t, gt = [], t0, gt0
    for _ in range(int(minutes)):
        t += step_real; gt += 1
        ev += c.tick(t, gt, speed, brake)
    return ev, t, gt


def stop(c, t, gt, seconds, brake=True):
    ev = []
    for _ in range(int(seconds)):
        t += 1; gt += 1 / 19
        ev += c.tick(t, gt, 0.0, brake)
    return ev, t, gt


class ConditionTests(unittest.TestCase):
    def test_sleep_quality_and_stacking(self):
        c = Condition(rng=random.Random(1))
        c.on_sleep("daycab")
        self.assertEqual(c.penalty, 50)
        c.on_sleep("daycab")
        self.assertEqual(c.penalty, 70)
        c.on_sleep("daycab"); c.on_sleep("daycab")
        self.assertEqual(c.penalty, 80)                          # cap
        c.on_sleep("big_sleeper")
        self.assertEqual((c.penalty, c.bad_nights), (0, 0))      # one good night clears everything
        c.on_sleep("unknown")
        self.assertEqual(c.penalty, 0)                           # no evidence: no penalty
        c.on_sleep("daycab", where="motel")
        self.assertEqual(c.penalty, 0)                           # paid a room

    def test_wake_line_when_rolling(self):
        c = Condition(rng=random.Random(1))
        c.on_sleep("daycab")
        ev, _, _ = stop(c, 0.0, 600.0, 5, brake=True)
        self.assertNotIn("wake_bad_sleep", ev)
        ev, _, _ = drive(c, 10.0, 601.0, 2)
        self.assertEqual(ev.count("wake_bad_sleep"), 1)
        c.on_sleep("small_sleeper")
        ev, _, _ = drive(c, 100.0, 2000.0, 2)
        self.assertIn("wake_good_sleep", ev)

    def test_break_due_done_and_missed(self):
        c = Condition(rng=random.Random(2))
        c.on_sleep("daycab")                                     # -50 %: a break every 120 game minutes
        self.assertEqual(c.interval(), 120)
        ev, t, gt = drive(c, 0.0, 600.0, 110)
        self.assertIn("stretch_break_due", ev)
        self.assertNotIn("missed", ev)
        ev, t, gt = stop(c, t, gt, 60)                           # 60 s: not enough
        self.assertNotIn("stretch_break_done", ev)
        ev, t, gt = stop(c, t, gt, 40)                           # 100 s in total
        self.assertIn("stretch_break_done", ev)
        self.assertEqual(c.driven, 0)
        ev, t, gt = drive(c, t, gt, 160)                         # 120 + 30 grace passed
        self.assertEqual(ev.count("missed"), 1)
        self.assertTrue(c.severe)
        st = c.status()
        self.assertEqual(st["title"], "BAD SLEEP -50%")
        self.assertEqual({i["zone"] for i in st["issues"]}, {"back", "legs"})
        self.assertTrue(all(i["level"] == "bad" for i in st["issues"]))

    def test_higher_penalty_shorter_interval_and_complaints(self):
        c = Condition(rng=random.Random(3))
        for _ in range(3):
            c.on_sleep("daycab")
        self.assertEqual(c.interval(), 90)
        ev, _, _ = drive(c, 0.0, 600.0, 85, step_real=30)        # about 42 real minutes
        self.assertTrue(any(e.startswith("pain_") for e in ev))

    def test_rested_driver_is_quiet(self):
        c = Condition(rng=random.Random(4))
        c.on_sleep("big_sleeper")
        ev, _, _ = drive(c, 0.0, 600.0, 400, step_real=30)
        self.assertEqual([e for e in ev if e != "wake_good_sleep"], [])
        self.assertEqual(c.status(), {"title": None, "level": "ok", "issues": []})

    def test_switch_and_persistence(self):
        c = Condition(ConditionConfig(enabled=False))
        c.on_sleep("daycab")
        self.assertEqual(drive(c, 0.0, 600.0, 200)[0], [])
        d = Condition(); d.load(c.to_dict())
        self.assertEqual(d.penalty, 50)
        cfg = ConditionConfig.from_dict({"break_every": 150, "nonsense": 1})
        self.assertEqual(cfg.break_every, 150)


if __name__ == "__main__":
    unittest.main()
