"""0.74.26 (the maintainer's Base test: "no prompt, I cannot get out of the cab"): Base's own cab points (cab_door.py)."""
import unittest
from unittest import mock

from companion import cab_door, probe_dashboard


class FakeRoot:
    def after(self, ms, fn=None):
        if fn:
            fn()


class App(cab_door.CabDoorMixin):
    def __init__(self, mc_key="pageup"):
        self.settings = {"cam_motioncab": True}
        self.root, self.logs, self.toasts, self._mc_key = FakeRoot(), [], [], mc_key

    def _motioncab_seat_key(self):
        return self._mc_key

    def t(self, key, **kw):
        return key

    def _log(self, text):
        self.logs.append(text)

    def _toast(self, text, *a):
        self.toasts.append(text)


class CabDoorTests(unittest.TestCase):
    def setUp(self):
        self.sent = []
        p = mock.patch.object(probe_dashboard, "send_command", side_effect=lambda c: self.sent.append(c) or True)
        p.start()
        self.addCleanup(p.stop)

    def state(self, speed=0.0, brake=True):
        return mock.patch.dict(probe_dashboard.state, {"connected": True, "data": {"truck.speed": speed,
                                                                                    "truck.brake.parking": brake}})

    def test_the_points_follow_motioncab(self):
        a = App()
        self.assertEqual([p[0] for p in a._door_points()], ["door", "get_up"])
        a._mc_standing = True
        self.assertEqual([p[0] for p in a._door_points()], ["door", "seat"])
        self.assertEqual([p[0] for p in App(mc_key="")._door_points()], ["door"])

    def test_the_points_reach_the_core_once(self):
        a = App()
        with self.state():
            a._door_tick()
            a._door_tick()
        self.assertEqual(sum(c.startswith("KITCHEN points door|kit_door|") for c in self.sent), 1)

    def test_the_kitchen_addon_owns_it_in_the_dev_app(self):
        a = App()
        a._kit_tick = lambda: None
        with self.state():
            a._door_tick()
        self.assertEqual(self.sent, [])
        self.assertFalse(a.door_key_live())

    def test_get_out_only_stopped_with_the_brake(self):
        a = App()
        with self.state(speed=12.0):
            a._door_exit()
        self.assertEqual(a.toasts, ["kit_door_stop"])
        self.assertFalse(any(c.startswith("WALK start") for c in self.sent))
        with self.state():
            a._door_exit()
        self.assertTrue(any(c.startswith("WALK start 1.75 1.40 75.0 1 1 1 3.0") for c in self.sent))

    def test_the_walk_state_sets_walking(self):
        a = App()
        with mock.patch.dict(probe_dashboard.state, {"walk_state": {"at": 1, "state": "walking"}}):
            a._door_walk_state()
        self.assertTrue(a._walking)
        with mock.patch.dict(probe_dashboard.state, {"walk_state": {"at": 2, "state": "in_cab"}}):
            a._door_walk_state()
        self.assertFalse(a._walking)


if __name__ == "__main__":
    unittest.main()
