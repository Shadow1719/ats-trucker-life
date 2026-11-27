"""0.73.53: the radial menu (radial_ui.py) - what it offers driving / stopped, what a pick does."""
import types
import unittest
from unittest import mock

from companion import probe_dashboard, radial_ui
from companion.app_settings import DEFAULTS
from companion.needs import DriverNeeds, NeedsConfig


class S:
    def __init__(self, **kw):
        self.d = kw

    def get(self, k):
        return self.d.get(k, DEFAULTS.get(k))

    def set(self, k, v):
        self.d[k] = v


from companion.host import AppHost  # noqa: E402
from companion.motioncab_ui import MotionCabMixin  # noqa: E402


class App(radial_ui.RadialMixin, MotionCabMixin):   # 2026-11-04: as composed - the ring (Radio) + MotionCab (Walking)
    _after_unpause = AppHost._after_unpause           # the host's own helper
    def __init__(self):
        self.settings = S()
        self.needs = DriverNeeds(NeedsConfig(grid_storage=False))
        self.needs_path = None
        self.logs, self.sent = [], []
        self.needs.save = lambda p: None

    def t(self, key, **kw):
        return key

    def _log(self, m):
        self.logs.append(m)


class RadialTests(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(probe_dashboard, "send_command", side_effect=lambda c: self.app.sent.append(c) or True)
        p.start()
        self.addCleanup(p.stop)
        nomc = mock.patch("companion.autostart.find_probe_dir", return_value=None)   # no MotionCab, whatever this PC has
        nomc.start()
        self.addCleanup(nomc.stop)
        self.addCleanup(probe_dashboard.state.pop, "data", None)
        self.addCleanup(probe_dashboard.state.pop, "connected", None)
        probe_dashboard.state["connected"] = True
        self.app = App()
        nd = self.app.needs
        nd.have = {"water", "soda", "meal", "snacks", "coffee"}
        nd.stock = {"water": 2, "soda": 0, "meal": 1, "snacks": 0, "coffee": 0}
        nd.hidden = {"soda": 6}

    def items(self, speed):
        probe_dashboard.state["data"] = {"truck.speed": speed}
        return {i[0]: i for i in self.app._radial_items()}

    def test_driving_only_what_is_at_hand_meal_only_stopped(self):
        it = self.items(20.0)
        self.assertTrue(it["water"][3])
        self.assertFalse(it["soda"][3])                    # stored: stop first
        self.assertEqual(it["soda"][2], "rad_stored")
        self.assertFalse(it["meal"][3])
        self.assertTrue(it["stretch"][3])
        stopped = self.items(0.0)
        self.assertTrue(stopped["soda"][3] and stopped["meal"][3])
        self.assertEqual(list(stopped), list(radial_ui.WEDGES))

    def test_open_close_and_the_pick_is_used(self):
        probe_dashboard.state["data"] = {"truck.speed": 20.0}
        events = {}
        sess = types.SimpleNamespace(_lock=mock.MagicMock(), last_events=events)
        with mock.patch.object(probe_dashboard, "session", sess):
            self.app._radial_key(True)
            self.assertTrue(any(c.startswith("RADIAL items water|") for c in self.app.sent))
            self.assertEqual(self.app.sent[-1], "RADIAL open")
            self.app._radial_key(False)
            self.assertEqual(self.app.sent[-1], "RADIAL close")
            events["spf.radial"] = {"seq": 1, "pick": "water"}
            self.app._radial_tick()
        self.assertEqual(self.app.needs.total("water"), 1)
        self.assertIn("Radial: water", self.app.logs)

    def test_a_greyed_pick_does_nothing_and_stretch_has_a_cooldown(self):
        probe_dashboard.state["data"] = {"truck.speed": 20.0}
        self.assertFalse(self.app._radial_use("soda"))
        self.assertTrue(self.app._radial_use("stretch"))
        self.assertFalse(self.app._radial_use("stretch"))    # right after one: not again

    def test_actions_ring_sends_the_old_keys_and_stopped_only_ones(self):
        probe_dashboard.state["data"] = {"truck.speed": 20.0}
        acts = {i[0]: i for i in self.app._radial_actions()}
        self.assertEqual(list(acts), [w for w in radial_ui.ACTIONS if w not in ("mc_seat", "cab_light", "defrost")])   # no MotionCab, no Look;
        # 2026-11-07: the cab light is LAB-only (and the walk addon's)
        self.assertFalse(acts["sleep"][3])
        self.assertTrue(self.app._radial_act("cb_police"))
        self.assertTrue(self.app._radial_act("weigh"))
        self.assertEqual(self.app.sent[-2:], ["KEY CB.report_police", "KEY Scale.weigh"])
        self.assertFalse(self.app._radial_act("sleep"))
        slept = []
        self.app._sleep_start = lambda **kw: slept.append(kw)
        probe_dashboard.state["data"] = {"truck.speed": 0.0, "game.paused": True}
        self.assertTrue(self.app._radial_act("sleep"))
        self.assertEqual(slept, [{"from_ring": True}])      # 0.78.1: at once, the ring's pause allowed

    def test_x_opens_the_actions_ring_and_its_pick_runs_an_action(self):
        probe_dashboard.state["data"] = {"truck.speed": 20.0}
        events = {}
        sess = types.SimpleNamespace(_lock=mock.MagicMock(), last_events=events)
        with mock.patch.object(probe_dashboard, "session", sess):
            self.app._radial_key(True, "actions")
            items = next(c for c in self.app.sent if c.startswith("RADIAL items "))
            # 0.74.8: driving = CB and Radio as categories; the reports inside CB (parent cat:cb)
            self.assertTrue(items.startswith("RADIAL items cat:cb|"))
            self.assertIn("cb_police|", items)
            self.assertIn("|cat:cb|", items)
            self.assertNotIn("weigh|", items)                                  # no services while driving
            self.app._radial_key(False, "actions")
            events["spf.radial"] = {"seq": 1, "pick": "cb_debris"}
            self.app._radial_tick()
        self.assertIn("KEY CB.report_debris", self.app.sent)
        self.assertGreater(self.app.settings.d["radial_usage"]["scores"]["driving"]["cb_debris"], 0)   # it counts

    def test_the_old_flat_ring_with_smart_off(self):
        probe_dashboard.state["data"] = {"truck.speed": 20.0}
        self.app.settings.d["radial_x_smart"] = False
        self.app._radial_key(True, "actions")
        self.assertTrue(any(c.startswith("RADIAL items cb_police|") for c in self.app.sent))

    def test_only_the_ticked_wedges_in_their_order_and_settings_match(self):
        from companion import settings_schema as ss
        self.assertEqual(ss.RADIAL_WEDGES, radial_ui.WEDGES)
        self.assertEqual(ss.RADIAL_ACTIONS, radial_ui.ACTIONS)
        probe_dashboard.state["data"] = {"truck.speed": 0.0}
        self.app.settings.d["radial_x_items"] = ["weigh", "cb_police", "cb_weather"]       # 0.73.55's lists: ticked only
        self.assertEqual([i[0] for i in self.app._radial_actions()], ["weigh", "cb_police", "cb_weather"])
        self.assertFalse(self.app._radial_act("radio"))                # not in the ring: nothing
        self.app.settings.d["radial_items"] = ["coffee"]
        self.assertEqual([i[0] for i in self.app._radial_items()], ["coffee"])
        self.app.settings.d["radial_items"] = []
        self.assertEqual(len(self.app._radial_items()), len(radial_ui.WEDGES))

    def test_order_is_the_players_and_old_lists_still_read(self):
        from companion.radial_ui import ring_order, ring_value
        rows = ring_order(["weigh", "-radio", "cb_police"], radial_ui.ACTIONS)
        self.assertEqual(rows[:3], [("weigh", True), ("radio", False), ("cb_police", True)])
        self.assertEqual(len(rows), len(radial_ui.ACTIONS))                 # the rest after, not shown
        self.assertEqual(ring_value(rows)[:3], ["weigh", "-radio", "cb_police"])
        probe_dashboard.state["data"] = {"truck.speed": 0.0}
        self.app.settings.d["radial_x_items"] = ["weigh", "-radio", "cb_police"]
        self.assertEqual([i[0] for i in self.app._radial_actions()], ["weigh", "cb_police"])

    def test_the_settings_field_cleans_an_order(self):
        from companion import settings_schema as ss
        from companion.settings_store import clean
        f = next(x for x in ss.by_id()["radial_x"].fields if x.kind == "order")
        v = clean(f, ["radio", "bogus", "-weigh", "shop", "radio"])     # 2026-11-10: "shop" retired - cleaned out
        self.assertEqual(v[:2], ["radio", "-weigh"])
        self.assertEqual(sorted(w.lstrip("-") for w in v), sorted(radial_ui.ACTIONS))
        self.assertIsNone(clean(f, "radio"))

    def test_motioncab_seat_only_when_installed_and_presses_its_key(self):
        probe_dashboard.state["data"] = {"truck.speed": 0.0}
        self.app.settings.set("radial_x_items", ["mc_seat"])   # 0.74.23.33: no longer in the default ring
        self.app._motioncab_seat_key = lambda: None
        self.assertNotIn("mc_seat", [i[0] for i in self.app._radial_actions()])
        self.app._motioncab_seat_key = lambda: ""
        seat = {i[0]: i for i in self.app._radial_actions()}["mc_seat"]
        self.assertEqual((seat[3], seat[2]), (False, "ra_mc_nokey"))
        self.app._motioncab_seat_key = lambda: "pageup"
        pressed = []
        with mock.patch("companion.hotkey.send_key", side_effect=lambda k: pressed.append(k) or True):
            self.assertTrue(self.app._radial_act("mc_seat"))
        self.assertEqual(pressed, ["pageup"])

    def test_motioncab_key_is_read_from_its_spf_settings(self):
        import json
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as td:
            probe = Path(td) / "SPFProbe"
            mc = Path(td) / "MotionCab" / "config"
            probe.mkdir()
            mc.mkdir(parents=True)
            (mc / "settings.json").write_text(json.dumps({"keybinds": {"MotionCab.CabinWalk": {"stand_sit": {
                "bindings": [{"key": "KEY_PAGEUP"}]}}}}))
            with mock.patch("companion.autostart.find_probe_dir", return_value=probe):
                self.assertEqual(self.app._motioncab_seat_key(), "pgup")
            # 0.74.25.54 (the maintainer's MotionCab: its cabin walk off, its key did nothing) - MotionCab's walk stays, it is
            # switched on (game closed); with the game running the player is told once
            (mc / "settings.json").write_text(json.dumps({
                "settings": {"manual": {"cabin_walk": {"enabled": False, "require_parking_brake": True}}},
                "keybinds": {"MotionCab.CabinWalk": {"stand_sit": {"bindings": [{"key": "KEY_PAGEUP"}]}}}}))
            self.app._mc_key_cache = None
            self.app.toasts = []
            self.app._toast = lambda *a: self.app.toasts.append(a)
            with mock.patch("companion.autostart.find_probe_dir", return_value=probe), \
                    mock.patch("companion.autostart.game_running", return_value=True):
                self.assertEqual(self.app._motioncab_seat_key(), "pgup")
            self.assertEqual(len(self.app.toasts), 1)
            self.assertFalse(json.loads((mc / "settings.json").read_text())["settings"]["manual"]["cabin_walk"]["enabled"])
            self.app._mc_key_cache = None
            with mock.patch("companion.autostart.find_probe_dir", return_value=probe), \
                    mock.patch("companion.autostart.game_running", return_value=False):
                self.assertEqual(self.app._motioncab_seat_key(), "pgup")
            self.assertTrue(json.loads((mc / "settings.json").read_text())["settings"]["manual"]["cabin_walk"]["enabled"])


if __name__ == "__main__":
    unittest.main()
