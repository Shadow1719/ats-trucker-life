import tempfile
import unittest
from pathlib import Path

from companion.tachograph import PRESETS, TachoConfig, Tachograph, hm


def drive(t: Tachograph, start: float, minutes: int, speed=20.0, step=1):
    now = start
    for _ in range(0, minutes, step):
        now += step
        t.update(now, speed)
    return now


class TachographTests(unittest.TestCase):
    def test_driving_accumulates_and_stopping_is_rest(self):
        t = Tachograph(); t.update(1000, 0)
        now = drive(t, 1000, 120)
        now = drive(t, now, 30, speed=0)              # parked 30 min
        s = t.status()
        self.assertAlmostEqual(s["day"], 120); self.assertAlmostEqual(s["rest"], 30)
        self.assertTrue(s["resting"])

    def test_daily_rest_resets_the_day_but_not_the_week(self):
        t = Tachograph(); t.update(1000, 0)
        now = drive(t, 1000, 300)
        t.update(now + 600, 0)                         # 10 h sleep (one clock jump)
        self.assertEqual(t.status()["day"], 0)         # shown reset while still resting
        now = drive(t, now + 600, 60)
        s = t.status()
        self.assertAlmostEqual(s["day"], 60); self.assertAlmostEqual(s["week"], 360)

    def test_34h_restart_resets_the_week(self):
        t = Tachograph(); t.update(1000, 0)
        now = drive(t, 1000, 600)
        t.update(now + 2040, 0)
        now = drive(t, now + 2040, 30)
        self.assertAlmostEqual(t.status()["week"], 30)

    def test_clock_jumps_while_moving_are_not_driving(self):
        t = Tachograph(); t.update(1000, 0)
        t.update(1500, 20)                              # ferry / load jump with speed reported
        self.assertEqual(t.status()["day"], 0)

    def test_loading_an_older_save_drops_later_driving(self):
        t = Tachograph(); t.update(1000, 0)
        drive(t, 1000, 200)
        t.update(1050, 0)                                # back in time
        self.assertAlmostEqual(t.status()["day"], 50)

    def test_week_is_a_rolling_window(self):
        t = Tachograph(TachoConfig(week_length=1000)); t.update(1000, 0)
        now = drive(t, 1000, 100)
        t.update(now + 400, 0)                         # short rest, no reset
        now = drive(t, now + 400, 100)
        t.update(now + 950, 0)                         # first 100 min fall out of the window... partially
        s = t.status()
        self.assertLess(s["week"], 200); self.assertGreater(s["two_weeks"], s["week"] - 1)

    def test_presets_speed_warning_and_persistence(self):
        t = Tachograph(); t.config.apply_preset("EU")
        self.assertEqual(t.config.day_drive, PRESETS["EU"]["day_drive"])
        self.assertTrue(t.speeding(30, 25))            # 108 km/h in a 90 zone
        self.assertFalse(t.speeding(25.5, 25))         # within tolerance
        self.assertFalse(t.speeding(30, 0))            # no limit known
        t.update(1000, 0); drive(t, 1000, 45)
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "tacho.json"; t.save(p)
            again = Tachograph.load(p)
        self.assertAlmostEqual(again.status()["day"], 45)
        self.assertEqual(again.config.day_drive, PRESETS["EU"]["day_drive"])
        self.assertEqual(hm(125), "2:05")


class QuickJobDayTests(unittest.TestCase):
    def test_same_job_keeps_day_new_job_resets_from_its_start(self):
        t = Tachograph(); t.update(1000, 0)
        self.assertFalse(t.on_job("job-A"))          # first job seen: only remembered
        now = drive(t, 1000, 120)
        self.assertFalse(t.on_job("job-A"))          # reload of the same job: day continues
        self.assertAlmostEqual(t.status()["day"], 120)
        now = drive(t, now, 30)                      # started job B at 1120, detected later
        self.assertTrue(t.on_job("job-B", job_start=1120))
        s = t.status()
        self.assertAlmostEqual(s["day"], 30)         # only driving since job B's start counts
        self.assertAlmostEqual(s["week"], 150)       # the week keeps everything


class SleepWhileOnDutyTests(unittest.TestCase):
    def test_long_jump_is_rest_even_on_duty(self):
        t = Tachograph()
        for i in range(1, 700):
            t.update(100 + i, 20)
        self.assertEqual(t.status().get("drive_left"), 0)
        t.update(800, 0, working=True)
        t.update(1400, 0, working=True)          # the game's 10 h sleep
        t.update(1401, 0, working=True)
        self.assertEqual(t.status().get("drive_left"), 660)


if __name__ == "__main__":
    unittest.main()
