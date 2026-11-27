"""0.73.18: the dock wait wired to the game (waits_ui)."""
import types
import unittest
from unittest import mock

from companion import probe_dashboard, waits_ui
from companion.app_settings import DEFAULTS
from companion.duty import Duty


class S:
    def __init__(self, **kw):
        self.d = dict(kw)

    def get(self, k):
        return self.d.get(k, DEFAULTS.get(k))


class App(waits_ui.WaitsMixin):
    def __init__(self, **settings):
        self.settings = S(**settings)
        self.duty = Duty()
        self.log, self.notes, self.toasts = [], [], []

    def t(self, key, **kw):
        return key + (str(kw) if kw else "")

    def _log(self, m):
        self.log.append(m)

    def _phone_note(self, *a, **k):
        self.notes.append(a)

    def _toast(self, *a, **k):
        self.toasts.append(a)


def tel(on, gt=8 * 60 + 2 * 1440, speed=0.0, left=3000.0, nav=3 * 3600.0, loaded=True):
    # 0.80.0: a pickup starts on the game's LOAD - the same job's cargo turning loaded (tel(True, loaded=False) first)
    return {"job.on": on, "game.time": gt, "truck.speed": speed, "job.left": left, "truck.navigation.time": nav,
            "job.from": "walmart_dc", "job.to": "port_x", "job.cargo_id": "frozen_food", "job.cargo": "Frozen food",
            "game.paused": False, "job.loaded": loaded}


class WaitsUiTests(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.p1 = mock.patch.object(probe_dashboard, "send_command", side_effect=lambda c: self.sent.append(c) or True)
        self.p2 = mock.patch.object(probe_dashboard, "session", None)
        self.p1.start()
        self.p2.start()
        self.clock = [1000.0]
        self.p3 = mock.patch.object(waits_ui.time, "monotonic", side_effect=lambda: self.clock[0])
        self.p3.start()

    def tearDown(self):
        mock.patch.stopall()

    def run_ticks(self, app, d, n=40):
        for _ in range(n):
            self.clock[0] += 2.0
            app._waits_tick(d)

    def test_pickup_waits_on_duty_in_steps_under_an_hour(self):
        app = App()
        app._waits_tick(tel(True, loaded=False))
        self.run_ticks(app, tel(True))
        skips = [int(c.split()[1]) for c in self.sent if c.startswith("SKIP ")]
        self.assertTrue(skips, app.log)
        self.assertTrue(all(0 < m <= 50 for m in skips))          # the tachograph reads >= 60 min as a sleep
        self.assertEqual(app.duty.manual, "on")
        self.assertTrue(any("grocery DC" in str(n) or "grocery_dc" in str(n) for n in app.notes))
        self.assertTrue(app.toasts)                                 # "loading done"

    def test_a_pickup_never_makes_the_load_late(self):
        app = App()
        app._waits_tick(tel(True, loaded=False))
        # 3 h GPS, 3 h 50 left: at most 50 min - 30 min buffer = 20 min of waiting
        self.run_ticks(app, tel(True, left=230.0, nav=3 * 3600.0))
        self.assertLessEqual(sum(int(c.split()[1]) for c in self.sent if c.startswith("SKIP ")), 20)

    def test_driving_off_ends_the_wait_and_off_does_nothing(self):
        app = App()
        app._waits_tick(tel(True, loaded=False))
        app._waits_tick(tel(True))
        self.clock[0] += 5
        app._waits_tick(tel(True, speed=8.0))
        self.assertIsNone(app._wait_plan)
        off = App(waits_on=False)
        off._waits_tick(tel(True, loaded=False))
        off._waits_tick(tel(True))
        self.assertEqual([c for c in self.sent if c.startswith("SKIP ") and off is None], [])
        self.assertIsNone(getattr(off, "_wait_plan", None))


class DetentionPayTests(WaitsUiTests.__mro__[0]):
    def test_detention_goes_into_the_credit_queue(self):
        from companion import waits
        fake = waits.Visit("grocery_dc", 0.0, 3.5, False, 1.5)
        with mock.patch.object(waits, "visit", return_value=fake), mock.patch("random.random", return_value=0.1):
            app = App()
            app._ow_credits = []
            app._waits_tick(tel(True, loaded=False))
            self.run_ticks(app, tel(True), n=30)
        self.assertEqual(len(app._ow_credits), 1)
        self.assertEqual(app._ow_credits[0]["dollars"], 75)          # 1.5 h x $50 (owner-operator)
        self.assertTrue(app._ow_credits[0]["id"].startswith("detention:"))

    def test_switched_off_or_unpaid_claim_writes_no_money(self):
        from companion import waits
        fake = waits.Visit("grocery_dc", 0.0, 3.5, False, 1.5)
        for kw, roll in (({"waits_pay": False}, 0.1), ({}, 0.95)):
            with mock.patch.object(waits, "visit", return_value=fake), mock.patch("random.random", return_value=roll):
                app = App(**kw)
                app._ow_credits = []
                app._waits_tick(tel(True, loaded=False))
                self.run_ticks(app, tel(True), n=30)
            self.assertEqual(app._ow_credits, [])


class NoLoadsTests(unittest.TestCase):
    def run_it(self, data, **kw):
        sent = []
        app = App(**kw)
        app.root = types.SimpleNamespace(after=lambda ms, fn: fn())
        app.toasts = []
        with mock.patch.object(probe_dashboard, "send_command", side_effect=lambda c: sent.append(c) or True),                 mock.patch.dict(probe_dashboard.state, {"data": data}):
            app.waits_no_loads()
        return app, sum(int(c.split()[1]) for c in sent if c.startswith("SKIP "))

    def test_waits_off_duty_and_respects_the_cap(self):
        base = {"job.on": False, "truck.speed": 0.0, "truck.brake.parking": True, "game.time": 3 * 1440 + 600}
        app, total = self.run_it(base)
        self.assertGreaterEqual(total, 30)
        self.assertEqual(app.duty.manual, "off")
        app, total = self.run_it(dict(base, **{"game.time": 6 * 1440 + 600}), waits_noload_max=2)
        self.assertLessEqual(total, 120)

    def test_refused_with_a_load_or_moving(self):
        for d in ({"job.on": True, "truck.speed": 0.0, "truck.brake.parking": True, "game.time": 600},
                  {"job.on": False, "truck.speed": 5.0, "truck.brake.parking": False, "game.time": 600}):
            app, total = self.run_it(d)
            self.assertEqual(total, 0)
            self.assertTrue(app.toasts)


if __name__ == "__main__":
    unittest.main()
