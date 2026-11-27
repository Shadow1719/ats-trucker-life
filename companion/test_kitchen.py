"""0.74.23.22: the cab kitchen - points from the game's interiors, the key only while you look, the pop-ups, cooking,
the fridge, food going bad, groceries from the shop."""
import threading
import unittest
from unittest import mock

from companion import kitchen_ui as kit, probe_dashboard
from companion.cab_storage import Storage
from companion.needs import DriverNeeds, NeedsConfig

DATA = {"models": {"/m/s860.pmd": {"microwave": {"at": [0.05, 0.3, 0.55], "near": 1.0}}},
        "cabins": {"volvo.vnl2018:s860": "/m/s860.pmd", "volvo.vnl2018:day": "/m/day.pmd"},
        "interiors": {"/def/vehicle/truck/volvo.vnl2018/interior/s860_std.sii": "/m/s860.pmd"}}


class Session:
    def __init__(self):
        self._lock = threading.Lock()
        self.last_events = {}


class App(kit.KitchenMixin):
    def __init__(self):
        self.settings = {}
        self.needs = DriverNeeds(NeedsConfig(grid_storage=True))
        self.needs.set_cabin({"water", "coffee"}, cab="big_sleeper", source="my_truck", key="t1")
        self.needs.save = lambda p: None
        self.needs_path = None
        self.needs.last_time = 1000.0
        self.cab = {"key": "volvo.vnl2018:s860", "model": "volvo.vnl2018", "parts": {"interior": "s860_std"}}
        self._kit_cache = DATA
        self.logs, self.toasts, self.expenses = [], [], []

    def t(self, k, **kw):
        return k

    def _log(self, text):
        self.logs.append(text)

    def _toast(self, *a):
        self.toasts.append(a)

    def _ow_expense(self, cat, cents, reason, gt):
        self.expenses.append((cat, cents, reason))


class Base(unittest.TestCase):
    def setUp(self):
        self.app, self.sess, self.sent = App(), Session(), []
        for p in (mock.patch.object(probe_dashboard, "session", self.sess),
                  mock.patch.object(probe_dashboard, "send_command", lambda line: self.sent.append(line) or True),
                  mock.patch.object(probe_dashboard, "multiplayer", lambda: None),
                  mock.patch.dict(probe_dashboard.state, {"connected": True})):
            p.start()
            self.addCleanup(p.stop)

    def no_food(self):
        st = self.app.needs.storage
        for it in [i for i in st.items if i.kind in ("meal", "home_meal") or kit.KINDS[i.kind].stock == "snacks"]:
            st.remove(it)
        self.app.needs._grid_mirror()

    def empty_fridge(self):
        st = self.app.needs.storage
        for it in [i for i in st.items if i.space == "fridge"]:
            st.remove(it)
        self.app.needs._grid_mirror()

    def finish(self):
        with mock.patch.object(kit, "_now", lambda: kit.time.time() + kit.mw_secs() + 1):
            self.app._kit_tick()

    def look(self, at):
        self.sess.last_events["spf.kitchen"] = {"seq": 1, "at": at}

    def pick(self, i):
        seq = int((self.sess.last_events.get("spf.kitchen_pick") or {}).get("seq") or 0) + 1
        self.sess.last_events["spf.kitchen_pick"] = {"seq": seq, "i": i}
        self.app._kit_pick_tick()


class PointTests(Base):
    def test_only_what_the_cab_really_has(self):
        self.assertEqual(kit.points_for(DATA, "volvo.vnl2018:s860"), [("microwave", 0.05, 0.3, 0.55, 1.0)])
        self.assertEqual(kit.points_for(DATA, "volvo.vnl2018:day"), [])            # inspected: nothing there
        self.assertEqual(kit.points_for(DATA, "mod.truck:big"), [])                 # not inspected: nothing guessed
        self.assertEqual(kit.points_for(DATA, "x:y", "/def/vehicle/truck/volvo.vnl2018/interior/s860_std.sii")[0][0],
                         "microwave")                                               # the interior wins over the cabin

    def test_points_go_to_the_probe_once(self):
        self.app._kit_tick()
        line = next(s for s in self.sent if s.startswith("KITCHEN points"))
        # 2026-11-10 (the maintainer: "trebuie sa fii in picioare sa le poti accesa"): seated, no fridge / microwave
        self.assertNotIn("microwave", line)
        self.app._cab_standing = True
        self.app._kit_tick()
        self.assertIn("microwave|kit_microwave|0.050|0.300|0.550|1.00|0|0", self.sent[-2])
        self.assertIn("	seat|kit_seat|", self.sent[-2])
        self.app._cab_pose = "couch"                                                # sat on the couch: none again
        self.app._kit_tick()
        self.assertNotIn("microwave", self.sent[-2])
        self.app._cab_standing, self.app._cab_pose = False, None
        self.app._kit_tick()
        self.sent.clear()
        self.app._kit_sent = None
        self.app._kit_tick()
        line = next(s for s in self.sent if s.startswith("KITCHEN points"))
        # 0.74.25: our own door and [F] Get up
        self.assertTrue(line.startswith("KITCHEN points door|kit_door|"))
        self.assertIn("\tget_up|kit_get_up|", line)
        self.assertTrue(any(s.startswith("KITCHEN cfg F\t1\t") for s in self.sent))
        n = len(self.sent)
        self.app._kit_tick()
        self.assertEqual(len(self.sent), n)
        self.app.cab = {"key": "volvo.vnl2018:day", "model": "volvo.vnl2018", "parts": {}}
        self.app._kit_tick()
        self.assertNotIn("microwave", self.sent[-2])                              # a daycab: no kitchen
        self.assertIn("get_up", self.sent[-2])                                      # the door and Get up stay

    def test_the_key_is_ours_only_while_you_look(self):
        self.assertFalse(self.app.kitchen_key_live())
        self.look("microwave")
        self.assertTrue(self.app.kitchen_key_live())
        self.app.settings["kitchen_on"] = False
        self.assertFalse(self.app.kitchen_key_live())


class MicrowaveTests(Base):
    """0.74.25.25: cook / heat, then Sit and eat / Put it in the fridge / Throw it away (only when it went bad)."""

    def menu(self):
        return [s for s in self.sent if s.startswith("KITCHEN menu ")][-1]

    def test_cook_then_the_three_options(self):
        self.empty_fridge()
        st = self.app.needs.storage
        st.add("groceries")
        self.look("microwave")
        self.app.kitchen_key_press()
        self.assertIn("kit_cook|1", self.menu())
        self.pick(0)                                                               # cook
        self.assertEqual(len(self.app._kit_groceries()), 0)
        self.assertEqual(self.app._mw_state()["state"], "running")
        self.app.kitchen_key_press()
        self.assertIn("kit_cooking|0", self.menu())                                # running: nothing to pick
        self.app._kit_menu = None
        self.finish()
        self.assertEqual(self.app._mw_state()["state"], "done")
        self.app.kitchen_key_press()
        m = self.menu()
        self.assertIn("kit_sit_eat|1", m)
        self.assertIn("kit_mw_fridge|1", m)
        self.assertIn("kit_mw_throw|0", m)                                         # good food: no bin
        hunger = self.app.needs.level["hunger"] = 80.0
        self.pick(0)                                                               # sit and eat one, hot
        self.assertLess(self.app.needs.level["hunger"], hunger - 50)
        self.assertIn(f"SKIP {kit.EAT_MIN}", self.sent)                            # the fade, the clock on
        self.assertEqual(self.app._mw_state()["n"], kit.PORTIONS - 1)
        self.app.kitchen_key_press()
        self.pick(1)                                                               # the rest into the fridge
        self.assertEqual(len(self.app._kit_portions(cold=True)), kit.PORTIONS - 1)
        self.assertEqual(self.app._mw_state(), {})

    def test_left_in_the_microwave_it_goes_bad_then_only_the_bin(self):
        self.app.needs.storage.add("groceries")
        self.look("microwave")
        self.app.kitchen_key_press()
        self.pick(0)
        self.finish()
        self.app.needs.last_time += kit.OUT_MIN + 1                                # the 2-hour rule
        self.app._kit_food_tick()
        self.app.kitchen_key_press()
        m = self.menu()
        self.assertIn("kit_sit_eat|0", m)
        self.assertIn("kit_mw_throw|1", m)
        self.pick(2)
        self.assertEqual(self.app._mw_state(), {})

    def test_heat_takes_the_oldest_from_the_fridge_by_itself(self):
        self.empty_fridge()
        st = self.app.needs.storage
        out = st._new("home_meal", *st.find_spot("home_meal", only=tuple(s for s in st.spaces if s not in kit.COLD)), 1)
        out.made, out.out_since = 800.0, 990.0
        new = st._new("home_meal", *st.find_spot("home_meal", only=("fridge",)), 1)
        new.made = 950.0
        old = st._new("home_meal", *st.find_spot("home_meal", only=("fridge",)), 1)
        old.made = 900.0
        self.look("microwave")
        self.app.kitchen_key_press()
        self.pick(1)                                                               # heat
        self.assertIsNone(st.by_uid(old.uid))                                      # the fridge's oldest
        self.assertIsNotNone(st.by_uid(new.uid))
        self.assertIsNotNone(st.by_uid(out.uid))
        self.assertEqual(self.app._mw_state()["n"], 1)

    def test_nothing_to_cook_or_heat_is_greyed(self):
        st = self.app.needs.storage
        for it in [i for i in st.items if i.kind in ("meal", "home_meal", "groceries")]:
            st.remove(it)
        self.app.needs._grid_mirror()
        self.look("microwave")
        self.app.kitchen_key_press()
        self.assertIn("kit_cook|0", self.menu())
        self.assertIn("kit_heat_none|0", self.menu())
        self.app.kitchen_key_press()                                               # the key again: closed
        self.assertEqual(self.sent[-1], "KITCHEN close")
        self.assertIsNone(self.app._kit_menu)


class FoodTests(Base):
    """0.74.25.25: food that went bad stays, marked, until thrown away - never eaten."""

    def test_gone_bad_is_kept_and_refused(self):
        st = self.app.needs.storage
        it = st.add("home_meal", prefer_reach=True)
        it.made, it.out_since = 1000.0, 1000.0
        self.app.needs.last_time += kit.OUT_MIN + 1
        self.app._kit_food_tick()
        self.assertTrue(it.spoiled)
        self.assertIn(it, st.items)                                                # not thrown away by itself
        self.assertFalse(self.app.kit_use_own(it))
        self.assertEqual(self.app.toasts[-1][0], "kit_gone_off")

    def test_saved_and_loaded_with_its_times(self):
        st = self.app.needs.storage
        it = st.add("home_meal", prefer_reach=True)
        it.made, it.hot_until, it.out_since, it.spoiled = 1000.0, 1030.0, 1000.0, True
        back = Storage.from_dict(st.to_dict())
        b = next(i for i in back.items if i.kind == "home_meal")
        self.assertEqual((b.made, b.hot_until, b.out_since, b.spoiled), (1000.0, 1030.0, 1000.0, True))


class SitEatTests(Base):
    """0.74.25.25: the couch / bunk and the table; 0.74.25.37: Sit > Eat / Use the laptop (the bed: Sleep too)."""

    def menu(self):
        return [s for s in self.sent if s.startswith("KITCHEN menu ")][-1]

    def test_the_table_takes_the_meal_from_the_fridge_by_itself(self):
        self.no_food()
        st = self.app.needs.storage
        snack = st.add("snack_bar", prefer_reach=True)
        it = st._new("home_meal", *st.find_spot("home_meal", only=("fridge",)), 1)
        it.made, it.hot_until = 1000.0, 1010.0
        hunger = self.app.needs.level["hunger"] = 80.0
        self.look("couch")
        self.assertTrue(self.app.kitchen_key_live())
        self.app.kitchen_key_press()
        self.assertIn("kit_sit_title", self.menu())
        self.assertIn("kit_eat|1", self.menu())
        self.pick(1)                                                               # (Sit is option 0 since 0.74.25.58) Sit > Eat
        self.assertIsNone(st.by_uid(it.uid))                                       # the fridge's meal first
        self.assertIsNotNone(st.by_uid(snack.uid))
        self.assertLess(self.app.needs.level["hunger"], hunger - 50)               # still hot: a full meal
        self.assertIn(f"SKIP {kit.EAT_MIN}", self.sent)

    def test_the_microwave_before_the_fridge_then_a_snack(self):
        self.no_food()
        st = self.app.needs.storage
        cold = st._new("home_meal", *st.find_spot("home_meal", only=("fridge",)), 1)
        cold.made = 1000.0
        self.app._mw = {"state": "done", "n": 1, "kind": "home_meal", "done_at": self.app.needs.last_time}
        self.assertEqual(self.app._kit_food(), "microwave")                        # hot, ready: first
        self.app.kit_sit_eat()
        self.assertIs(self.app._kit_food(), cold)                                  # then the fridge's
        self.app.kit_sit_eat()
        self.assertIsNone(self.app._kit_food())
        snack = st.add("snack_bar", prefer_reach=True)
        self.assertIs(self.app._kit_food(), snack)                                 # no meal: a snack
        self.app.kit_sit_eat()
        self.assertIsNone(st.by_uid(snack.uid))
        self.assertIn(f"SKIP {kit.SNACK_MIN}", self.sent)

    def test_nothing_to_eat_nothing_eaten(self):
        self.no_food()
        self.look("couch")
        self.app.kitchen_key_press()
        self.assertIn("kit_eat|0", self.menu())                                    # greyed
        self.assertIn("kit_use_none|0", self.menu())                               # no laptop in this truck
        self.assertFalse(any(s.startswith("SKIP") for s in self.sent))

    def test_the_bunk_offers_eat_use_and_sleep(self):
        self.no_food()
        slept = []
        self.app._sleep_start = lambda: slept.append(1)
        self.look("bunk")
        self.app.kitchen_key_press()
        m = self.menu()
        self.assertIn("kit_eat|0", m)                                              # nothing to eat
        self.assertIn("kit_sleep|1", m)
        self.pick(3)  # Sit is option 0 since 0.74.25.58
        self.assertEqual(slept, [1])

    def test_use_opens_the_app_on_the_trucks_laptop_or_tablet(self):
        opened = []
        self.app._screen_open = lambda: opened.append(1)
        self.app.cab = dict(self.app.cab, accessories=["toybed/bear", "toytable/notebook"])
        self.look("couch")
        self.app.kitchen_key_press()
        self.assertIn("kit_use_notebook|1", self.menu())
        self.pick(2)  # Sit is option 0 since 0.74.25.58
        self.assertEqual(opened, [1])
        self.app.cab = dict(self.app.cab, accessories=["toyseat/tablet"])
        self.app.kitchen_key_press()
        self.assertIn("kit_use_tablet|1", self.menu())


class FridgeTests(Base):
    """0.74.25.25: the fridge = the inventory with its shelves (0.74.25.39: and the rest of the cab), its door, its hum."""

    def setUp(self):
        super().setUp()
        App._inv_show = lambda app: setattr(app, "_inv_open", True)
        self.addCleanup(lambda: delattr(App, "_inv_show"))
        App._inv_close = lambda app: (setattr(app, "_inv_open", False), app.fridge_closed())
        self.addCleanup(lambda: delattr(App, "_inv_close"))
        self.app._kit_cache = {"models": {"/m/s860.pmd": {"fridge": {"at": [1.1, -0.4, 0.45], "near": 1.3}}},
                               "cabins": {"volvo.vnl2018:s860": "/m/s860.pmd"}}

    def test_open_close_with_its_sounds(self):
        self.look("fridge")
        self.app.kitchen_key_press()
        self.assertEqual(self.app._inv_only, tuple(self.app.needs.storage.spaces))   # the shelves + the cab
        self.assertIn("fridge", self.app._inv_only)
        self.assertTrue(any(s.startswith("SND play") and s.endswith("fridge_open.wav") for s in self.sent))
        self.assertTrue(any(s.startswith("SND hum fridge 1.10 -0.40 -0.45") for s in self.sent))   # z forward for SND
        self.app.kitchen_key_press()                                               # F again: closed
        self.assertIsNone(self.app._inv_only)
        self.assertIn("SND hum fridge off", self.sent)
        self.assertTrue(self.sent[-1].endswith("fridge_close.wav"))

    def test_a_small_sleeper_with_a_fridge_gets_its_shelves(self):
        self.app.needs.set_cabin({"water"}, cab="small_sleeper", source="my_truck", key="t2")
        self.assertNotIn("fridge", self.app.needs.storage.spaces)
        self.look("fridge")
        self.app.kitchen_key_press()
        self.assertIn("fridge", self.app.needs.storage.spaces)


class MarkTests(Base):
    """0.74.25.25: Settings > Debug > CAB POINTS - look at it, Mark: saved for this cab's model, it wins."""

    def test_a_mark_becomes_the_point(self):
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.app.data_dir = tmp.name
        self.assertTrue(self.app.kit_mark_ask("fridge"))
        self.assertEqual(self.sent[-1], "KITCHEN mark")
        self.sess.last_events["spf.kitchen_mark"] = {"eye": [0.6, 0.35, 0.8], "look": [1.0, 0.0, 0.0], "cam": 0}
        kind, model, at = self.app.kit_mark_tick()
        self.assertEqual((kind, model), ("fridge", "/m/s860.pmd"))
        self.assertEqual(at, [round(0.6 + kit.MARK_AHEAD, 3), 0.35, 0.8])
        self.assertIn(("fridge", round(0.6 + kit.MARK_AHEAD, 3), 0.35, 0.8, 1.4), self.app._kit_points())
        self.app._kit_marks_cache = None                                           # read back from the file
        self.assertIn("fridge", self.app._kit_marks()["/m/s860.pmd"])
        self.assertEqual(self.app.kit_marks_forget(), 1)
        self.assertFalse(any(p[0] == "fridge" for p in self.app._kit_points()))


class ShopTests(Base):
    def test_groceries_only_for_a_cab_with_a_microwave(self):
        self.app.settings["kitchen_groceries"] = 1
        self.app._kit_after_shop(1000)
        self.assertEqual(len(self.app._kit_groceries()), 1)
        self.assertEqual(self.app.expenses, [("food", kit.GROCERY_CENTS, "Groceries")])
        self.app._kit_after_shop(1100)                                             # one kept: no more
        self.assertEqual(len(self.app.expenses), 1)
        self.app.cab = {"key": "volvo.vnl2018:day", "model": "volvo.vnl2018", "parts": {}}
        for g in self.app._kit_groceries():
            self.app.needs.storage.remove(g)
        self.app._kit_after_shop(1200)
        self.assertEqual(self.app._kit_groceries(), [])


class CabPointTests(Base):
    """0.74.23.23: the CB radio's switch (the toyhang locator the SiSL CB radio hangs on), options and trims."""
    D = {"models": {"/m/s860.pmd": {"microwave": {"at": [0.05, 0.3, 0.55], "near": 1.0},
                                    "fridge": {"at": [1.1, -0.4, 0.45], "near": 1.3},
                                    "cb": {"at": [0.69, 0.15, -0.57], "near": 1.3}},
                    "/m/sky.pmd": {"fridge": {"at": [1.0, -0.8, 0.6], "near": 1.3, "needs": "set_cabinet/set3"},
                                   "microwave": {"at": [1.2, 0.3, 0.6], "variants": ["premium"]},
                                   "cb": {"at": [0.57, 0.05, -0.65], "near": 1.3}},
                    "/m/day.pmd": {"cb": {"at": [0.69, 0.15, -0.57], "near": 1.3}}},
         "cabins": {"volvo.vnl2018:s860": "/m/s860.pmd", "volvo.vnl2018:day": "/m/day.pmd"},
         "interiors": {"/def/a/sky_base.sii": "/m/sky.pmd", "/def/a/sky_prem.sii": "/m/sky.pmd"},
         "variants": {"/def/a/sky_base.sii": "base", "/def/a/sky_prem.sii": "premium"}}

    def setUp(self):
        super().setUp()
        self.app._kit_cache = self.D

        class S(dict):                                   # the app's settings: get / set
            def set(self, k, v):
                self[k] = v
        self.app.settings = S()

    def test_a_day_cab_has_the_cb_but_no_kitchen(self):
        self.assertEqual([p[0] for p in kit.points_for(self.D, "volvo.vnl2018:day")], ["cb"])
        self.assertEqual([p[0] for p in kit.points_for(self.D, "volvo.vnl2018:s860")], ["microwave", "fridge", "cb"])

    def test_an_option_only_when_fitted_a_trim_only_when_it_is_that_trim(self):
        ids = lambda d, acc=(): [p[0] for p in kit.points_for(self.D, None, d, acc)]  # noqa: E731
        self.assertEqual(ids("/def/a/sky_base.sii"), ["cb"])                        # no fridge cabinet, no microwave
        self.assertEqual(ids("/def/a/sky_base.sii", ("set_cabinet/set3",)), ["fridge", "cb"])
        self.assertEqual(ids("/def/a/sky_prem.sii"), ["microwave", "cb"])

    def test_the_cb_point_works_driving_the_kitchen_off_leaves_the_cb(self):
        self.app._cab_standing = True                                               # 2026-11-10: the kitchen on foot
        self.app._kit_tick()
        line = next(s for s in self.sent if s.startswith("KITCHEN points"))
        self.assertIn("cb|kit_cb|0.690|0.150|-0.570|1.30|1|12", line)           # driving too, a narrow cone
        self.assertIn("microwave|kit_microwave|0.050|0.300|0.550|1.00|0", line)  # the kitchen only when stopped
        self.app.settings["kitchen_on"] = False
        self.app._cab_standing = False
        # 0.74.25.25: a mapped cab without a bunk in its model (here: the test's) gets none - no guess
        self.assertEqual([p[0] for p in self.app._kit_points()], ["door", "get_up", "cb"])
        self.look("cb")
        self.assertTrue(self.app.kitchen_key_live())
        self.look("fridge")
        self.assertFalse(self.app.kitchen_key_live())

    def test_get_up_then_sit_down(self):
        # 0.74.25: [F] Get up stands you up in the cab (CAB stand), the seat point sits you down
        self.app.cab = {"key": "volvo.vnl2018:s860", "model": "volvo.vnl2018", "parts": {}}
        with mock.patch.object(kit.probe_dashboard, "state", {"data": {"truck.speed": 0.0, "truck.brake.parking": True}}):
            self.look("get_up")
            self.app.kitchen_key_press()
        stand = [s for s in self.sent if s.startswith("CAB stand ")]
        self.assertEqual(len(stand), 1)
        self.assertEqual(stand[0].split()[2:6], ["-0.35", "1.50", "-0.25", "0.85"])   # the microwave's z + 0.3
        self.sess.last_events["spf.cab_state"] = {"state": "standing", "reason": ""}
        self.app._cab_state_tick()
        self.assertTrue(self.app._cab_standing)
        self.assertEqual([p[0] for p in self.app._kit_points()][:2], ["door", "seat"])
        self.look("seat")
        self.app.kitchen_key_press()
        self.assertEqual(self.sent[-1], "CAB sit")

    def test_get_up_with_motioncab_presses_its_key(self):
        # 0.74.25.11 (the maintainer: "why not MotionCab's camera? it worked well"): its cabin walk, our F presses its key
        pressed = []
        self.app._motioncab_seat_key = lambda: "pageup"
        with mock.patch.object(kit.probe_dashboard, "state", {"data": {"truck.speed": 0.0, "truck.brake.parking": True}}),                 mock.patch("companion.hotkey.send_key", side_effect=lambda k, hold_s=0.06: pressed.append((k, hold_s)) or True):
            self.look("get_up")
            self.app.kitchen_key_press()
            self.assertFalse(any(s.startswith("CAB stand") for s in self.sent))
            self.assertEqual([p[0] for p in self.app._kit_points()][:2], ["door", "seat"])
            self.look("seat")
            self.app.kitchen_key_press()
        self.assertEqual(pressed, [("pageup", 0.06), ("pageup", 0.06)])
        self.assertEqual([p[0] for p in self.app._kit_points()][:2], ["door", "get_up"])

    def test_get_up_needs_the_parking_brake(self):
        with mock.patch.object(kit.probe_dashboard, "state", {"data": {"truck.speed": 0.0, "truck.brake.parking": False}}):
            self.look("get_up")
            self.app.kitchen_key_press()
        self.assertFalse(any(s.startswith("CAB stand") for s in self.sent))

    def test_our_key_at_the_cb_switches_it_off_and_on(self):
        self.app.settings["cb_enabled"] = True
        self.look("cb")
        self.app.kitchen_key_press()
        self.assertFalse(self.app.settings["cb_enabled"])
        self.assertEqual(self.app.toasts[-1][0], "kit_cb_off")
        self.app.kitchen_key_press()
        self.assertTrue(self.app.settings["cb_enabled"])
        self.assertFalse(any(s.startswith("KITCHEN menu") for s in self.sent))    # no pop-up: F at the CB = off / on

class MicrowaveSoundTests(Base):
    """2026-11-09 (the maintainer in game: "ajunge la beeps, si continua"; "sunetul de microunde se aude si de afara")."""

    def cook_and_finish(self):
        self.app.needs.storage.add("groceries")
        self.look("microwave")
        self.app.kitchen_key_press()
        self.pick(0)
        self.app._kit_menu = None
        self.finish()

    def test_done_stops_the_hum_and_plays_no_old_recording_after_the_beeps(self):
        played = []
        self.app.announcer = type("A", (), {"play": lambda s, acts: played.append(list(acts))})()
        self.cook_and_finish()
        self.assertEqual(self.app._mw_state()["state"], "done")
        self.assertIn("SND hum microwave off", self.sent)
        self.assertFalse([a for a in played if "act_microwave" in a])
        self.assertTrue([s for s in self.sent if s.startswith("SND play") and "microwave_end" in s])

    def test_done_at_the_beep_in_real_time_not_game_minutes(self):
        self.app.needs.storage.add("groceries")
        self.look("microwave")
        self.app.kitchen_key_press()
        self.pick(0)
        self.app.needs.last_time += 600                                          # game time alone: still running
        self.app._kit_tick()
        self.assertEqual(self.app._mw_state()["state"], "running")
        self.assertTrue(12 < kit.mw_secs() < 25)                                 # one cycle of its sound
        self.finish()
        self.assertEqual(self.app._mw_state()["state"], "done")

    def test_no_cab_sound_while_outside_on_foot(self):
        self.app._walking = True
        n = len(self.sent)
        self.app._kit_snd("microwave_end", "microwave")
        self.assertEqual(self.sent[n:], [])


if __name__ == "__main__":
    unittest.main()
