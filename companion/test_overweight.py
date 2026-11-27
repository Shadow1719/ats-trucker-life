"""0.49: bridge formula, the shipper's paperwork lottery, tickets only at state scales, the receiver's bonus."""
import unittest

from companion import overweight as ow


class BridgeTests(unittest.TestCase):
    def test_bridge_formula(self):
        # 5 axles over 51 ft: the FHWA table says 80,000 lb
        pos = [0.0, 4.6, 5.9, 14.2, 15.5]
        pos = [p * 51 / (15.5 * ow.FT_PER_M) for p in pos]       # scale the outer bridge to exactly 51 ft
        self.assertEqual(ow.bridge_limit(pos), 80000)
        short = [p * 0.6 for p in pos]                            # a short wheelbase allows less
        self.assertLess(ow.bridge_limit(short), 80000)
        self.assertIsNone(ow.bridge_limit([1.0]))

    def test_combination_axles(self):
        axles = ow.combination_axles([-3.0, 1.6, 2.9], [-0.6, 0.6], 1.9, -11.0)
        self.assertEqual(len(axles), 5)
        self.assertAlmostEqual(max(axles) - min(axles), (1.9 + 0.6 + 11.0) - (-3.0), places=4)


class LoadTests(unittest.TestCase):
    def setUp(self):
        self.cfg = ow.OverweightConfig()
        self.axles = [0, 5, 6.3, 15.9, 17.2]

    def test_paper_and_misweigh_lottery(self):
        heavy = ow.assess("j1", 30000, "flatbed", self.axles, 1, self.cfg)       # 66,139 + 29,500 = 95,639 lb
        self.assertTrue(heavy.openly_heavy and heavy.really_heavy)
        light = ow.assess("j2", 15000, "dryvan", self.axles, 1, self.cfg)
        self.assertFalse(light.openly_heavy)
        rolls = [ow.assess(f"k{i}", 20000, "dryvan", self.axles, 1, self.cfg).misweighed for i in range(400)]
        self.assertTrue(40 < sum(rolls) < 120)                                    # about 20 % of the loads
        self.assertEqual(ow.assess("same", 20000, "dryvan", self.axles, 1, self.cfg),
                         ow.assess("same", 20000, "dryvan", self.axles, 1, self.cfg))   # a reload does not reroll
        off = ow.OverweightConfig(misweigh=False)
        self.assertFalse(any(ow.assess(f"k{i}", 20000, "dryvan", self.axles, 1, off).misweighed for i in range(100)))

    def test_tickets_only_when_heavy_and_once(self):
        load = ow.assess("j1", 30000, "flatbed", self.axles, 1, self.cfg)
        self.assertGreater(ow.ticket_at_state_scale(load, self.cfg, 0.10), 0)
        self.assertEqual(ow.ticket_at_state_scale(load, self.cfg, 0.10), 0)       # one ticket per load
        ok = ow.assess("j2", 15000, "dryvan", self.axles, 1, self.cfg)
        self.assertEqual(ow.ticket_at_state_scale(ok, self.cfg, 0.0), 0)
        lucky = ow.assess("j3", 30000, "flatbed", self.axles, 1, self.cfg)
        self.assertEqual(ow.ticket_at_state_scale(lucky, self.cfg, 0.95), 0)      # 85 %: not every time
        self.assertEqual(ow.ticket_cents(400), 0)                                   # inside the tolerance
        self.assertEqual(ow.ticket_cents(10000), 15000 + 5000 * 8 + 5000 * 15)

    def test_bonus_only_for_openly_heavy(self):
        heavy = ow.assess("j1", 30000, "flatbed", self.axles, 1, self.cfg)
        b = ow.bonus_cents(heavy, 4000, self.cfg)
        self.assertGreaterEqual(b, 4000 * 8)
        self.assertLessEqual(b, 4000 * 30)
        sneaky = ow.Load("s", 79000, 86000, 80000, 5, True)
        self.assertEqual(ow.bonus_cents(sneaky, 4000, self.cfg), 0)                 # the shipper's trick pays nothing



class ScaleKeyTests(unittest.TestCase):
    """0.56: "No scale here" also came on heavy loads - the = key now says why and uses its own radius."""

    def test_reasons(self):
        near = lambda x, z: ({"x": 0, "y": 0}, 380.0)           # a big lot: the cab parked 380 m from the pump point
        self.assertEqual(ow.scale_check(0.2, [1, 0, 1], near, 450), ("ok", 380.0))
        self.assertEqual(ow.scale_check(0.2, [1, 0, 1], near, 300), ("too_far", 380.0))   # the old 300 m radius
        self.assertEqual(ow.scale_check(3.0, [1, 0, 1], near, 450), ("moving", None))
        self.assertEqual(ow.scale_check(0.0, None, near, 450), ("no_position", None))
        self.assertEqual(ow.scale_check(0.0, [None, None, None], near, 450), ("no_position", None))
        self.assertEqual(ow.scale_check(0.0, [1, 0, 1], lambda x, z: None, 450), ("too_far", None))
        self.assertEqual(ow.scale_check(None, [1, 0, 1], near, 450)[0], "ok")      # no speed reported: not moving

    def test_radius_setting_default_and_saved(self):
        self.assertEqual(ow.OverweightConfig().scale_radius_m, 450)
        self.assertEqual(ow.OverweightConfig.from_dict({"scale_radius_m": 600}).scale_radius_m, 600)


if __name__ == "__main__":
    unittest.main()
