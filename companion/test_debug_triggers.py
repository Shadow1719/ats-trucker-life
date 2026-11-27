"""0.73.66: Debug phase 1 - the trigger buttons reach the real handlers."""
import unittest
from types import SimpleNamespace

from companion import probe_dashboard
from companion.actions_debug import DebugActionsMixin
from companion.actions_visuals import VisualsActionsMixin
from companion.sky_ui import SkiesMixin
from companion.settings_store import SettingsMixin


class App(SettingsMixin, DebugActionsMixin, VisualsActionsMixin, SkiesMixin):      # 0.74.26: the buttons live in their modules
    def __init__(self):
        self.calls = []
        self.settings = SimpleNamespace(get=lambda k: True)
        self.needs = SimpleNamespace(config=SimpleNamespace(enabled=True), level={"fatigue": 0.0})
        self.announcer = SimpleNamespace(play=lambda ids, **kw: self.calls.append(("say", ids)))

    def t(self, key, **kw):
        return key

    def _log(self, text):
        pass

    def scene_play(self, reason, result=None, **kw):
        self.calls.append(("scene", reason, result, kw))
        return True

    def knock_now(self, d, sleeping, force=False):
        self.calls.append(("knock", force))
        return True

    def _wait_start(self, d, pickup):
        self.calls.append(("wait", pickup))


class DebugTriggerTests(unittest.TestCase):
    def setUp(self):
        self.app = App()
        self.app._scene_quiet_until = 9e9
        with probe_dashboard.lock:
            self.old = probe_dashboard.state.get("data")
            probe_dashboard.state["data"] = {"game.time": 600, "job.on": False}

    def tearDown(self):
        with probe_dashboard.lock:
            probe_dashboard.state["data"] = self.old

    def test_scene_goes_past_the_pause(self):
        self.assertEqual(self.app._dbg_trigger("speeding"), "dt_done")
        self.assertEqual(self.app._scene_quiet_until, 0.0)
        self.assertEqual(self.app.calls[-1][:2], ("scene", "speeding_stop"))

    def test_knock_is_forced(self):
        self.app._dbg_trigger("knock")
        self.assertEqual(self.app.calls[-1], ("knock", True))

    def test_needs_and_bumps(self):
        self.app._dbg_trigger("tired")
        self.assertEqual(self.app.needs.level["fatigue"], 95.0)
        self.app._dbg_trigger("bump_hard")
        self.assertEqual(self.app.calls[-1], ("say", ["react_bump_hard"]))

    def test_wait_needs_a_job(self):
        self.assertEqual(self.app._dbg_trigger("wait_load"), "dt_no_job")
        self.assertNotIn(("wait", True), self.app.calls)

    def test_render_inventory_capture(self):
        # 0.74.22.2: F0 of the volumetric light plan - the button asks the probe for one frame (probe 0.8.77 RINV)
        from unittest import mock
        sent = []
        with mock.patch.object(probe_dashboard, "send_command", side_effect=lambda c: sent.append(c) or True):
            self.app.run_action("dbg_gfx", "rinv_capture")
        self.assertEqual(sent, ["RINV capture"])
        self.assertEqual(self.app.feature_status("dbg_gfx"), "rinv_sent")
        with mock.patch.object(probe_dashboard, "send_command", return_value=False):
            self.app.run_action("dbg_gfx", "rinv_capture")
        self.assertEqual(self.app.feature_status("dbg_gfx"), "sky_no_probe")

    def test_live_light_commands(self):
        # 0.74.23.6: the Light card's LIVE buttons send the dials as fractions (probe 0.8.83 LIGHT)
        from unittest import mock
        sent = []
        vals = {"light_ambient": 150, "light_sun": 70, "light_fill": 25, "light_exposure": 70, "light_contrast": 120, "light_sat": 90}
        self.app.settings = SimpleNamespace(get=lambda k: vals.get(k, True))
        with mock.patch.object(probe_dashboard, "send_command", side_effect=lambda c: sent.append(c) or True):
            self.app.run_action("light_mod", "light_live_on")       # 0.74.23.12: through SPF's climate API (probe 0.8.87 CLIMATE)
            self.app.run_action("light_mod", "tone_live_on")        # 0.74.23.7: exposure / contrast (probe 0.8.84 TONE, hooks)
            self.app.run_action("light_mod", "light_live_status")
            self.app.run_action("light_mod", "tone_live_off")
            self.app.run_action("light_mod", "light_live_off")
        self.assertEqual(sent, ["CLIMATE set exposure=0.70 contrast=1.20 sat=0.90 ambient=1.50 sun=0.70 sky=1.50", "CLIMATE on",
                                "TONE set exposure=0.70 contrast=1.20", "TONE on",
                                "CLIMATE status", "LIGHT status", "TONE status", "TONE off", "CLIMATE off"])
        self.assertTrue(self.app.feature_status("light_mod").startswith("light_live_sent"))


if __name__ == "__main__":
    unittest.main()
