import random
import unittest

from companion.traffic import TrafficSchedule, density


class TrafficTests(unittest.TestCase):
    def test_rush_hour_night_weekend(self):
        mon_8, mon_3, mon_17 = 8 * 60, 3 * 60, 17 * 60
        sat_8 = 5 * 1440 + 8 * 60
        self.assertGreater(density(mon_8), 1.5)
        self.assertLess(density(mon_3), 0.5)
        self.assertGreater(density(mon_17), density(mon_8) - 0.2)
        self.assertLess(density(sat_8), density(mon_8))
        self.assertLess(density(mon_8, "mild"), density(mon_8, "strong"))
        self.assertEqual(density(13 * 1440 + 3 * 60, swing=1.0), density(6 * 1440 + 3 * 60, swing=1.0))  # weekly

    def test_schedule_sends_only_changes(self):
        t = TrafficSchedule(random.Random(1))
        first = t.due(8 * 60, "normal")
        self.assertIsNotNone(first)
        self.assertIsNone(t.due(8 * 60 + 10, "normal"))       # same hour: nothing new
        self.assertIsNotNone(t.due(2 * 1440 + 3 * 60, "normal"))
        self.assertIsNone(t.due(0, "normal"))                 # no game time yet
        t.reset()
        self.assertIsNotNone(t.due(2 * 1440 + 3 * 60 + 5, "normal"))   # after a reconnect: resend


if __name__ == "__main__":
    unittest.main()


class RealTrafficTests(unittest.TestCase):
    """0.73.17: the real curves."""

    def test_weekend_has_no_morning_peak_and_weather_thins_traffic(self):
        from companion.traffic import index_at, target
        self.assertGreater(index_at("urban", "weekday", 7.5), 1.4)            # FHWA weekday morning peak
        self.assertLess(index_at("urban", "saturday", 7.5), 0.8)              # Saturday 7-8 am: quiet
        self.assertLess(index_at("road", "weekday", 3.5), 0.3)                # night
        mon_8, sat_8 = 8 * 60, 5 * 1440 + 8 * 60
        self.assertLess(target(sat_8, "urban"), target(mon_8, "urban"))
        self.assertLess(target(17 * 60, "road", "heavy_snow"), target(17 * 60, "road") * 0.7)

    def test_without_the_mod_the_game_night_is_not_made_quieter_twice(self):
        from companion.traffic import target
        # the game's own road rule is 0.2 at night vs 0.4 by day: the app asks only for what is missing
        self.assertGreater(target(3 * 60, "road", shaped=False), 0.25)

    def test_smooth_sending(self):
        from companion.traffic import RealTraffic
        r = RealTraffic()
        self.assertEqual(r.due(1.0, now=0), 1.0)
        self.assertIsNone(r.due(1.6, now=10))                                 # under 30 s
        self.assertEqual(r.due(1.6, now=40), 1.1)                             # at most 0.1 a step
        self.assertIsNone(r.due(1.12, now=80))                                # under 0.05: nothing to send


TUE = 1440                                                                    # game day 1 = a Tuesday


class RuntimeCurveTests(unittest.TestCase):
    """2026-11-10 ( "runtime curve mode"): flat car rules in the mod, the app's g_traffic carries the hours."""

    def test_flat_mod_night_and_peak(self):
        from companion.traffic import target
        night = target(TUE + 2 * 60 + 30, "road", shaped="flat")
        self.assertGreaterEqual(night, 0.2)                                   # the research night: ~0.22
        self.assertLessEqual(night, 0.4)                                      # (it was ~1 over the stepped mod's base)
        self.assertGreater(target(TUE + 16 * 60 + 30, "urban", shaped="flat"), 1.6)   # 16:00 urban: ~1.73
        self.assertGreater(target(TUE + 2 * 60 + 30, "road", shaped="stepped"), 0.8)  # an older bundle: its steps
        self.assertGreaterEqual(target(TUE + 3 * 60, "urban", "heavy_snow", "flat"), 0.1)   # the lower clamp

    def test_trucks_fewer_at_night_like_the_research(self):
        from companion import traffic_mod as tm
        from companion.traffic import curves, step, target
        research = curves()["trucks"]["weekday"]["index"]
        for kind, prof in (("road", "truck"), ("urban", "urban_truck")):
            def trucks(h, kind=kind, prof=prof):                              # the rule's step x the g_traffic sent
                return step(tm.PROFILES[prof], h + 0.5) * target(TUE + (h + 0.5) * 60, kind, shaped="flat")
            self.assertLess(trucks(2), 0.6 * trucks(11), kind)                # night < day (was 2-2.5x the day)
            for h in (1, 2, 3, 10, 11, 12, 13):
                self.assertAlmostEqual(trucks(h) / research[h], 1.0, delta=0.3, msg=f"{kind} {h}:00")

    def test_a_clock_jump_sends_the_new_value_at_once(self):
        from unittest import mock
        from companion import probe_dashboard
        from companion.actions_law import LawActionsMixin
        from companion.traffic import target
        sent = []

        class App(LawActionsMixin):
            settings = {"traffic_weather": False}
            _log = feature_status = lambda self, *a, **k: None

            def t(self, key, **kw):
                return key
        app = App()
        with mock.patch.object(probe_dashboard, "send_command", lambda line: sent.append(line) or True):
            app._traffic_real_tick({"game.time": TUE + 2 * 60}, "flat")
            app._traffic_real_tick({"game.time": TUE + 2 * 60 + 1}, "flat")     # a minute on: nothing new
            self.assertEqual(len(sent), 1)
            app._traffic_real_tick({"game.time": TUE + 6 * 60 + 1}, "flat")     # slept 4 h: no ramp from 02:00
            self.assertEqual(sent[-1], f"TRAFFIC {target(TUE + 6 * 60 + 1, 'road', 'dry', 'flat')}")

    def test_bundle_kind_and_the_old_schedule(self):
        import tempfile
        import zipfile
        from pathlib import Path
        from unittest import mock
        from companion import game_files, mod_bundle, traffic_mod as tm
        from companion.actions_law import LawActionsMixin

        class App(LawActionsMixin):
            def __init__(self, s):
                self.settings = s
            _log = lambda self, *a, **k: None                                 # noqa: E731
        d = Path(tempfile.mkdtemp())
        for text, want in (("x # 00:00 (ATS Trucker Life flat)", "flat"), ("x # 07:00 (ATS Trucker Life)", "stepped"),
                           ("traffic_rule_data : x {}", "")):
            with zipfile.ZipFile(d / mod_bundle.BUNDLE, "w") as z:
                z.writestr(tm.SPAWN, text)
            with mock.patch.object(game_files, "MODS", d):
                self.assertEqual(App({})._traffic_shape_built(), want)
        # traffic_real off (the old schedule): a flat bundle has no hours, so the app's own day curve, not the weekday
        got = []

        class Sched:
            def due(self, gt, strength, flat=False):
                got.append(flat)

            def reset(self):
                pass
        app = App({"traffic_enabled": True, "traffic_real": False, "traffic_mod": True})
        app.traffic, app._traffic_on = Sched(), True
        for kind in ("flat", "stepped"):
            app._traffic_shape_built = lambda kind=kind: kind
            with mock.patch.dict(probe_dashboard_state(), {"connected": True}):
                app._traffic_tick({"game.time": TUE + 60})
        self.assertEqual(got, [False, True])


def probe_dashboard_state():
    from companion import probe_dashboard
    return probe_dashboard.state
