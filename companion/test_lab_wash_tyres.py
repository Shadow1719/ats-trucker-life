"""2026-11-07 (LAB, the maintainer: "Gogo cu ele. Le poti scrie, le lasi in lab. Nu compilezi un alt exe."): the truck wash on
foot (truck_wash.py, wash_ui.py), the tyre sync with our Tyre wear build (tyre_sync.py, flat_ui.py), the grip with the
tyres' wear (road_grip.py). Not tried in game."""
import random
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from . import probe_dashboard, release_scope, tyre_sync
from .flat_tyre import Flat
from .flat_ui import FlatMixin
from .road_grip import GripConfig, RoadGrip
from .truck_wash import PressureWash, WashConfig, bay_at, bay_offer, price
from .wash_ui import WashMixin


class TyreSyncModelTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        tyre_sync._CAPS.clear()

    def test_caps_only_from_our_build(self):
        self.assertEqual(tyre_sync.caps(self.tmp), set())                      # the original plugin writes none
        tyre_sync._CAPS.clear()
        (self.tmp / "tl_caps.txt").write_text("tyre_request 1\nother 0\n", encoding="utf-8")
        self.assertEqual(tyre_sync.caps(self.tmp), {"tyre_request"})

    def test_requests_are_appended_one_per_line(self):
        self.assertTrue(tyre_sync.request(self.tmp, "blow", "truck", 3))
        self.assertTrue(tyre_sync.request(self.tmp, "new", "trailer", 1))
        self.assertFalse(tyre_sync.request(self.tmp, "blow", "truck", -1))
        self.assertFalse(tyre_sync.request(self.tmp, "explode", "truck", 1))
        self.assertEqual((self.tmp / "tl_tyre_request.txt").read_text(encoding="utf-8"), "blow truck 3\nnew trailer 1\n")

    def test_ini_set_keeps_comments_and_order(self):
        ini = self.tmp / "x.ini"
        ini.write_bytes(b"; mine\r\n[blowout]\r\nenabled = 1\r\nstart_wear = 0.6\r\n[effect]\r\npull = 0.3\r\n")
        self.assertTrue(tyre_sync.ini_set(ini, tyre_sync.SYNC_ON))
        text = ini.read_bytes().decode("utf-8")
        self.assertIn("; mine\r\n[blowout]\r\nenabled = 0\r\nstart_wear = 0.6\r\n", text)
        self.assertIn("[effect]\r\npull = 0.3\r\nenabled = 0\r\n", text)
        self.assertIn("[trucker_life]\r\nexternal = 1\r\n", text)
        self.assertFalse(tyre_sync.ini_set(ini, tyre_sync.SYNC_ON))           # nothing to change: untouched
        self.assertTrue(tyre_sync.ini_set(ini, tyre_sync.SYNC_OFF))
        self.assertIn("[blowout]\r\nenabled = 1\r\n", ini.read_bytes().decode("utf-8"))

    def test_worn_tyres_go_flat_more_often(self):
        self.assertEqual(tyre_sync.flat_factor(None), 1.0)
        self.assertEqual(tyre_sync.flat_factor(0.2), 1.0)
        self.assertLess(tyre_sync.flat_factor(0.5), tyre_sync.flat_factor(0.9))
        self.assertAlmostEqual(tyre_sync.flat_factor(1.0), tyre_sync.WEAR_MAX_X)


class LabTests(unittest.TestCase):
    def test_the_three_switches_are_lab_only(self):
        for k in ("s.wash_on", "s.tyre_sync", "s.grip_wear"):
            self.assertTrue(release_scope.lab_field(k), k)
        with mock.patch.object(release_scope, "lab_shown", return_value=False):
            self.assertIs(release_scope.lab_value({"wash_on": True}, "s.wash_on", True), False)
            self.assertIs(release_scope.lab_value({}, "s.tyre_sync", True), False)
            self.assertIs(release_scope.lab_value({}, "s.grip_wear", True), False)


class FlatApp(FlatMixin):
    def __init__(self, d):
        self.settings = {"flat_on": True, "tyre_sync": True}
        self.data_dir = Path(d)
        self.logs, self.toasts = [], []

    def t(self, key, **kw):
        return key

    def _log(self, m):
        self.logs.append(m)

    def _toast(self, *a):
        self.toasts.append(a)


class FlatSyncTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        tyre_sync._CAPS.clear()
        self.sent = []
        for p in (mock.patch.object(probe_dashboard, "send_command", side_effect=lambda c: self.sent.append(c) or True),
                  mock.patch.dict(probe_dashboard.state, {"tyre_results": []}),
                  mock.patch.object(tyre_sync, "game_dir", return_value=self.tmp),
                  mock.patch.object(release_scope, "lab_shown", return_value=True)):
            p.start()
            self.addCleanup(p.stop)
        self.tw = self.tmp / "TireWear"
        self.tw.mkdir()
        self.app = FlatApp(self.tmp)

    def req(self):
        f = self.tw / "tl_tyre_request.txt"
        return f.read_text(encoding="utf-8") if f.is_file() else ""

    def test_the_original_plugin_is_never_asked(self):
        self.app.flat_begin(Flat("truck", "blowout", t0=100))
        probe_dashboard.state["tyre_results"].append({"randflat": "truck", "wheel": 1, "side": "r"})
        self.app._flat_tick({"truck.speed": 20.0, "game.time": 101, "truck.odometer": 10.0})
        self.assertEqual(self.req(), "")

    def test_our_build_shreds_that_wheel_and_the_spare_makes_it_whole(self):
        (self.tw / "tl_caps.txt").write_text("tyre_request 1\n", encoding="utf-8")
        self.app.flat_begin(Flat("trailer", "blowout", t0=100))
        probe_dashboard.state["tyre_results"].append({"randflat": "trailer", "wheel": 2, "side": "l"})
        self.app._flat_tick({"truck.speed": 20.0, "game.time": 101, "truck.odometer": 10.0})
        self.assertEqual(self.req(), "blow trailer 2\n")
        ini = (self.tw / "ets2_tire_wear.ini").read_text(encoding="utf-8")
        self.assertIn("[blowout]\nenabled = 0", ini)                          # its own random blowouts off
        self.assertIn("external = 1", ini)
        self.app.flat_end("changed")
        self.assertEqual(self.req(), "blow trailer 2\nnew trailer 2\n")

    def test_switch_off_puts_its_own_blowouts_back(self):
        (self.tw / "tl_caps.txt").write_text("tyre_request 1\n", encoding="utf-8")
        self.assertTrue(self.app._tyre_sync_on())
        self.app.settings["tyre_sync"] = False
        self.assertFalse(self.app._tyre_sync_on())
        self.assertIn("[blowout]\nenabled = 1", (self.tw / "ets2_tire_wear.ini").read_text(encoding="utf-8"))


class GripWearTests(unittest.TestCase):
    def run_brake(self, cfg, wear, rain=0.5):
        g = RoadGrip(random.Random(3))
        acts = []
        for i in range(40):                       # a wet road (the rain), +10 C: no ice; hard braking from 30 m/s
            g.next_fx = 0
            g.tick(0.0 + i * 2, 600 + i, 10, rain, 30.0, cfg, tyre_wear=wear)
            acts += g.tick(1.0 + i * 2, 600 + i, 10, rain, 26.0, cfg, tyre_wear=wear)
        return [a for a in acts if a[0] == "fx"]

    def test_worn_tyres_slide_on_a_wet_road_only_with_the_switch(self):
        self.assertTrue(self.run_brake(GripConfig(wear=True), 0.9))
        self.assertFalse(self.run_brake(GripConfig(wear=False), 0.9))         # the LAB switch off: as before
        self.assertFalse(self.run_brake(GripConfig(wear=True), 0.2))          # good tyres hold
        self.assertFalse(self.run_brake(GripConfig(wear=True), 0.9, rain=0))  # a dry road holds


class WashModelTests(unittest.TestCase):
    """2026-11-10 (the maintainer: "vreau 2 tipuri de spalat"): the wash bay (paid, to 0) and the pressure washer (free, 15-20 % left)."""
    BAY = {"x": 100.0, "z": 200.0, "heading": 0.0, "len": 40.0, "w": 8.7}

    def test_a_fixed_price_per_place_within_the_range(self):
        cfg = WashConfig(enabled=True)
        a, b = price(cfg, "bay@1,2", False), price(cfg, "bay@1,2", False)
        self.assertEqual(a, b)
        self.assertTrue(cfg.truck_min <= a <= cfg.truck_max)
        self.assertTrue(cfg.rig_min <= price(cfg, "bay@1,2", True) <= cfg.rig_max)

    def test_inside_the_hall_only(self):
        self.assertIs(bay_at([self.BAY], 115.0, 202.0), self.BAY)          # 15 m along, 2 m across: inside
        self.assertIsNone(bay_at([self.BAY], 125.0, 200.0))                 # past its door
        self.assertIsNone(bay_at([self.BAY], 100.0, 206.0))                 # beside the wall
        turned = dict(self.BAY, heading=1.5707963)
        self.assertIs(bay_at([turned], 102.0, 215.0), turned)

    def test_the_bay_is_offered_in_the_cab_parked_in_a_hall(self):
        cfg = WashConfig(enabled=True)
        self.assertIsNotNone(bay_offer(cfg, True, True, self.BAY, False))
        self.assertIsNone(bay_offer(cfg, False, True, self.BAY, False))      # on foot: the washer, not the bay
        self.assertIsNone(bay_offer(cfg, True, False, self.BAY, False))      # moving / no parking brake
        self.assertIsNone(bay_offer(cfg, True, True, None, False))           # not in a hall
        self.assertIsNone(bay_offer(WashConfig(enabled=False), True, True, self.BAY, False))
        self.assertEqual(bay_offer(cfg, True, True, self.BAY, True)["minutes"], cfg.rig_minutes)

    def test_the_pressure_washer_takes_its_time_and_never_gets_it_all(self):
        cfg = WashConfig(enabled=True, pw_secs=120, pw_floor_min=15, pw_floor_max=20)
        pw = PressureWash(cfg, random.Random(3))
        left, steps = 1.0, 0
        while True:
            k = pw.step(1, 1.0)
            if k is None:
                break
            left *= k
            steps += 1
        self.assertTrue(110 <= steps <= 130, steps)                          # about pw_secs of spraying
        self.assertTrue(0.15 <= left <= 0.20, left)                          # 15-20 % of the dirt stays
        self.assertTrue(pw.done(1))
        self.assertEqual(pw.percent_clean(1), 100)
        self.assertIsNone(pw.step(3, 1.0))                                   # not a unit


class WashApp(WashMixin):
    def __init__(self):
        self.settings = {"wash_on": True}
        self._walking = False
        self.logs, self.toasts, self.paid = [], [], []
        self._wash_bays_cache = [dict(WashModelTests.BAY)]

    def t(self, key, **kw):
        return key + str(sorted(kw.items()))

    def _log(self, m):
        self.logs.append(m)

    def _toast(self, *a):
        self.toasts.append(a)

    def _ow_expense(self, cat, cents, text, gt):
        self.paid.append((cat, cents, text))


class WashUiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        tyre_sync._CAPS.clear()
        self.sent, self.aim = [], {}
        for p in (mock.patch.object(probe_dashboard, "send_command", side_effect=lambda c: self.sent.append(c) or True),
                  mock.patch.object(tyre_sync, "game_dir", return_value=self.tmp),
                  mock.patch.object(release_scope, "lab_shown", return_value=True),
                  mock.patch.object(probe_dashboard, "core_event", side_effect=lambda k: dict(self.aim) if k == "spf.wash_aim" else {}),
                  mock.patch.object(probe_dashboard, "skip_screen", side_effect=lambda *a: self.sent.append(("SKIPFX",) + a)),
                  mock.patch.object(probe_dashboard, "skip_screen_off_later", side_effect=lambda *a: None)):
            p.start()
            self.addCleanup(p.stop)
        self.td = self.tmp / "TruckDirt"
        self.td.mkdir()
        self.app = WashApp()
        self.at = {"truck.world.placement": [110.0, 0.0, 201.0], "truck.speed": 0.0, "truck.brake.parking": True}

    def caps(self, n):
        (self.td / "tl_caps.txt").write_text(f"wash_request {n}\nkeys_off 1\n", encoding="utf-8")
        tyre_sync._CAPS.clear()

    def test_no_wash_without_our_truck_dirt_build(self):
        self.app._wash_tick(self.at)
        self.assertFalse(self.app.wash_open())
        self.assertFalse(any(str(c).startswith("PROMPT F") for c in self.sent))

    def test_in_the_bay_f_pays_skips_and_cleans_to_zero(self):
        self.caps(3)
        self.app._wash_tick(self.at)
        self.assertTrue(self.app.wash_open())
        self.assertTrue(any(str(c).startswith("PROMPT F\twash_prompt") for c in self.sent))
        self.app.wash_press()
        self.assertEqual((self.td / "tl_wash_request.txt").read_text(encoding="utf-8"), "truck\n")
        self.assertEqual(self.app.paid[0][0], "misc")
        self.assertTrue(4500 <= self.app.paid[0][1] <= 6500)
        self.assertIn("SKIP 20", self.sent)
        self.assertFalse(self.app.wash_open())

    def test_outside_the_bay_or_on_foot_no_bay_wash(self):
        self.caps(3)
        self.app._wash_tick(dict(self.at, **{"truck.world.placement": [300.0, 0.0, 300.0]}))
        self.assertFalse(self.app.wash_open())
        self.app._walking, self.app._wash_at = True, 0.0
        self.app._wash_tick(self.at)
        self.assertFalse(self.app.wash_open())

    def test_the_washer_in_the_hands_follows_the_wash(self):
        # 2026-11-10 (the maintainer: three grips by the aim, core washer.hpp): pictures + on while walking, the trigger, off
        self.caps(3)
        self.app._walking, self.aim = True, {"unit": 1}
        with mock.patch.object(probe_dashboard, "state", {"connected": True}),                 mock.patch("companion.wash_ui.time.monotonic", return_value=1000.0):
            self.app._wash_tick(self.at)
            pic = [c for c in self.sent if str(c).startswith("WASH pic ")]
            self.assertEqual(len(pic), 1)
            self.assertIn(pic[0][-1], "abc")
            self.assertTrue((Path(pic[0][9:-2]) / f"washer_high_{pic[0][-1]}_skin.png").is_file())
            self.assertIn("WASH on 1", self.sent)
            self.assertTrue(any(str(c).startswith("INSPECT light ") for c in self.sent))   # the light on the hands
            self.app.pw_hold(True)
            self.assertIn("WASH hold 1", self.sent)
            self.aim = {}
            self.app._wash_tick(self.at)
            self.assertIn("WASH hold 0", self.sent)                   # aimed away: the trigger lets go
            self.app._walking = False
            self.app._wash_tick(self.at)
            self.assertIn("WASH on 0", self.sent)

    def test_on_foot_holding_f_at_the_trailer_washes_it_bit_by_bit_free(self):
        self.caps(3)
        self.app._walking, self.aim = True, {"unit": 2}
        with mock.patch("companion.wash_ui.time.monotonic", return_value=1000.0):
            self.app._wash_tick(self.at)
        self.assertTrue(self.app.pw_open())
        self.assertTrue(any(str(c).startswith("PROMPT F\tpw_prompt") for c in self.sent))
        self.app.pw_hold(True)
        with mock.patch("companion.wash_ui.time.monotonic", return_value=1001.0):
            self.app._wash_tick(self.at)
        line = (self.td / "tl_wash_request.txt").read_text(encoding="utf-8").split()
        self.assertEqual(line[0], "trailer")
        self.assertTrue(0.9 < float(line[1]) < 1.0)                          # one step, not the whole clean
        self.assertEqual(self.app.paid, [])                                  # free
        self.assertNotIn("SKIP", " ".join(str(c) for c in self.sent))        # no clock skip

    def test_an_older_fork_cannot_wash_the_trailer_alone(self):
        self.caps(2)
        self.app._walking, self.aim = True, {"unit": 2}
        self.app._wash_tick(self.at)
        self.assertFalse(self.app.pw_open())


if __name__ == "__main__":
    unittest.main()
