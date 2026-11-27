"""0.74.22.3 (the maintainer: "the keys the app holds still do not work - e.g. Backspace" in the game's input wizard): the app's
own keys only while a world is on screen - probe_dashboard.world_active."""
import unittest

from companion import probe_dashboard


class WorldActiveTests(unittest.TestCase):
    def setUp(self):
        with probe_dashboard.lock:
            self.old = {k: probe_dashboard.state.get(k) for k in ("connected", "data", "world_loaded")}

    def tearDown(self):
        with probe_dashboard.lock:
            probe_dashboard.state.update(self.old)

    def given(self, connected, paused, world):
        with probe_dashboard.lock:
            probe_dashboard.state["connected"] = connected
            probe_dashboard.state["data"] = {} if paused == "absent" else {"game.paused": paused}
            probe_dashboard.state["world_loaded"] = world
        return probe_dashboard.world_active()

    def test_main_menu_after_the_start_is_not_a_world(self):
        # the probe has no game state yet (paused null) and no world was ever loaded: the input wizard, Mod Manager...
        self.assertFalse(self.given(True, None, None))
        self.assertFalse(self.given(True, "absent", None))

    def test_menus_pause_and_a_left_world(self):
        self.assertFalse(self.given(True, True, True))          # the game's pause / Esc menu
        self.assertFalse(self.given(True, False, False))        # back in the main menu after a world
        self.assertFalse(self.given(False, False, True))        # no probe: nothing to go by

    def test_driving(self):
        self.assertTrue(self.given(True, False, True))
        self.assertTrue(self.given(True, False, None))          # the app started with the world already on screen


if __name__ == "__main__":
    unittest.main()
