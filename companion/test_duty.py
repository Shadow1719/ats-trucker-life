"""0.57: duty status (off / sleeper / on / driving / yard / PC / pre-trip) and the tachograph rest rule."""
import random
import unittest

from companion.duty import Duty, DutyConfig, defect_found
from companion.tachograph import Tachograph


def run(duty, t0, t1, speed, job=False, now0=0.0):
    ev = []
    for i, t in enumerate(range(t0, t1)):
        ev += duty.update(t, speed, job, now=now0 + i)
    return ev


class DutyTests(unittest.TestCase):
    def test_moving_is_driving_stopped_is_the_chosen_status(self):
        d = Duty()
        d.update(100, 0)
        run(d, 101, 110, 20)
        d.set("on")
        run(d, 110, 120, 0)
        self.assertEqual([e[2] for e in d.log], ["driving", "on"])
        self.assertEqual(d.status_now(20, False), "driving")

    def test_yard_ends_above_the_limit_after_the_grace(self):
        d = Duty(config=DutyConfig(yard_kmh=20, yard_grace_s=5))
        d.update(100, 0)
        self.assertIsNone(d.set("yard"))
        run(d, 101, 110, 4.0)                                  # 14 km/h: still a yard move
        self.assertEqual(d.manual, "yard")
        ev = run(d, 110, 113, 9.0, now0=100)                  # 32 km/h for 3 s: not yet
        self.assertEqual(ev, [])
        ev = run(d, 113, 120, 9.0, now0=103)
        self.assertEqual(ev, [("yard_end", 32)])
        self.assertEqual(d.manual, "on")
        self.assertEqual(d.log[-1][2], "driving")
        self.assertIn("yard", [e[2] for e in d.log])

    def test_pc_only_without_a_job(self):
        d = Duty()
        self.assertEqual(d.set("pc", job_on=True), "duty_pc_job")
        self.assertIsNone(d.set("pc"))
        d.update(100, 0)
        run(d, 101, 105, 15)
        self.assertEqual(d.log[-1][2], "pc")
        ev = run(d, 105, 107, 15, job=True)
        self.assertEqual(ev, [("pc_end", None)])
        self.assertEqual(d.log[-1][2], "driving")
        self.assertEqual(Duty(config=DutyConfig(pc_enabled=False)).set("pc"), "duty_pc_off")

    def test_pretrip_minutes_and_today(self):
        d = Duty(config=DutyConfig(pretrip_min=10, pretrip_max=30))
        rng = random.Random(4)
        mins = {d.pretrip_minutes(rng) for _ in range(300)}
        self.assertEqual((min(mins), max(mins)), (10, 30))
        self.assertFalse(d.pretrip_today(1000))
        d.pretrip_done(1000)
        self.assertTrue(d.pretrip_today(1500))
        self.assertFalse(d.pretrip_today(1000 + 900))

    def test_day_rows_and_old_save(self):
        d = Duty()
        d.update(1440 + 60, 0)
        run(d, 1500, 1560, 0)                                  # 01:00-02:00 off
        d.set("on")
        run(d, 1560, 1600, 0)
        run(d, 1600, 1700, 25)
        rows = d.day_rows(1700)
        self.assertEqual(rows["totals"]["driving"], 100)
        self.assertEqual(rows["totals"]["on"], 40)
        d.update(1550, 0)                                      # an older save: the log after it goes
        self.assertTrue(all(e[1] <= 1550 for e in d.log))

    def test_every_part_can_be_switched_off(self):
        self.assertEqual(Duty(config=DutyConfig(yard_enabled=False)).set("yard"), "duty_yard_off")
        c = DutyConfig()
        for flag in ("enabled", "on_duty_breaks_rest", "yard_enabled", "pc_enabled", "pretrip_enabled",
                     "pretrip_stretch", "pretrip_risk"):
            self.assertIs(getattr(c, flag), True, flag)              # all on by default, each one a switch
        d = Duty(config=DutyConfig(on_duty_breaks_rest=False))
        d.set("on")
        self.assertFalse(d.working())                                 # rule off: on duty counts as rest again
        self.assertFalse(Duty(config=DutyConfig(enabled=False)).working())

    def test_save_load_and_bad_config(self):
        d = Duty(config=DutyConfig(pretrip_min=40, pretrip_max=12, yard_kmh=200))
        d.config.clean()
        self.assertEqual((d.config.pretrip_min, d.config.pretrip_max, d.config.yard_kmh), (12, 40, 40.0))
        d.manual, d.pretrip_at = "sleeper", 5.0
        e = Duty.from_dict(d.to_dict())
        self.assertEqual((e.manual, e.pretrip_at), ("sleeper", 5.0))
        self.assertEqual(Duty.from_dict({"manual": "driving"}).manual, "off")

    def test_defect_only_without_pretrip_and_with_wear(self):
        c = DutyConfig(pretrip_risk_pct=100)
        rng = random.Random(1)
        self.assertTrue(defect_found(rng, False, 6, c))
        self.assertFalse(defect_found(rng, True, 6, c))
        self.assertFalse(defect_found(rng, False, 1, c))
        self.assertFalse(defect_found(rng, False, 6, DutyConfig(pretrip_risk=False)))


class TachoRestRuleTests(unittest.TestCase):
    def test_on_duty_is_not_rest(self):
        t = Tachograph()
        t.update(100, 0)
        for m in range(101, 160):
            t.update(m, 0, working=True)                       # on duty, not driving: no rest is counted
        self.assertIsNone(t.rest_since)
        t.update(160, 0)
        for m in range(161, 200):
            t.update(m, 0)
        self.assertEqual(t.status()["rest"], 40)               # from the last working minute (159)

    def test_pretrip_skip_while_working_is_not_rest(self):
        t = Tachograph()
        t.update(100, 0, working=True)
        t.update(101, 0, working=True)
        t.update(126, 0, working=True)                         # the clock jumped 25 min (the walk-around)
        self.assertIsNone(t.rest_since)


class SleepTests(unittest.TestCase):
    """0.64.3: two 10 h sleeps with the status left on On duty did not reset the hours (a test PC 2026-10-16)."""

    def test_game_sleep_is_sleeper(self):
        from companion.duty import Duty
        d = Duty()
        d.manual = "on"
        d.update(1000, 0)
        self.assertEqual(d.update(1600, 0), [("slept", 600)])
        self.assertEqual((d.manual, d.log[-1][2]), ("sleeper", "sleeper"))

    def test_pretrip_counts_before_the_skip_lands(self):
        from companion.duty import Duty
        d = Duty()
        d.pretrip_done(1630)                      # game_t0 + the skipped minutes
        self.assertTrue(d.pretrip_today(1600))    # the clock has not moved yet
        self.assertFalse(d.pretrip_today(1630 + 900))

class WalkConfigTests(unittest.TestCase):
    def test_walk_values_are_clamped(self):
        from companion.duty import DutyConfig
        c = DutyConfig(walk_eye=5, walk_speed=0.1, walk_radius=500, walk_door_m=0).clean()
        self.assertEqual((c.walk_eye, c.walk_speed, c.walk_radius, c.walk_door_m), (2.2, 0.5, 300.0, 1.0))

    def test_old_saves_with_the_quick_pretrip_still_load(self):
        # 2026-11-07: the quick walk-through's settings are gone - an old duty.json with them loads, they are dropped
        from companion.duty import Duty
        d = Duty.from_dict({"config": {"pretrip_mode": "quick", "pretrip_window": True, "pretrip_seconds": 20,
                                       "pretrip_ingame": False, "yard_kmh": 15}})
        self.assertEqual(d.config.yard_kmh, 15)
        self.assertFalse(hasattr(d.config, "pretrip_mode"))


if __name__ == "__main__":
    unittest.main()
