"""0.74.25.76 (wind_ui.py): the trees' sway follows the real wind - Beaufort steps to the game's wind types 0 / 1 / 2 / 4
(3 looked still in the maintainer's test, never sent), sent only on a change or a new game connection, the game's own back
when switched off."""
import unittest
from unittest import mock

from companion import probe_dashboard, wind_ui


class Host(wind_ui.WindMixin):
    def __init__(self):
        self.settings = {"wx_source": "live", "wx_sway": True}
        self.live = type("Live", (), {"last": {"wind": 25.0, "gust": 40.0}})()
        self.logs = []

    def _log(self, m):
        self.logs.append(m)


class SwayTests(unittest.TestCase):
    def test_beaufort_steps(self):
        self.assertIsNone(wind_ui.sway_level(None))
        self.assertEqual([wind_ui.sway_level(k) for k in (0, 5.9, 6, 19.9, 20, 38.9, 39, 90)], [0, 0, 1, 1, 2, 2, 4, 4])
        self.assertEqual(wind_ui.sway_level(15, gust=62), 4)            # a gale's gusts
        self.assertNotIn(3, [wind_ui.sway_level(k) for k in range(0, 120)])

    def test_sent_on_change_again_after_reconnect_and_restored_when_off(self):
        h, sent = Host(), []
        state = {"connected": True}
        with mock.patch.object(probe_dashboard, "state", state), \
                mock.patch.object(probe_dashboard, "send_command", lambda c: sent.append(c) or True):
            h._sway_tick()
            h._sway_tick()                                               # nothing new: nothing sent
            self.assertEqual(sent, ["WINDTYPE 2"])
            h.live.last = {"wind": 45.0}
            h._sway_tick()
            self.assertEqual(sent[-1], "WINDTYPE 4")
            state["connected"] = False
            h._sway_tick()
            state["connected"] = True
            h._sway_tick()                                               # a new game: sent again
            self.assertEqual(sent[-1], "WINDTYPE 4")
            self.assertEqual(len(sent), 3)
            h.settings["wx_sway"] = False
            h._sway_tick()
            h._sway_tick()
            self.assertEqual(sent[-1], "WINDTYPE restore")
            self.assertEqual(len(sent), 4)

    def test_nothing_without_live_weather(self):
        h, sent = Host(), []
        h.settings["wx_source"] = "app"
        with mock.patch.object(probe_dashboard, "state", {"connected": True}), \
                mock.patch.object(probe_dashboard, "send_command", lambda c: sent.append(c) or True):
            h._sway_tick()
        self.assertEqual(sent, [])


if __name__ == "__main__":
    unittest.main()
