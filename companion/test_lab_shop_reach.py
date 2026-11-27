"""dev 2026-11-07 LAB (the maintainer: "Sa repari/construiesti si mersul la magazin"): without the walk physics the walk is held
within 25 m of the truck (his 0.9.51 report: "you don't even reach the gas station's building") - the core lets it
reach a station's shop door (core 0.9.69 WALK reachdoor)."""
import unittest
from pathlib import Path
from unittest import mock

from companion import probe_dashboard, shop_ui
from companion.core_src import core_source   # 2026-11-10: the core with its cut-out blocks

ROOT = Path(__file__).resolve().parents[1]


class Settings(dict):
    def set(self, k, v):
        self[k] = v


class App(shop_ui.ShopMixin):
    def __init__(self, **s):
        self.settings = Settings(s)
        self.logs = []

    def _log(self, text):
        self.logs.append(text)

    def _shop_door_event(self):
        pass


class ShopReachTests(unittest.TestCase):
    def setUp(self):
        self.sent = []
        for p in (mock.patch.object(probe_dashboard, "send_command", side_effect=lambda l: self.sent.append(l) or True),
                  mock.patch.dict(probe_dashboard.state, {"connected": True})):
            p.start()
            self.addCleanup(p.stop)

    def test_the_walk_may_reach_the_shop_door_lab_or_not(self):
        App(scope_lab=False)._shop_doors_tick({"truck.world.placement": [0.0, 0.0, 0.0]})
        self.assertIn("WALK reachdoor 1", self.sent)

    def test_its_own_switch(self):
        App(scope_lab=True, shop_walk_reach=False)._shop_doors_tick({"truck.world.placement": [0.0, 0.0, 0.0]})
        self.assertIn("WALK reachdoor 0", self.sent)

    def test_core_reaches_the_nearest_door_never_past_the_setting(self):
        src = (ROOT / "tools" / "spf-probe" / "shop_door.hpp").read_text(encoding="ascii")
        self.assertIn("inline double reach_from(double tx, double tz, double cap)", src)
        self.assertIn("if (r <= cap", src)
        plugin = core_source()
        self.assertIn("shopdoor::reach_from(tbox.pos.x, tbox.pos.z, g_walk.cfg.radius)", plugin)
        self.assertIn('line.rfind("WALK reachdoor ", 0) == 0', plugin)


if __name__ == "__main__":
    unittest.main()
