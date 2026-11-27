"""2026-11-08 (the maintainer, in game, 18 min on the waiting screen after the walk: "dar asta, nu mai e ok, ca oricum pierd
timpul cu mersul pe langa camion"; then "poti sari timpul la pre-check (cateva minute in game) dar doar in loading screenul
de la urcarea in camion"): no waiting screen at its end; what the walk did not take passes behind getting back in."""
import unittest
from pathlib import Path
from unittest import mock

from companion import duty_ui, probe_dashboard
from companion.duty import Duty, DutyConfig
from companion.core_src import core_source   # 2026-11-10: the core with its cut-out blocks


class App(duty_ui.DutyMixin):
    def __init__(self):
        self.duty = Duty(config=DutyConfig())
        self.duty_path = None
        self.settings = {}
        self.logs, self.toasts = [], []
        self.root = mock.Mock()
        self._pretrip = {"minutes": 18, "game_t0": 1000, "done": False, "foot": True, "before": "off"}

    def t(self, key, **kw):
        return key

    def _log(self, text):
        self.logs.append(text)

    def _toast(self, *a):
        self.toasts.append(a)


class NoSkipTests(unittest.TestCase):
    def finish(self, app, gt):
        sent = []
        with mock.patch.object(probe_dashboard, "send_command", side_effect=lambda l: sent.append(l) or True), \
                mock.patch.object(probe_dashboard, "skip_screen") as screen, \
                mock.patch.dict(probe_dashboard.state, {"data": {"game.time": gt}}), \
                mock.patch.object(app.duty, "save"):
            app._pretrip_finish()
        screen.assert_not_called()                               # never a waiting screen at its end
        self.assertFalse(any(l.startswith("SKIP") for l in sent))
        self.assertTrue(app._pretrip["done"])
        self.assertEqual(app.toasts[0][0], "pretrip_done")
        return sent

    def test_on_foot_the_rest_waits_for_getting_back_in(self):
        app = App()
        app._walking = True
        self.assertEqual(self.finish(app, 1012), ["WALK skipin 6"])   # 18 min, 12 walked
        self.assertEqual(app.duty.pretrip_at, 1012)

    def test_a_few_minutes_at_most(self):
        app = App()
        app._walking = True
        self.assertEqual(self.finish(app, 1001), ["WALK skipin 10"])  # a 6 s re-check: not 18 min

    def test_a_long_walk_owes_nothing_and_in_the_cab_nothing_moves(self):
        app = App()
        app._walking = True
        self.assertEqual(self.finish(app, 1030), [])
        self.assertEqual(self.finish(App(), 1001), [])

    def test_the_core_jumps_only_behind_the_black(self):
        src = core_source()
        self.assertIn("g_cab_anim.load() && g_walk_skip_in.load() <= 0", src)   # no climb animation while one waits
        self.assertIn("g_pending_skip = m;", src)
        self.assertIn('line.rfind("WALK skipin ", 0) == 0', src)

    def test_the_old_switch_is_gone_and_an_old_save_still_loads(self):
        self.assertFalse(hasattr(DutyConfig(), "pretrip_skip"))
        self.assertIsInstance(Duty.from_dict({"config": {"pretrip_skip": True}}), Duty)


if __name__ == "__main__":
    unittest.main()
