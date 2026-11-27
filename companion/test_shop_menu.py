"""0.74.25.58: the shop menu - the basket, the room in the cab, Pay (money + goods)."""
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

from companion import probe_dashboard, shop_ui
from companion.cab_storage import Storage


class Needs:
    def __init__(self):
        self.storage = Storage.for_cab(None)
        self.mirrored = 0

    def _grid_mirror(self):
        self.mirrored += 1

    def save(self, path):
        pass


class App(shop_ui.ShopMixin):
    def __init__(self):
        self.settings = {}
        self.needs = Needs()
        self.needs_path = None
        self.logs, self.toasts, self.expenses = [], [], []

    def t(self, key, **kw):
        return key

    def _log(self, m):
        self.logs.append(m)

    def _toast(self, *a):
        self.toasts.append(a)

    def _ow_expense(self, cat, cents, reason, gt):
        self.expenses.append((cat, cents))


class ShopMenuTests(unittest.TestCase):
    def setUp(self):
        self.app, self.sent = App(), []
        self.sess = SimpleNamespace(_lock=threading.Lock(), last_events={})
        for p in (mock.patch.object(probe_dashboard, "send_command", side_effect=lambda c: self.sent.append(c) or True),
                  mock.patch.object(probe_dashboard, "session", self.sess),
                  mock.patch.dict(probe_dashboard.state, {"data": {"game.time": 500}})):
            p.start()
            self.addCleanup(p.stop)
        self.clicks = {}

    def click(self, key, n=1):
        self.clicks[key] = self.clicks.get(key, 0) + n
        self.sess.last_events["spf.shop"] = {"seq": 1, "c": dict(self.clicks)}
        self.app._shop_poll()

    def test_open_add_remove_pay(self):
        self.app.shop_open_at_door(3)
        self.assertIn("SHOP open", self.sent)
        self.assertTrue(any(c.startswith("SHOP items ") and "water_bottle|drinks|" in c for c in self.sent))
        self.assertFalse(any("cigarettes|" in c for c in self.sent if c.startswith("SHOP items ")))   # hidden by default
        self.click("add.water_bottle", 2)
        self.click("add.coffee_cup")
        self.click("sub.water_bottle")
        self.assertEqual(self.app._shopm["cart"], {"water_bottle": 1, "coffee_cup": 1})
        self.assertTrue(self.sent[-1].startswith("SHOP sum $4.48"))
        before = self.app.needs.storage.units("water")
        self.click("pay")
        self.assertEqual(self.app.expenses, [("food", 448)])
        self.assertEqual(self.app.needs.storage.units("water"), before + 1)
        self.assertEqual(self.app.needs.mirrored, 1)
        self.assertEqual(self.sent[-1], "SHOP close")
        self.assertIsNone(self.app._shopm)

    def test_no_room_says_so_and_keeps_the_basket(self):
        self.app.shop_menu_open()
        self.click("add.water_pack", 60)                              # far more than a cab holds
        n = self.app._shopm["cart"].get("water_pack", 0)
        self.assertGreater(n, 0)
        self.assertLess(n, 60)
        self.assertEqual(self.app._shopm["msg"], "shopm_no_room")

    def test_close_without_paying_costs_nothing(self):
        self.app.shop_menu_open()
        self.click("add.meal")
        self.click("close")
        self.assertEqual(self.app.expenses, [])
        self.assertEqual(self.sent[-1], "SHOP close")

    def test_without_the_cab_grids_the_door_runs_the_rules(self):
        self.app.needs.storage = None
        triggers = []
        self.sess.run_trigger = lambda n, x: triggers.append(n)
        self.app.shop_open_at_door(1)
        self.assertEqual(triggers, ["shop"])
        self.assertNotIn("SHOP open", self.sent)


if __name__ == "__main__":
    unittest.main()
