"""0.74.25.55: the shop doors near the truck -> the core (SHOPDOORS), and its [F] Shop event back."""
import json
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from companion import probe_dashboard, shop_ui
from companion.shop_doors import DATA, ShopDoors, command


class DoorsTests(unittest.TestCase):
    def test_the_shipped_file_loads(self):
        doors = ShopDoors(DATA)
        self.assertGreater(len(doors.doors), 1000)
        x, y, z, nx, nz = doors.doors[0]
        self.assertAlmostEqual(nx * nx + nz * nz, 1.0, delta=0.2)          # a direction on the ground

    def test_near_is_the_nearest_within_the_radius(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "d.json"
            p.write_text(json.dumps({"doors": [[0, 1, 0, 0, 1], [900, 1, 0, 1, 0], [5000, 1, 0, 1, 0], [-100, 1, 40, 0, -1]]}))
            doors = ShopDoors(p)
        got = doors.near(10.0, 0.0)
        self.assertEqual([n for n, _d in got], [0, 3, 1])                   # 5 km away is left out
        self.assertEqual(doors.near(None, 0.0), [])
        self.assertEqual(command(got[:1]), "SHOPDOORS 0,0.00,1.00,0.00,0.000,1.000")
        self.assertEqual(command([]), "SHOPDOORS ")


class App(shop_ui.ShopMixin):
    def __init__(self):
        self.settings = {}
        self.logs, self.toasts, self.opened = [], [], []

    def t(self, key, **kw):
        return key

    def _log(self, m):
        self.logs.append(m)

    def _toast(self, *a):
        self.toasts.append(a)


class MixinTests(unittest.TestCase):
    def test_doors_sent_when_they_change_and_f_opens_the_shop(self):
        app = App()
        sent, triggers = [], []
        sess = SimpleNamespace(_lock=threading.Lock(), last_events={}, run_trigger=lambda n, x: triggers.append((n, x)))
        with mock.patch.object(probe_dashboard, "send_command", side_effect=lambda c: sent.append(c) or True), \
                mock.patch.object(probe_dashboard, "session", sess), \
                mock.patch.dict(probe_dashboard.state, {"connected": True, "data": {}}):
            app._shopd = ShopDoors.__new__(ShopDoors)
            app._shopd.doors, app._shopd.cell = [(0.0, 1.0, 0.0, 0.0, 1.0)], 2000.0
            app._shopd.grid = {(0, 0): [0]}
            app._shop_doors_tick({"truck.world.placement": [5.0, 1.0, 5.0]})
            doors = lambda: [c for c in sent if c.startswith("SHOPDOORS")]    # noqa: E731
            self.assertEqual(doors(), ["SHOPDOORS 0,0.00,1.00,0.00,0.000,1.000"])
            self.assertIn("CABANIM 1", sent)                                   # 0.74.25.58: climbing in, on
            app._shopd_at = 0.0
            app._shop_doors_tick({"truck.world.placement": [6.0, 1.0, 5.0]})
            self.assertEqual(len(doors()), 1)                                  # the same set: not again
            sess.last_events["spf.shop_door"] = {"i": 0, "d": 1.2}
            app._shopd_at = 0.0
            app._shop_doors_tick({"truck.world.placement": [6.0, 1.0, 5.0]})
            self.assertEqual(triggers, [("shop", {"shop.reason": "door"})])
            app._shopd_at = 0.0
            app._shop_doors_tick({"truck.world.placement": [6.0, 1.0, 5.0]})
            self.assertEqual(len(triggers), 1)                                 # one F = one visit


if __name__ == "__main__":
    unittest.main()
