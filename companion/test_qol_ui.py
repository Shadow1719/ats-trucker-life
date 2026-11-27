"""2026-11-04 (qol_ui.py; the maintainer: "the Framework must be empty", then "a QoL addon"): the Quality of Life fixes are an
addon now, and the
host's closed-game pass runs only the steps the addons declare - it names none of them."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from companion import qol_ui
from companion.actions_phone import PhoneActionsMixin
from companion.host import AppHost


class Host(qol_ui.QolMixin):
    def __init__(self, data):
        self.data_dir = Path(data)
        self.api = type("Api", (), {"ats_dir": Path(data) / "ats"})()
        self.settings = {"quiet_game": {"x": True}, "cam_window_block": True}
        self.settings = type("S", (dict,), {"set": dict.__setitem__})(self.settings)
        self.status, self.logs = [], []

    def t(self, k, **kw):
        return k

    def feature_status(self, fid, text=None):
        self.status.append((fid, text))

    def _log(self, m):
        self.logs.append(m)


class QuietTests(unittest.TestCase):
    def test_the_switches_and_the_closed_windows_are_written(self):
        with tempfile.TemporaryDirectory() as td:
            h = Host(td)
            with mock.patch("companion.quiet_game.apply", return_value=(["p1"], {"o": 1})) as ap, \
                    mock.patch("companion.quiet_game.apply_window_block", return_value=["p1"]) as wb:
                h._quiet_apply()
            ap.assert_called_once()
            wb.assert_called_once()
            self.assertEqual(h.settings["quiet_orig"], {"o": 1})
            self.assertEqual(h.status[-1], ("quiet", "qg_done"))
            h._quiet_waiting()
            self.assertEqual(h.status[-1], ("quiet", "qg_running"))

    def test_the_host_names_no_feature_each_addon_brings_its_steps(self):
        class Both(qol_ui.QolMixin, PhoneActionsMixin, AppHost):
            pass
        steps = AppHost._addon_steps(Both.__new__(Both), "CLOSED_STEPS")
        self.assertEqual(set(steps), {"_quiet_apply", "_phone_mod_sync"})
        # 2026-11-04 (a clean Framework): without the addons the host has no step of its own - MotionCab's cabin walk
        # comes with the Walking addon
        self.assertEqual(AppHost._addon_steps(AppHost.__new__(AppHost), "CLOSED_STEPS"), [])
        from companion.motioncab_ui import MotionCabMixin

        class Walk(MotionCabMixin, AppHost):
            pass
        self.assertEqual(AppHost._addon_steps(Walk.__new__(Walk), "CLOSED_STEPS"), ["_mc_walk_early"])

    def test_the_cards_come_with_the_addon(self):
        ids = [f.id for _o, f in qol_ui.cards()]
        self.assertEqual(ids, ["quiet", "window_block"])


if __name__ == "__main__":
    unittest.main()
