"""0.73.33-34: the app's keys first - R short / R held / - and = for the radio, the probe's actions (CB, scale...)."""
import unittest
from unittest import mock

from companion import app_keys, hotkey, probe_dashboard, ui_util
from companion.app_keys import AppKeysMixin, spf_to_key
from companion.app_settings import DEFAULTS
from companion.hotkey import KeyPad
from companion.radio_ui import RadioMixin


class PadTests(unittest.TestCase):
    def test_short_long_and_repeat(self):
        p, st = KeyPad(), {}
        p.feed("next", True, 0.0, st)
        p.feed("next", False, 0.2, st)                       # quick: next station
        p.feed("next", True, 1.0, st)
        p.feed("next", True, 1.5, st)                        # key repeat, not long yet
        p.feed("next", True, 1.9, st)                        # held 0.9 s: long, once
        p.feed("next", True, 2.3, st)
        p.feed("next", False, 2.5, st)                       # no short after a long
        self.assertEqual(p.poll(), [("next", "short"), ("next", "repeat"), ("next", "long")])

    def test_spf_names(self):
        self.assertEqual([spf_to_key(k) for k in ("KEY_4", "KEY_TAB", "KEY_EQUAL", "KEY_BACKSLASH", "BUTTON_3")],
                         ["4", "tab", "=", "\\", None])
        for k in ("4", "tab", "=", "\\", ",", "."):
            self.assertIsNotNone(hotkey.key_to_vk(k), k)


class S(dict):
    def get(self, k, d=None):
        return super().get(k, DEFAULTS.get(k, d))

    def set(self, k, v):
        self[k] = v


class App(AppKeysMixin, RadioMixin):
    def __init__(self, **kw):
        self.settings = S(**kw)
        self.notes, self.logs = [], []
        self._app_keys_read_at = 1e18                        # the keys below, not the real SPF file
        self._app_keys_map = {"4": "CB.report_police", "tab": "Phone.toggle", "\\": "Scale.weigh"}

    def t(self, key, **kw):
        return key

    def _log(self, m):
        self.logs.append(m)

    def _phone_note(self, *a, **k):
        self.notes.append(a)


class ChordTests(unittest.TestCase):
    def test_alt_or_win_held_is_windows_own(self):
        # 0.74.25.5 (the maintainer: "I can't Alt-Tab"): the phone's Tab took Alt+Tab
        from types import SimpleNamespace
        from .hotkey import _chord
        none = SimpleNamespace(GetAsyncKeyState=lambda vk: 0)
        win = SimpleNamespace(GetAsyncKeyState=lambda vk: 0x8000 if vk == 0x5B else 0)
        self.assertTrue(_chord(none, SimpleNamespace(flags=0x20)))
        self.assertTrue(_chord(win, SimpleNamespace(flags=0)))
        self.assertFalse(_chord(none, SimpleNamespace(flags=0)))


class AppKeyTests(unittest.TestCase):
    def setUp(self):
        self.sent = []
        for p in (mock.patch.object(ui_util, "ats_in_front", return_value=True),
                  mock.patch.object(KeyPad, "start", return_value=True),        # no real keyboard hook in tests
                  mock.patch.object(probe_dashboard, "send_command", side_effect=lambda c: self.sent.append(c) or True)):
            p.start()
            self.addCleanup(p.stop)
        # driving: the probe connected, a world on screen, not paused (0.74.22.3: an unknown state is the main menu)
        p = mock.patch.dict(probe_dashboard.state, {"connected": True, "world_loaded": True, "data": {"game.paused": False}})
        p.start()
        self.addCleanup(p.stop)

    def press(self, app, *events):
        app._app_keys_tick()
        for e in events:
            app._app_pad.events.put(e)
        app._app_keys_tick()

    def test_menus_and_pause_leave_the_keys_to_the_game(self):
        # 0.73.91 (the maintainer: typing in the Mod Manager opened the X ring): paused / in a menu = nothing is ours
        app = App(radio_on=True)
        with mock.patch.dict(probe_dashboard.state, {"data": {"game.paused": True}}):
            self.press(app, ("x", "down"), ("4", "short"))
            self.assertEqual(self.sent, [])
            self.assertIsNone(app._app_pad_keys)                         # the hook is not even started
            app._radial_open = True                                      # our own ring paused the game: its keys stay
            app._app_keys_tick()
            self.assertIsNotNone(app._app_pad_keys)

    def test_the_main_menu_leaves_the_keys_to_the_game(self):
        # 0.74.20 (the maintainer: "the app's keys still work in the main menu"): no world loaded = nothing is ours
        app = App(radio_on=True)
        with mock.patch.dict(probe_dashboard.state, {"data": {"game.paused": False}, "world_loaded": False}):
            self.press(app, ("x", "down"), ("4", "short"))
            self.assertEqual(self.sent, [])
            self.assertIsNone(app._app_pad_keys)
        with mock.patch.dict(probe_dashboard.state, {"data": {"game.paused": False}, "world_loaded": True}):
            self.press(app, ("4", "short"))
            self.assertEqual(self.sent, ["KEY CB.report_police"])

    def test_the_main_menu_right_after_the_start_too(self):
        # 0.74.22.3 (the maintainer: "the keys the app holds still do not work - e.g. Backspace", in the game's input wizard
        # right after the start): no world was ever loaded, the probe has no game state yet - nothing is ours
        app = App(radio_on=True)
        with mock.patch.dict(probe_dashboard.state, {"data": {}, "world_loaded": None}):
            self.press(app, ("x", "down"), ("4", "short"))
            self.assertEqual(self.sent, [])
            self.assertIsNone(app._app_pad_keys)

    def test_the_probe_actions_are_swallowed_and_sent(self):
        app = App(radio_on=False)
        self.press(app, ("4", "short"), ("tab", "long"), ("4", "repeat"))
        self.assertEqual(self.sent, ["KEY CB.report_police", "KEY Phone.toggle"])
        self.assertTrue(app._app_pad.swallow["4"] and app._app_pad.swallow["\\"])

    def test_radio_is_off_when_the_game_starts(self):
        # 0.73.89 (the maintainer): off at each game start; switched on in the session it stays on
        app = App(radio_on=True)
        app._radio_game_start(False)
        self.assertTrue(app.settings["radio_on"])                    # no game yet: untouched
        app._radio_game_start(True)                                  # the game came: off
        self.assertFalse(app.settings["radio_on"])
        app.settings["radio_on"] = True                              # the player turns it on
        app._radio_game_start(True)
        self.assertTrue(app.settings["radio_on"])                    # same session: stays on
        app._radio_game_start(False)
        app._radio_game_start(True)                                  # the next game start: off again
        self.assertFalse(app.settings["radio_on"])

    def test_radio_click_beep_and_dial_keys(self):
        # 0.73.88 (the maintainer): a click on / off, a beep at the end of the volume scale, next / previous up the dial
        app = App(radio_on=True, radio_volume=95, radio_vol_step=5, radio_genres="")
        played = []
        app.announcer = type("A", (), {"play": lambda self, names: played.extend(names)})()
        app._radio_key_event("up", "short")
        self.assertEqual(app.settings["radio_volume"], 100)
        self.assertIn("act_radio_beep", played)
        played.clear()
        app._radio_key_event("up", "short")                          # already at the top: beeps again
        self.assertEqual(played, ["act_radio_beep"])
        played.clear()
        app._radio_key_event("next", "long")                         # off: the knob clicks
        self.assertEqual(played, ["act_radio_click"])
        app._radio_key_event("next", "long")                         # on again
        app._radio_key_event("seek_down", "short")
        self.assertEqual((app._radio_next, app._radio_dir), (True, -1))
        app._radio_key_event("next", "short")                        # no genre chosen: up the dial
        self.assertEqual(app._radio_dir, 1)
        app.settings["radio_genres"] = "rock"
        app._radio_key_event("next", "short")                        # genres chosen: the best liked station
        self.assertEqual(app._radio_dir, 0)

    def test_held_r_switches_the_radio_off_and_on(self):
        app = App(radio_on=True)
        self.press(app, ("r", "long"))
        self.assertFalse(app.settings["radio_on"])
        self.assertFalse(app._app_pad.swallow["r"])                 # off: a short R is the game's again
        self.press(app, ("r", "short"), ("r", "long"))
        self.assertTrue(app.settings["radio_on"])
        self.assertFalse(getattr(app, "_radio_next", False))

    def test_volume_steps_limits_and_only_while_on(self):
        app = App(radio_on=True, radio_volume=60)
        self.press(app, ("=", "short"), ("=", "repeat"), ("-", "short"))
        self.assertEqual(app.settings["radio_volume"], 65)
        app = App(radio_on=True, radio_volume=98)
        self.press(app, ("=", "short"))
        self.assertEqual(app.settings["radio_volume"], 100)
        off = App(radio_on=False, radio_volume=60)
        self.press(off, ("=", "short"))
        self.assertEqual(off.settings.get("radio_volume"), 60)
        self.assertFalse(off._app_pad.swallow["="])

    def test_walk_keys_go_to_the_walker_only_while_walking(self):
        app = App(radio_on=False)
        self.press(app, ("w", "down"))
        self.assertFalse(app._app_pad.swallow["w"])                 # driving: W is the game's
        self.assertNotIn("WALK keys 1", self.sent)
        app._walking = True
        self.press(app, ("w", "down"), ("0xa0", "down"))
        self.assertTrue(app._app_pad.swallow["w"] and app._app_pad.swallow["d"])
        self.assertEqual(self.sent[-1], "WALK keys 17")
        self.press(app, ("w", "up"))
        self.assertEqual(self.sent[-1], "WALK keys 16")
        app._walking = False
        self.press(app)
        self.assertEqual(self.sent[-1], "WALK keys 0")
        self.assertFalse(app._app_pad.swallow["w"])

    def test_f_at_a_cab_point_reaches_the_point_not_only_the_walk(self):
        # 0.74.25.5 (the maintainer: "Get up did nothing"): F is also the walk's Get in key - it ate the point's F
        app = App(radio_on=False)
        pressed = []
        app.kitchen_key_live = lambda: True
        app.kitchen_at = lambda: "get_up"
        app.kitchen_key = lambda: "f"
        app.kitchen_key_press = lambda: pressed.append(1)
        self.press(app, ("f", "down"), ("f", "short"), ("f", "up"))
        self.assertEqual(pressed, [1])
        self.assertTrue(app._app_pad.swallow["f"])

    def test_switch_off_leaves_the_probe_keys_to_spf(self):
        app = App(radio_on=False, app_keys_first=False)
        self.press(app, ("4", "short"))
        self.assertEqual(self.sent, [])


class KeyUpDownTests(unittest.TestCase):
    """0.73.53: a key held for the radial menu also reports down / up."""

    def test_down_and_up_only_for_those_keys(self):
        from companion.hotkey import KeyPad
        pad = KeyPad()
        pad.updown = {"z"}
        st = {}
        pad.feed("z", True, 0.0, st)
        pad.feed("z", True, 0.1, st)
        pad.feed("z", False, 0.2, st)
        pad.feed("r", True, 0.0, st)
        pad.feed("r", False, 0.1, st)
        self.assertEqual(pad.poll(), [("z", "down"), ("z", "repeat"), ("z", "short"), ("z", "up"), ("r", "short")])

if __name__ == "__main__":
    unittest.main()
