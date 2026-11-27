"""2026-11-09: refuel on foot: the data, the nozzle per station, the charge at the end, the cab's refuel undone only where the walk can do it."""
import time
import unittest
from pathlib import Path
from unittest import mock

from . import foot_fuel, foot_fuel_ui, probe_dashboard
from companion.core_src import core_source   # 2026-11-10: the core with its cut-out blocks


class Data(unittest.TestCase):
    def test_pumps_are_shipped_and_near_works(self):
        p = foot_fuel.Pumps()
        self.assertGreater(len(p.rows), 5000)
        r = p.rows[0]
        self.assertEqual(p.near(r[0], r[2], 5)[0], r)
        self.assertEqual(p.near(float("nan"), 0), [])
        self.assertEqual(p.near(None, 0), [])

    def test_every_filler_is_on_the_left(self):
        """"dreapta oricum NU ne intereseaza\""""
        f = foot_fuel.Fillers()
        self.assertGreater(len(f.trucks), 15)
        for name, t in f.trucks.items():
            self.assertLess(t["d"][0], 0, name)
            for k, a in t["acc"].items():
                self.assertLess(a[0], 0, (name, k))

    def test_the_mounted_accessory_wins_a_tank_before_a_sideskirt(self):
        f = foot_fuel.Fillers()
        f.trucks = {"x.y": {"d": [-1, 1, 0], "r": 2.0, "acc": {"sideskirt/s": [-1, 1, 5], "tank/t": [-1, 1, 7]}}}
        self.assertEqual(f.filler("vehicle.x.y"), (-1, 1, 0, 2.0))
        self.assertEqual(f.filler("vehicle.x.y", ["sideskirt/s"])[2], 5)
        self.assertEqual(f.filler("vehicle.x.y", ["sideskirt/s", "tank/t"])[2], 7)
        self.assertIsNone(f.filler("vehicle.mod.truck"))

    def test_one_station_always_the_same_nozzle(self):
        self.assertEqual(foot_fuel.nozzle_for(None, 100.0, 200.0), foot_fuel.nozzle_for("independent", 100.0, 200.0))
        self.assertEqual(foot_fuel.nozzle_for("Hearts", 1.0, 2.0), foot_fuel.nozzle_for("Hearts", 900.0, 5.0))
        self.assertIn(foot_fuel.nozzle_for("Chemron", 0, 0)[0], "abc")

    def test_money(self):
        self.assertEqual(foot_fuel.cost_cents(100, 1.5), 15000)
        self.assertEqual(foot_fuel.cost_cents(-5, 1.5), 0)

    def test_the_layers_are_shipped(self):
        d = Path(__file__).parent / "assets" / "needs"
        for v in "abc":
            for m in ("cloth", "skin", "rubber", "metal"):
                self.assertTrue((d / f"nozzle_{v}_{m}.png").is_file(), (v, m))


class Session:
    def __init__(self):
        import threading
        self._lock = threading.Lock()
        self.last_events = {}


class App(foot_fuel_ui.FootFuelMixin):
    def _door_tick(self):
        """the walk addon is here"""

    def __init__(self):
        self.settings = {"foot_on": True}
        self.logs, self.toasts, self.expenses, self.shown = [], [], [], []
        self._ow_credits = []

    def _log(self, s):
        self.logs.append(s)

    def t(self, k, **kw):
        return k

    def _toast(self, *a):
        self.toasts.append(a)

    def _ow_expense(self, *a):
        self.expenses.append(a)

    def pump_show(self, *a):
        self.shown.append(a)
        return True


class Flow(unittest.TestCase):
    def setUp(self):
        self.app, self.sess, self.sent = App(), Session(), []
        for p in (mock.patch.object(probe_dashboard, "session", self.sess),
                  mock.patch.object(probe_dashboard, "send_command", lambda line: self.sent.append(line) or True),
                  mock.patch.object(probe_dashboard, "multiplayer", lambda: False),
                  mock.patch.dict(probe_dashboard.state, {"connected": True, "data": {"game.time": 1000}})):
            p.start()
            self.addCleanup(p.stop)
        self.app._foot_init()

    def fire(self, name, **ev):
        self.sess.last_events[f"spf.{name}"] = ev
        self.app._foot_events()

    def test_off_sends_off_and_no_pumps(self):
        self.app.settings["foot_on"] = False
        self.app._foot_tick({"truck.world.placement": [0, 0, 0]})
        self.assertIn("FOOT on 0", self.sent)
        self.assertFalse([x for x in self.sent if x.startswith("FOOT pumps")])

    def test_no_walk_no_block_the_game_keeps_its_enter(self):
        self.app.settings["door_exit_on"] = False
        self.app._foot_tick({})
        self.assertIn("FOOT on 0", self.sent)

    def test_an_electric_truck_keeps_the_games_charger(self):
        self.app._foot_tick({"truck.id": "vehicle.volvo.vnr_e"})
        self.assertIn("FOOT on 0", self.sent)

    def test_the_games_own_price_is_the_charge(self):
        self.fire("foot_zone", price=1.5, blocked=1)
        self.assertTrue(self.app.toasts)
        self.fire("foot_pick", pump=0)
        self.fire("foot_put", litres=100.0, walk_ended=0)
        self.assertEqual(self.app.expenses[0][1], 15000)

    def test_the_engine_a_warning_once_and_a_very_rare_fine(self):
        probe_dashboard.state["data"]["truck.engine.enabled"] = True
        self.app.settings.update({"foot_fine_odds": 150, "foot_fine_usd": 200})
        self.fire("foot_pick", pump=0)
        self.fire("foot_fill")
        self.fire("foot_fill")
        self.assertEqual(len([t for t in self.app.toasts if t[0] == "foot_engine"]), 1)
        with mock.patch.object(foot_fuel_ui.random, "randrange", lambda n: 7):
            self.fire("foot_put", litres=0.0, walk_ended=0)
        self.assertEqual(self.app.expenses, [])                  # the usual case: only the warning
        self.fire("foot_fill")
        with mock.patch.object(foot_fuel_ui.random, "randrange", lambda n: 0):
            self.fire("foot_put", litres=0.0, walk_ended=0)
        self.assertEqual(self.app.expenses[0][:2], ("fines", 20000))

    def test_engine_off_no_warning_no_fine(self):
        probe_dashboard.state["data"]["truck.engine.enabled"] = False
        self.fire("foot_fill")
        with mock.patch.object(foot_fuel_ui.random, "randrange", lambda n: 0):
            self.fire("foot_put", litres=0.0, walk_ended=0)
        self.assertEqual(self.app.expenses, [])
        self.assertEqual(self.app.toasts, [])

    def test_the_marker_is_a_switch(self):
        self.app._foot_tick({})
        self.assertIn("FOOT marker 0", self.sent)
        self.app.settings["foot_marker"] = True
        self.app._foot_at = 0
        self.app._foot_tick({})
        self.assertIn("FOOT marker 1", self.sent)

    def test_near_pumps_go_with_the_nozzle(self):
        r = self.app._foot_pumps.rows[100]
        self.app._foot_tick({"truck.id": "vehicle.peterbilt.579", "truck.speed": 0, "truck.world.placement": [r[0], r[1], r[2]]})
        self.assertTrue([x for x in self.sent if x.startswith("FOOT pumps ")])
        self.assertTrue([x for x in self.sent if x.startswith("FOOT nozzle ")])
        self.assertTrue([x for x in self.sent if x.startswith("FOOT filler -")])
        self.assertGreater(self.app._foot_near, 0)

    def test_a_mod_truck_has_no_filler_the_core_takes_the_wheels(self):
        self.app._foot_tick({"truck.id": "vehicle.mod.truck", "truck.speed": 0})
        self.assertIn("FOOT filler none", self.sent)

    def test_put_back_charges_and_shows_the_card_and_moves_no_clock(self):
        self.fire("foot_pick", pump=0)
        self.assertTrue(self.app._foot_holding)
        self.assertTrue(self.app.foot_defer_card("Hearts", {"points": 5}, 10.0))
        self.assertTrue(self.app.foot_defer_card("Hearts", {"points": 7}, 5.0))
        self.assertEqual(self.app.shown, [])
        self.fire("foot_put", litres=550.0, walk_ended=0)
        self.assertFalse(self.app._foot_holding)
        self.assertEqual(self.app.expenses[0][0], "fuel")
        self.assertGreater(self.app.expenses[0][1], 0)
        self.assertFalse([x for x in self.sent if "skip" in x.lower()])    # "timpul petrecut FIZIC la pompa e suficient"
        self.assertEqual(self.app.shown, [("Hearts", {"points": 7}, 15.0)])
        self.assertTrue(self.app.foot_refuel_is_ours())

    def test_nothing_taken_nothing_charged(self):
        self.fire("foot_pick", pump=0)
        self.fire("foot_put", litres=0.0, walk_ended=0)
        self.assertEqual(self.app.expenses, [])

    def test_the_same_event_counts_once(self):
        self.fire("foot_pick", pump=0)
        self.fire("foot_put", litres=100.0, walk_ended=0)
        self.app._foot_events()
        self.assertEqual(len(self.app.expenses), 1)

    def test_the_game_still_starting_is_not_a_refused_write(self):
        self.fire("foot_fail", why="no vehicle seen yet (enter the world after the core starts)")
        self.assertFalse(self.app._foot_broken)

    def test_a_refused_write_turns_it_off_and_the_game_keeps_its_refuel(self):
        self.fire("foot_fail", why="no vehicle's tank matches")
        self.assertIn("FOOT on 0", self.sent)
        self.assertTrue(self.app.toasts)


class CoreText(unittest.TestCase):
    """The core cannot run here: its promises are held in text."""

    def test_the_core(self):
        src = (Path(__file__).parents[1] / "tools" / "spf-probe" / "foot_fuel.hpp").read_text(encoding="utf-8")
        self.assertIn("Pick up the nozzle", src)
        self.assertIn("Put the nozzle back", src)
        self.assertIn("The hose ends here", src)
        self.assertIn("if (g_tex.t[0]) let_go(ui);", src)       # "se unload textura"
        self.assertIn("turned off with the nozzle in hand", src)
        self.assertIn("40 53 48 83 EC 20 48 8B 99 B0 00 00 00 B2 01 48 8B CB F3 0F 11 4B 2C E8", src)   # the station's Enter, 1.61 + 1.62
        self.assertIn("if (b) {", src)                         # blocked: the game's function is not called
        plugin = core_source()
        self.assertIn("if (footfuel::holding()) prompt = 0;", plugin)   # not into the cab with it
        self.assertIn("footfuel::limit(&n.x, &n.z, now);", plugin)


if __name__ == "__main__":
    unittest.main()
