"""0.52: the load market of a session - weekday, mood roll, and the rewrite of no_cargo_prob inside the economy mod."""
import tempfile
import unittest
import zipfile
from pathlib import Path

from companion import economy_mod as em


class MarketDayTests(unittest.TestCase):
    def test_moods_and_weekdays(self):
        self.assertEqual(em.market_day(0, 0.05)[0], "dead")
        self.assertEqual(em.market_day(0, 0.95)[:2], ("good", 1.5))
        mood, f, day = em.market_day(5 * 1440 + 100, 0.5)              # Saturday, normal roll
        self.assertEqual((mood, day), ("normal", "Sat"))
        self.assertAlmostEqual(f, 0.45)
        self.assertEqual(em.no_cargo_for("real", 1.0), 0.96)
        # a dead Sunday: fewer loads than a normal day, but (0.73.84) floored at half the base - not ~0.3 % (empty cities)
        self.assertGreater(em.no_cargo_for("real", 0.15 * 0.45), em.no_cargo_for("real", 1.0))
        self.assertEqual(em.no_cargo_for("real", 0.15 * 0.45), 0.98)
        self.assertLess(em.no_cargo_for("relaxed", 1.5), em.no_cargo_for("real", 1.5))

    def test_set_market_rewrites_only_that_key(self):
        out = Path(tempfile.mkdtemp()) / "zz.scs"
        with zipfile.ZipFile(out, "w") as z:
            z.writestr("manifest.sii", "m")
            z.writestr("def/economy_data.sii", "a\n no_cargo_prob: 0.96\t# x\n cargo_validity_min: 120\n")
        self.assertTrue(em.set_market(out, "real", 0.5))
        with zipfile.ZipFile(out) as z:
            t = z.read("def/economy_data.sii").decode()
            self.assertIn("no_cargo_prob: 0.98", t)
            self.assertIn("cargo_validity_min: 120", t)
            self.assertEqual(z.read("manifest.sii"), b"m")
        self.assertFalse(em.set_market(out.with_name("none.scs"), "real", 1.0))


if __name__ == "__main__":
    unittest.main()
