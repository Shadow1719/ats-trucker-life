"""2026-11-10 (the maintainer: "am folosit tasta veche (3) de cumparaturi, si cheltuielile au fost puse in pending. asta e un
dinozaur vechi"; earlier the same evening "a facut cumparaturi in mijlocul desertului"): the old shopping key is gone - a
"shop" event from the core (the key, the ring, the phone, the shop menu's clicks) buys nothing by itself any more. The
shop is the door's [F] Shop and its menu."""
import threading
import types
import unittest
from unittest import mock

from companion import keybinds, phone_web, probe_dashboard, radial_plan, radial_ui, settings_schema
from companion.actions_needs import NeedsActionsMixin


class Session:
    def __init__(self):
        self._lock = threading.Lock()
        self.counts, self.event_counts, self.last_events, self.runs = {}, {}, {}, []

    def run_trigger(self, name, ctx):
        self.runs.append((name, ctx))


class App(NeedsActionsMixin):
    def __init__(self):
        self.logs, self.toasts = [], []
        self.settings = {"shop_key": True, "shop_cooldown_min": 120}
        self.needs = types.SimpleNamespace(config=types.SimpleNamespace(auto_use=True))

    def t(self, k, **kw):
        return k

    def _toast(self, text, *a, **kw):
        self.toasts.append(text)

    def _log(self, text):
        self.logs.append(text)

    def _needs_restock(self, reason):
        return {}


class ShopKeyRetiredTests(unittest.TestCase):
    def test_a_shop_event_buys_nothing(self):
        s = Session()
        with mock.patch.object(probe_dashboard, "session", s):
            app = App()
            d = {"truck.world.placement": [-37836.4, 74.0, -26517.6], "truck.speed": 0.0, "game.time": 56422}
            app._shop_tick(d)
            s.event_counts["spf.shop"] = 1                  # his key 3 at 21:40:34
            app._shop_tick(d)
        self.assertEqual(s.runs, [])
        self.assertEqual(app.toasts, [])

    def test_no_key_no_ring_item_no_phone_button(self):
        self.assertNotIn("Shop", {g for g, *_ in keybinds.ACTIONS})
        self.assertNotIn("shop", radial_ui.ACTIONS)
        self.assertNotIn("shop", settings_schema.RADIAL_ACTIONS)
        self.assertNotIn("shop", radial_plan.FOOT)
        self.assertNotIn("shop", phone_web.ACTIONS)


if __name__ == "__main__":
    unittest.main()
