"""0.73.20: the probe's jolt count -> the driver's reaction (desktop_ui._bump_tick)."""
import types
import unittest
from unittest import mock

from companion.app_settings import DEFAULTS
from companion.desktop_ui import DesktopApp


class S:
    def __init__(self, **kw):
        self.d = kw

    def get(self, k):
        return self.d.get(k, DEFAULTS.get(k))


def app(**kw):
    a = types.SimpleNamespace(settings=S(**kw), played=[], logs=[])
    a.announcer = types.SimpleNamespace(play=lambda names: a.played.append(names))
    a._log = a.logs.append
    a._bump_tick = DesktopApp._bump_tick.__get__(a)
    return a


class BumpTickTests(unittest.TestCase):
    def test_hard_jolt_often_said_rough_rarely_and_not_twice_in_3_min(self):
        a = app()
        with mock.patch("random.random", return_value=0.5), mock.patch("time.monotonic", return_value=1000.0):
            a._bump_tick({"world.bumps": 0, "world.bumps_hard": 0})
            a._bump_tick({"world.bumps": 1, "world.bumps_hard": 0, "world.bump_last": 4.0})   # rough: 25 % -> no
            self.assertEqual(a.played, [])
            a._bump_tick({"world.bumps": 2, "world.bumps_hard": 1, "world.bump_last": 7.5})   # hard: 70 % -> yes
            self.assertEqual(a.played, [["react_bump_hard"]])
            a._bump_tick({"world.bumps": 3, "world.bumps_hard": 2, "world.bump_last": 8.0})   # within 3 min
            self.assertEqual(len(a.played), 1)
        self.assertEqual(len(a.logs), 3)                                                  # every jolt in the log

    def test_switch_off(self):
        a = app(driver_react_bumps=False)
        with mock.patch("random.random", return_value=0.0):
            a._bump_tick({"world.bumps": 0, "world.bumps_hard": 0})
            a._bump_tick({"world.bumps": 1, "world.bumps_hard": 1})
        self.assertEqual(a.played, [])


if __name__ == "__main__":
    unittest.main()
