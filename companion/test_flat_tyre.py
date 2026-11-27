"""0.74.25.22: flat tyres on the road (flat_tyre.py, flat_ui.py)."""
import random
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from . import probe_dashboard
from .flat_tyre import Flat, FlatConfig, impact, roll, severity
from .flat_ui import FlatMixin


class ModelTests(unittest.TestCase):
    def test_off_never_rolls(self):
        self.assertIsNone(roll(random.Random(1), FlatConfig(enabled=False, per_1000km=50), 2.0, 100, True))

    def test_a_high_chance_rolls_a_flat(self):
        f = roll(random.Random(1), FlatConfig(enabled=True, per_1000km=50000), 1.0, 100, False)
        self.assertIsNotNone(f)
        self.assertEqual(f.unit, "truck")                        # no trailer on: always the truck's
        self.assertEqual(f.t0, 100.0)

    def test_a_leak_goes_down_a_blowout_is_at_once(self):
        cfg = FlatConfig(flat_factor=0.8)
        leak = Flat("truck", "leak", t0=100, leak_min=10)
        self.assertEqual(leak.factor(cfg, 100), 1.0)
        self.assertAlmostEqual(leak.factor(cfg, 105), 0.9, places=3)
        self.assertAlmostEqual(leak.factor(cfg, 130), 0.8, places=3)
        self.assertEqual(Flat("trailer", "blowout").factor(cfg, 100), 0.8)

    def test_it_pulls_to_its_side_a_steer_tyre_most(self):
        cfg = FlatConfig()
        self.assertLess(Flat("truck", wheel=0, side="l").pull(cfg), 0)
        self.assertGreater(Flat("truck", wheel=1, side="r").pull(cfg), Flat("trailer", wheel=1, side="r").pull(cfg))
        self.assertEqual(Flat("truck", wheel=0, side="?").pull(cfg), 0.0)

    def test_the_drag_grows_with_the_lost_air_a_blowout_brakes_above_its_speed(self):
        # 0.74.25.37: a light service brake (the game brakes whole axles), a speed cap only for a blowout
        cfg = FlatConfig(flat_factor=0.8)
        leak = Flat("truck", "leak")
        self.assertEqual(leak.drag(cfg, 1.0), (0.0, 0.0))
        half, full = leak.drag(cfg, 0.9)[0], leak.drag(cfg, 0.8)[0]
        self.assertAlmostEqual(half, 0.0075, places=4)   # 0.74.25.46: a third
        self.assertAlmostEqual(full, 0.015, places=4)
        brake, cap = Flat("truck", "blowout").drag(cfg, 0.8)
        self.assertAlmostEqual(brake, 0.03, places=4)
        self.assertAlmostEqual(cap, 45 * 0.44704, places=2)
        self.assertLess(Flat("trailer", "blowout").drag(cfg, 0.8)[0], brake)      # the truck pulls a trailer's flat
        self.assertEqual(Flat("truck", "blowout").drag(FlatConfig(flat_factor=0.8, drag_pct=0, blowout_mph=0), 0.8), (0.0, 0.0))
        self.assertEqual(Flat("truck", "blowout").drag(FlatConfig(flat_factor=0.8, drag_pct=300), 0.8)[0], 0.09)


class ImpactTests(unittest.TestCase):
    """0.74.25.23: a hard hit can give a flat; harder = likelier, and likelier to pop - never always."""

    def test_severity_grows_with_the_damage_the_jolt_and_the_speed(self):
        self.assertEqual(severity(wear_jump=0.005, speed_ms=25), 0.0)            # a scrape
        self.assertEqual(severity(wear_jump=0.10, speed_ms=25), 1.0)             # a crash at speed
        self.assertLess(severity(wear_jump=0.10, speed_ms=5), severity(wear_jump=0.10, speed_ms=25))
        self.assertLessEqual(severity(jolt=40, speed_ms=25), 0.6)                # a jolt alone: never the full hit

    def test_the_hardest_hits_pop_most_but_not_always(self):
        cfg = FlatConfig(enabled=True, impact_pct=100, impact_blow_pct=100)
        rng = random.Random(7)
        kinds = [impact(rng, cfg, "truck", 1.0, 100).kind for _ in range(400)]
        self.assertGreater(kinds.count("blowout"), 300)
        self.assertGreater(kinds.count("leak"), 10)                              # the cap: never 100 %
        light = [impact(rng, cfg, "truck", 0.2, 100) for _ in range(400)]
        self.assertLess(sum(1 for f in light if f), 150)                         # a light hit: rarely a flat
        self.assertIsNone(impact(rng, FlatConfig(enabled=True, impact_on=False), "truck", 1.0, 100))


class App(FlatMixin):
    def __init__(self, d):
        self.settings = {"flat_on": True}
        self.data_dir = Path(d)
        self.logs, self.toasts, self.spared, self.voided = [], [], [], []

    def t(self, key, **kw):
        return key

    def _log(self, m):
        self.logs.append(m)

    def _toast(self, *a):
        self.toasts.append(a)

    def book_road_hit(self, kind, why):
        self.voided.append(kind)

    def _spare_cfg(self):
        return None

    def _spare_apply(self, cfg, did, text, cost):
        self.spared.append(did)


class MixinTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app = App(self.tmp.name)
        self.sent = []
        p = mock.patch.object(probe_dashboard, "send_command", side_effect=lambda c: self.sent.append(c) or True)
        p.start()
        self.addCleanup(p.stop)
        q = mock.patch.dict(probe_dashboard.state, {"tyre_results": []})
        q.start()
        self.addCleanup(q.stop)

    def test_a_blowout_from_the_core_answer_to_the_spare(self):
        self.app.flat_begin(Flat("trailer", "blowout", t0=100))
        self.assertTrue(self.sent[-1].startswith("TYRE randflat trailer "))
        self.assertEqual(self.app.voided, ["trailer_tires"])          # the walk-around will look at the trailer's
        probe_dashboard.state["tyre_results"].append({"randflat": "trailer", "wheel": 2, "side": "l"})
        self.app._flat_tick({"truck.speed": 20.0, "game.time": 101, "truck.odometer": 10.0})
        self.assertEqual((self.app.flat_state().wheel, self.app.flat_state().side), (2, "l"))
        self.assertTrue(any(c.startswith("SND playw trailer 2 ") and c.endswith("blowout.wav") for c in self.sent))
        self.assertTrue(any(c.startswith("TYRE simflat trailer 2 0.78") for c in self.sent))
        self.assertTrue(any(c.startswith("SND tyreloopw trailer 2 ") for c in self.sent))
        self.assertTrue(any(c.startswith("FX bias -") for c in self.sent))   # it pulls left
        self.assertTrue(any(c.startswith("FX drag 0.024") for c in self.sent))  # and drags (a trailer's blowout)
        self.app.flat_on_started({"wmap": ["steer_l", "steer_r"], "tmap": ["trailer_tires_l1", "trailer_tires_r1", "trailer_tires_l2"]})
        self.assertIn("INSPECT bad trailer_tires_l2", self.sent)
        self.app.flat_on_zone("trailer_tires_l2")
        self.assertTrue(self.app.flat_fix_open())
        self.app.flat_fix_press()
        self.assertEqual(self.app.spared, ["flat_tyre"])
        self.assertIsNone(self.app.flat_state())
        self.assertIn("TYRE restore", self.sent)
        self.assertIn("SND tyreloop off", self.sent)
        self.assertIn("FX bias 0", self.sent)
        self.assertIn("FX drag 0 0", self.sent)

    def test_a_crash_on_the_trailer_wheels_gives_its_flat(self):
        self.app.settings.update({"flat_impact_pct": 100, "flat_impact_blow_pct": 100})
        base = {"truck.speed": 24.0, "game.time": 100, "truck.wear.wheels": 0.02, "trailer.wear.wheels": 0.03,
                "world.bumps_hard": 0}
        with mock.patch("random.Random.random", return_value=0.0):             # the dice say yes
            self.app._flat_tick(base)
            self.app._flat_at = -100.0
            self.app._flat_tick(dict(base, **{"trailer.wear.wheels": 0.15}))     # +12 %: a crash
        fl = self.app.flat_state()
        self.assertEqual((fl.unit, fl.kind), ("trailer", "blowout"))
        self.assertTrue(any("a hit" in m for m in self.app.logs))

    def test_a_service_or_a_new_truck_is_no_hit(self):
        self.app.settings.update({"flat_impact_pct": 100})
        with mock.patch("random.Random.random", return_value=0.0):
            self.app._flat_tick({"truck.speed": 0.0, "truck.wear.wheels": 0.02})
            self.app._flat_at = -100.0
            self.app._flat_tick({"truck.speed": 0.0, "truck.wear.wheels": 0.30})     # standing: not a hit
            self.app._flat_at = -100.0
            self.app._flat_tick({"truck.speed": 20.0, "truck.wear.wheels": 0.90})    # a jump of 60 %: another truck
        self.assertIsNone(self.app.flat_state())

    def test_a_hard_jolt_can_flat_the_truck(self):
        self.app.settings.update({"flat_impact_pct": 100})
        with mock.patch("random.Random.random", return_value=0.0):
            self.app._flat_tick({"truck.speed": 25.0, "world.bumps_hard": 2})
            self.app._flat_at = -100.0
            self.app._flat_tick({"truck.speed": 25.0, "world.bumps_hard": 3, "world.bump_last": 20.0})
        self.assertEqual(self.app.flat_state().unit, "truck")

    def test_the_flat_survives_a_restart_of_the_app(self):
        self.app.flat_begin(Flat("truck", "leak", t0=100, leak_min=5))
        again = App(self.tmp.name)
        self.assertEqual(again.flat_state().unit, "truck")

    def test_no_answer_for_the_trailer_falls_back_to_the_truck(self):
        self.app.flat_begin(Flat("trailer", "leak", t0=100))
        for _ in range(3):
            self.app._flat_asked = -100.0
            self.app._flat_at = -100.0
            self.app._flat_tick({"truck.speed": 20.0, "game.time": 101})
        self.assertEqual(self.app.flat_state().unit, "truck")


if __name__ == "__main__":
    unittest.main()
