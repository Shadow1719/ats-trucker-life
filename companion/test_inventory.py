"""0.73.48: the inventory (key I) - min / have / max per item on top of the needs' cab + storage stock."""
import unittest

from companion.needs import DriverNeeds


def driver(grid=False):
    from companion.needs import NeedsConfig
    n = DriverNeeds(NeedsConfig(grid_storage=grid))
    n.set_cabin({"water", "coffee"}, cab="big_sleeper", source="my_truck", key="t1")   # water 6 + 42 stored
    return n


class InventoryTests(unittest.TestCase):
    def test_rows_defaults_and_room(self):
        n = driver()
        rows = {r["tag"]: r for r in n.inventory()}
        self.assertEqual(rows["water"]["room"], 6 + 42)
        self.assertEqual((rows["water"]["have"], rows["water"]["max"]), (48, 48))
        self.assertEqual(rows["water"]["min"], 14)                         # 30 % of the room
        self.assertIn("meal", rows)                                         # stored only (no cab place) still counts
        self.assertEqual(rows["meal"]["cab"], 0)

    def test_targets_clamp_and_min_follows_max(self):
        n = driver()
        n.set_target("water", "max", 999)
        self.assertEqual(n.target_max("water"), 48)
        n.set_target("water", "min", 30)
        n.set_target("water", "max", 20)
        self.assertEqual((n.target_min("water"), n.target_max("water")), (20, 20))
        n.set_target("water", "min", -5)
        self.assertEqual(n.target_min("water"), 0)

    def test_low_and_missing_follow_the_targets(self):
        n = driver()
        n.set_target("water", "max", 24)
        n.set_target("water", "min", 10)
        n.adjust("water", -(48 - 10))                                       # 10 left
        ctx = n.context()
        self.assertTrue(ctx["stock_low.water"])
        self.assertEqual(ctx["stock_missing.water"], 14)
        n.adjust("water", 1)
        self.assertFalse(n.context()["stock_low.water"])

    def test_adjust_takes_from_storage_first_and_adds_to_the_cab_first(self):
        n = driver()
        n.adjust("water", -3)
        self.assertEqual((n.stock["water"], n.hidden["water"]), (6, 39))
        n.stock["water"] = 2
        n.adjust("water", 5)
        self.assertEqual((n.stock["water"], n.hidden["water"]), (6, 40))

    def test_use_now_relieves_and_counts_down(self):
        n = driver()
        n.level["thirst"] = 80
        self.assertTrue(n.use_now("water"))
        self.assertEqual(n.total("water"), 47)
        self.assertLess(n.level["thirst"], 80)
        n.hidden["meal"] = 0
        self.assertFalse(n.use_now("meal"))

    def test_restock_fills_up_to_max_not_everything(self):
        n = driver()
        n.set_target("water", "max", 20)
        n.adjust("water", -48)
        n.last_time = 100.0
        n.seen_purchases["supply-water"] = 50.0
        n._purchases({"supply-water": 120.0})
        self.assertEqual((n.stock["water"], n.hidden["water"]), (6, 14))

    def test_targets_survive_save_and_load(self):
        import tempfile
        from pathlib import Path
        n = driver()
        n.set_target("coffee", "max", 5)
        n.set_target("coffee", "min", 2)
        with tempfile.TemporaryDirectory() as td:
            n.save(Path(td) / "n.json")
            m = DriverNeeds.load(Path(td) / "n.json")
        self.assertEqual((m.config.inv_min, m.config.inv_max), ({"coffee": 2}, {"coffee": 5}))



class GridNeedsTests(unittest.TestCase):
    """0.73.49: the needs on top of the storage grids."""

    def test_the_old_stock_is_placed_and_defaults_stay_the_cabs_usual(self):
        n = driver(grid=True)
        self.assertIsNotNone(n.storage)
        self.assertGreater(n.total("water"), 0)
        self.assertLessEqual(n.total("water"), 48)
        self.assertEqual(n.target_max("water"), min(48, n.space("water")))
        self.assertLessEqual(n.total("meal"), 4)                            # a 4 x 4 fridge holds 4 meals

    def test_drinking_while_driving_comes_out_of_the_reach_spaces(self):
        n = driver(grid=True)
        reach = n.storage.units("water", reach=True)
        self.assertGreater(reach, 0)
        n._consume("water")                                                 # noqa: SLF001 - on the road
        n._grid_push()                                                      # noqa: SLF001
        self.assertEqual(n.storage.units("water", reach=True), reach - 1)

    def test_restock_buys_only_what_fits_up_to_max(self):
        n = driver(grid=True)
        n.adjust("water", -n.total("water"))
        self.assertEqual(n.total("water"), 0)
        n.last_time = 100.0
        n.seen_purchases["supply-water"] = 50.0
        n._purchases({"supply-water": 120.0})                               # noqa: SLF001
        self.assertEqual(n.total("water"), n.target_max("water"))
        self.assertTrue(any(i.kind == "water_pack" for i in n.storage.items))

    def test_grids_survive_save_and_load_and_a_quick_job_does_not_empty_them(self):
        import tempfile
        from pathlib import Path
        n = driver(grid=True)
        before = n.total("water")
        n.set_cabin({"water"}, cab="daycab", source="quick_job")
        n.update(5000, 20, now=1.0)
        n.reset()
        n.set_cabin({"water"}, cab="big_sleeper", source="my_truck", key="t1")
        self.assertEqual(n.total("water"), before)
        with tempfile.TemporaryDirectory() as td:
            n.save(Path(td) / "n.json")
            m = DriverNeeds.load(Path(td) / "n.json")
        self.assertEqual(m.total("water"), before)


class GridStopTests(unittest.TestCase):
    """0.73.50: a stop puts the usual handful within reach; the item for the road is a real one in the bag."""

    def test_a_stop_refills_the_doors_from_the_packs(self):
        n = driver(grid=True)
        n.storage.take_at("water", n.storage.units("water", reach=True), reach=True)   # all at hand drunk
        n._grid_mirror()                                                     # noqa: SLF001
        self.assertEqual(n.storage.units("water", reach=True), 0)
        n.update(5000, 20, now=100.0)                                        # driving
        for k in range(18):
            n.update(5001 + k * 0.05, 0, now=101.0 + k * 2)                 # 34 s stopped
        # 0.74.25.39: at the wheel only the driver's door pocket holds bottles (2 x 4 = 4)
        self.assertEqual(n.storage.units("water", reach=True), min(n._cap("water"), 4))   # noqa: SLF001

    def test_the_bottle_for_the_road_lands_in_the_bag(self):
        n = driver(grid=True)
        before = sum(i.units for i in n.storage.items if i.space == "bag")
        n.carry["water"] = 1
        n._grid_push()                                                       # noqa: SLF001
        self.assertEqual(n.carry["water"], 0)
        self.assertEqual(sum(i.units for i in n.storage.items if i.space == "bag"), before + 1)

    def test_unpack_item(self):
        n = driver(grid=True)
        pk = next(i for i in n.storage.items if i.kind == "water_pack")
        total = n.total("water")
        self.assertTrue(n.unpack_item(pk.uid))
        self.assertEqual(n.total("water"), total)


class InventoryUiTests(unittest.TestCase):
    """The probe counts clicks per "tag.action"; the app applies only what grew - two quick clicks are two."""

    def test_clicks_are_applied_once_each(self):
        import threading
        from unittest import mock
        from companion import probe_dashboard
        from companion.inventory_ui import InventoryMixin

        class Session:
            def __init__(self):
                self._lock = threading.Lock()
                self.last_events = {}

        class App(InventoryMixin):
            def __init__(self):
                self.needs, self.needs_path, self.logs = driver(), None, []
                self.settings = {}
                self.t = lambda key, **kw: key

            def _log(self, text):
                self.logs.append(text)

        app, sess, sent = App(), Session(), []
        app.needs = driver(grid=True)
        app.needs.save = lambda path: None
        pause = lambda: next(x for x in sent if x.startswith("INV text")).split("	")[5]   # noqa: E731
        with mock.patch.object(probe_dashboard, "session", sess),                 mock.patch.object(probe_dashboard, "send_command", lambda line: sent.append(line) or True),                 mock.patch.object(probe_dashboard, "multiplayer", lambda: None),                 mock.patch.dict(probe_dashboard.state, {"connected": True}):
            sess.last_events["spf.inv"] = {"seq": 3, "c": {"water.min+": 1}}      # an old click: not again
            app._inv_show()
            self.assertIn("INV open", sent)
            self.assertEqual(pause(), "1")
            self.assertTrue(any(x.startswith("INV spaces ") and "fridge|" in x for x in sent))
            st = app.needs.storage
            bottle = next(i for i in st.items if i.kind == "water_bottle")
            pack = next(i for i in st.items if i.kind == "water_pack")
            total, mn = app.needs.total("water"), app.needs.target_min("water")
            sess.last_events["spf.inv"] = {"seq": 6, "c": {"water.min+": 3, f"u.{bottle.uid}": 1, f"d.{pack.uid}": 1}}
            app._inv_tick()
            self.assertEqual(app.needs.target_min("water"), mn + 2)
            self.assertEqual(app.needs.total("water"), total - 1 - 6)            # one drunk, a pack thrown away
            free = st.find_spot("water_pack", prefer_reach=False)
            self.assertIsNotNone(free)
            other = next(i for i in st.items if i.kind == "water_pack")
            sp, x, y, t = free
            key = f"m.{other.uid}.{sp}.{x}.{y}.{int(t)}"
            sess.last_events["spf.inv"] = {"seq": 7, "c": {"water.min+": 3, f"u.{bottle.uid}": 1, f"d.{pack.uid}": 1, key: 1}}
            app._inv_tick()
            self.assertEqual((other.space, other.x, other.y), (sp, x, y))
            sess.last_events["spf.inv"] = {"seq": 8, "c": {"water.min+": 3, f"u.{bottle.uid}": 1, f"d.{pack.uid}": 1, key: 1,
                                                           "all.close": 1}}
            app._inv_tick()
            self.assertFalse(app._inv_open)
            sent.clear()
            with mock.patch.object(probe_dashboard, "multiplayer", lambda: "TruckersMP"):
                app._inv_show()
            self.assertEqual(pause(), "0")                                       # never in multiplayer


class PackPictureTests(unittest.TestCase):
    """0.73.51: a part-used pack / jar has its own picture."""

    def test_variants(self):
        from companion.inventory_ui import InventoryMixin
        v = dict(InventoryMixin._inv_variants("water_pack"))
        self.assertEqual(v, {n: f"water_pack_{n}" for n in range(1, 6)})
        jar = dict(InventoryMixin._inv_variants("coffee_jar"))
        self.assertNotIn(9, jar)                                      # nearly full = the full picture
        self.assertEqual((jar[7], jar[5], jar[2]), ("coffee_jar_75", "coffee_jar_50", "coffee_jar_25"))
        self.assertEqual(InventoryMixin._inv_variants("water_bottle"), [])


if __name__ == "__main__":
    unittest.main()
