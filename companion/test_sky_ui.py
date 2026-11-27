"""2026-11-10 (the maintainer: "verifica si vremea. inca mai are jump-uri"): his log - nice weather all session, a weather mod
with ~30 nice variations; the game picked 17 / 10 / 28 itself and the app "gave it back" 255 times ("Sky: variation
28 -> 5 over 5 game min (the game again)"), re-sending the same fade every ~46 s. Regression tests for the skies tick."""
import unittest
from unittest import mock

from companion import sky_ui
from companion.sky_ui import SkiesMixin, sky_is_ours, sky_resend

IDX, PAIRS, FADE = 10, 7, 4                     # his build: storm skies from 10, 7 pairs, 4 funnel steps
OURS = range(IDX, IDX + 2 * PAIRS + PAIRS * FADE)   # 10..51


class Settings(dict):
    def set(self, k, v):
        self[k] = v


class Clock:
    def __init__(self):
        self.t = 1000.0

    def monotonic(self):
        return self.t


class FakeApp(SkiesMixin):
    def __init__(self, nice_max=32):
        self.settings = Settings(sky_index=IDX, sky_pairs=PAIRS, sky_fade=FADE)
        self.logs = []
        self._nice_min = 7                      # read already (no background thread in the tests)
        self._nice_max = nice_max

    def _log(self, line):
        self.logs.append(line)

    def _dbg_wx_now(self):
        return None


class SkyTickTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.sent = []
        p1 = mock.patch.object(sky_ui.time, "monotonic", self.clock.monotonic)
        p2 = mock.patch.object(sky_ui.probe_dashboard, "send_command", self._send)
        p1.start()
        p2.start()
        self.addCleanup(p1.stop)
        self.addCleanup(p2.stop)

    def _send(self, cmd):
        self.sent.append(cmd)
        return True

    def tick(self, app, cur, bad=0, dt=10.0):
        self.clock.t += dt
        app._sky_tick({"world.skyvar": cur, "world.weather_bad": bad})

    def test_his_pattern_game_picks_in_nice_weather_no_send(self):
        app = FakeApp()
        for cur in (3, 17, 17, 10, 28, 28, 5, 12, 29, 0):
            self.tick(app, cur, dt=50.0)
        self.assertEqual(self.sent, [])

    def test_our_storm_sky_given_back_once_when_the_rain_stops(self):
        app = FakeApp()
        self.tick(app, 3, bad=1)                         # rain, the game's own sky 3
        app._tstorm_until = self.clock.t + 3600          # a severe thunderstorm warning
        self.tick(app, 3, bad=1)
        self.assertEqual(len(self.sent), 1)
        ours_a = IDX + 2 * (app._sky_pair % PAIRS)
        self.assertEqual(self.sent[0], f"SKY var {ours_a}")
        self.tick(app, ours_a, bad=1)                    # it is on screen
        app._tstorm_until = 0
        self.tick(app, ours_a, bad=0)                    # the rain stopped: our sky goes back to 3
        self.assertEqual(self.sent[1:], ["SKY fade 3 5"])
        for _ in range(5):                               # no blend in an unchanged weather: the readback stays
            self.tick(app, ours_a, bad=0, dt=46.0)
        self.assertEqual(len(self.sent), 2, self.sent)   # one send per game variation, not one every ~46 s
        self.tick(app, 3, bad=0)                         # the game's next swap lands on it
        self.assertFalse(app._sky_held)
        for cur in (17, 28, 10):                         # afterwards the game's own picks are left alone
            self.tick(app, cur, dt=50.0)
        self.assertEqual(len(self.sent), 2, self.sent)

    def test_restart_while_held_index_no_nice_profile_has(self):
        app = FakeApp(nice_max=32)                       # a fresh app: nothing held
        self.tick(app, 40)
        self.assertEqual(len(self.sent), 1)
        self.assertTrue(self.sent[0].startswith("SKY fade "))
        self.assertLess(int(self.sent[0].split()[2]), 7)

    def test_restart_nice_max_unknown_left_to_the_game(self):
        app = FakeApp(nice_max=None)
        self.tick(app, 40)
        self.assertEqual(self.sent, [])

    def test_rain_with_our_index_not_held_is_still_given_back(self):
        app = FakeApp()                                  # a high nice index carried into the rain shows our picture
        self.tick(app, 28, bad=1)
        self.assertEqual(self.sent, ["SKY fade 2 5"])    # TEMPLATE, no earlier sky known
        self.tick(app, 28, bad=1, dt=60.0)
        self.assertEqual(len(self.sent), 1)


class PureTest(unittest.TestCase):
    def test_sky_is_ours(self):
        self.assertFalse(sky_is_ours(17, OURS, False, 32))
        self.assertTrue(sky_is_ours(17, OURS, True, 32))
        self.assertTrue(sky_is_ours(40, OURS, False, 32))
        self.assertFalse(sky_is_ours(40, OURS, False, None))
        self.assertFalse(sky_is_ours(5, OURS, True, 32))

    def test_sky_resend(self):
        self.assertFalse(sky_resend(5, 28, 5, 28))
        self.assertTrue(sky_resend(5, 29, 5, 28))       # the game swapped meanwhile: once more
        self.assertTrue(sky_resend(6, 28, 5, 28))
        self.assertTrue(sky_resend(5, 28, None, None))


if __name__ == "__main__":
    unittest.main()
