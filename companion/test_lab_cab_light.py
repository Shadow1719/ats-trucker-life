"""2026-11-07 LAB (the maintainer: "vreau sa pot aprinde lumina din camion. Tot din radial"): the ring's Cab light."""
import unittest
from unittest import mock

from companion import cab_door, probe_dashboard, radial_plan, radial_ui


class App(cab_door.CabDoorMixin):
    def __init__(self):
        self.logs = []

    def _log(self, text):
        self.logs.append(text)


class CabLightRingTests(unittest.TestCase):
    def test_in_the_cabin_category_and_the_actions(self):
        self.assertIn("cab_light", radial_plan.CATS["cabin"])
        self.assertIn("cab_light", radial_ui.ACTIONS)

    def test_toggle_presses_the_games_own_control_and_takes_it_from_the_auto(self):
        app = App()
        app._cab_light_ours = True                       # the night auto had switched it on
        with mock.patch.object(probe_dashboard, "send_command", return_value=True) as send:
            self.assertTrue(app.cab_light_toggle())
        send.assert_called_once_with("CABCTL cabinlight")
        self.assertFalse(app._cab_light_ours)            # by hand now: the auto never turns it off behind him

    def test_no_core_nothing_changes(self):
        app = App()
        app._cab_light_ours = True
        with mock.patch.object(probe_dashboard, "send_command", return_value=False):
            self.assertFalse(app.cab_light_toggle())
        self.assertTrue(app._cab_light_ours)


if __name__ == "__main__":
    unittest.main()
