"""0.74.17: the sleep run knows where it is - a motel room is charged, a rest area's limit brings the knock after it."""
import types
import unittest
from unittest import mock

from companion import duty_ui, probe_dashboard
from companion.app_settings import DEFAULTS
from companion.knock_ui import KnockMixin


class S:
    def __init__(self, **kw):
        self.d = kw

    def get(self, k):
        return self.d.get(k, DEFAULTS.get(k))


class Park:
    def __init__(self, kind):
        self.spots = [{"type": kind, "x": 10.0, "y": 20.0}]

    def nearest(self, x, z, types=None):
        return self.spots[0], 30.0


class App(duty_ui.DutyMixin, KnockMixin):
    def __init__(self, kind="truck_stop", cab="big_sleeper", state=None, **kw):
        self.settings = S(**{"knock_on": False, "sleep_menu": False, **kw})
        self.parking = Park(kind)
        self.surfaces = types.SimpleNamespace(road_m=lambda x, z: None)
        self.cab = {"cab": cab}
        self.where = types.SimpleNamespace(state=state, region="texas")
        self.duty = types.SimpleNamespace(config=types.SimpleNamespace(enabled=True, sleep_enabled=True, sleep_hours=10),
                                          set=lambda s: None, save=lambda p: None)
        self.duty_path = None
        self.needs = types.SimpleNamespace(level={"fatigue": 80.0}, save=lambda p: None)
        self.needs_path = None
        self.root = types.SimpleNamespace(after=lambda ms, fn: fn())
        self._pretrip = None
        self.expenses, self.toasts, self.logs, self.knocks = [], [], [], []

    def t(self, k, **kw):
        return k

    def _log(self, m):
        self.logs.append(m)

    def _toast(self, *a, **k):
        self.toasts.append(a)

    def _duty_paint(self):
        pass

    def _ow_expense(self, cat, cents, reason, gt):
        self.expenses.append((cat, cents))

    def knock_now(self, d, sleeping, force=False, place=None):
        self.knocks.append(place)
        return False


TEL = {"connected": True, "data": {"truck.speed": 0.0, "truck.brake.parking": True, "game.time": 600,
                                   "truck.world.placement": [10.0, 0.0, 20.0]}}


class SleepFlowTests(unittest.TestCase):
    def run_sleep(self, app, hours=10):
        sent = []
        with mock.patch.object(probe_dashboard, "state", TEL), \
                mock.patch.object(probe_dashboard, "send_command", side_effect=lambda c: sent.append(c) or True):
            app._sleep_start(hours=hours)
        return sent

    def test_a_motel_room_is_charged_once_and_rests_well(self):
        app = App("motel", cab="daycab")
        sent = self.run_sleep(app)
        self.assertEqual(len(app.expenses), 1)
        cat, cents = app.expenses[0]
        self.assertEqual(cat, "motel")
        self.assertTrue(6800 <= cents <= 9200)                      # Texas $80 +-15 %
        self.assertEqual(app._night["where"], "motel")
        self.assertIn("SLEPT", sent)

    def test_a_truck_stop_costs_nothing_and_a_day_cab_sleeps_in_the_seat(self):
        app = App("truck_stop", cab="daycab")
        self.run_sleep(app)
        self.assertEqual(app.expenses, [])
        self.assertIsNone(app._night["where"])                      # the cab decides: condition's day-cab quality
        self.assertIn("(seat)", " ".join(app.logs))

    def test_room_switch_off(self):
        app = App("motel", cab="big_sleeper", sleep_motel_room=False)
        self.run_sleep(app)
        self.assertEqual(app.expenses, [])

    def test_past_a_rest_area_limit_the_knock_comes_after_it(self):
        app = App("rest_area", state="nebraska", knock_on=True)
        sent = self.run_sleep(app, hours=12)
        self.assertEqual(app.knocks, ["rest_area"])
        skipped = [int(c[5:]) for c in sent if c.startswith("SKIP ")]
        self.assertEqual(sum(skipped), 720)
        first = 0
        for n in skipped:                                           # the knock lands after 10 h, before 12 h
            first += n
            if first >= 600:
                break
        self.assertTrue(600 <= first <= 710, skipped)

    def test_a_knock_that_ends_the_sleep_says_the_real_time(self):
        # 2026-11-10 (his log: a knock at 465 min of a 10 h sleep said "Slept 10 h - rested")
        for at, rested in ((465, True), (180, False)):
            app = App("truck_stop", knock_on=True)
            app.knock_now = lambda d, sleeping, force=False, place=None: True
            with mock.patch("random.randint", return_value=at):          # duty_ui picks the knock minute
                sent = self.run_sleep(app)
            keys = [t[0] for t in app.toasts]
            self.assertNotIn("sleep_done", keys)
            self.assertIn("sleep_cut_rested" if rested else "sleep_cut", keys)
            self.assertEqual("SLEPT" in sent, rested)
            self.assertTrue(any(l.startswith("Sleep cut short:") for l in app.logs), app.logs)
            self.assertEqual(sum(int(c[5:]) for c in sent if c.startswith("SKIP ")), at)


if __name__ == "__main__":
    unittest.main()
