"""0.74.23.26: a audit (2026-10-29) - the verified defects stay fixed: F05 Duty off stopped other modules, F02 two
app expenses in one millisecond shared an id, F06 an insurance period was saved as billed before its charge existed."""
import unittest
from types import SimpleNamespace
from unittest import mock

from companion import probe_dashboard
from companion.duty_ui import DutyMixin


class DutyOff(DutyMixin):
    def __init__(self):
        self.calls = []
        self.duty = SimpleNamespace(config=SimpleNamespace(enabled=False))

    def _duty_apply_cfg(self):
        pass

    def _maint_tick(self, d):
        self.calls.append("maint")

    def _grip_tick(self, d):
        self.calls.append("grip")

    def _spare_tick(self, d):
        self.calls.append("spare")

    def _ins_tick(self, d):
        self.calls.append("insurance")


class F05(unittest.TestCase):
    def test_duty_off_leaves_the_other_modules_running(self):
        app = DutyOff()
        self.assertFalse(app._duty_tick({"game.time": 1000, "game.paused": False}))
        self.assertEqual(app.calls, [])                  # 2026-11-05: Duty runs only its own; the host runs the rest

    def test_the_services_run_without_any_duty(self):
        """2026-11-05 (Base + Mechanical, no Hours & Logbook): the service book, grip, the spare and insurance ran only
        on Duty's tick - in Base the Mechanical addon never ticked. The host's own tick runs them."""
        from companion.host import AppHost
        app = DutyOff()
        del app.duty
        AppHost._services_tick(app, {"game.time": 1000, "game.paused": False})
        self.assertEqual(app.calls, ["maint", "grip", "spare", "insurance"])
        app.calls.clear()
        AppHost._services_tick(app, {"game.time": 1000, "game.paused": True})
        self.assertEqual(app.calls, ["maint", "spare", "insurance"])     # no grip while paused, as before


class Store:
    def __init__(self):
        self.ids = []

    def add(self, tx, meta=None):
        if tx.transaction_id in self.ids:              # the real store skips a known id
            return False
        self.ids.append(tx.transaction_id)
        return True


class F02F06(unittest.TestCase):
    def setUp(self):
        from companion.desktop_ui import DesktopApp
        self.fn = DesktopApp._ow_expense
        self.store = Store()
        p = mock.patch.object(probe_dashboard, "session", SimpleNamespace(store=self.store))
        p.start()
        self.addCleanup(p.stop)

    def test_two_fines_in_the_same_millisecond_are_two(self):
        app = SimpleNamespace()
        with mock.patch("time.time", return_value=1000.0):
            self.fn(app, "fines", 10000, "ticket 1", 100)
            self.fn(app, "fines", 20000, "ticket 2", 100)
        self.assertEqual(len(set(self.store.ids)), 2)

    def test_the_same_insurance_period_asked_again_is_charged_once(self):
        app = SimpleNamespace()
        self.fn(app, "misc", 30000, "Truck insurance - 30 days", 100, tx_id="ins:p1:p0")
        self.fn(app, "misc", 30000, "Truck insurance - 30 days", 100, tx_id="ins:p1:p0")
        self.assertEqual(self.store.ids, ["ins:p1:p0"])


if __name__ == "__main__":
    unittest.main()
