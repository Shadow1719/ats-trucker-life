import random
import tempfile
import unittest
from pathlib import Path

from companion.pretrip_findings import Findings, FindingsConfig, load_catalog


class PretripFindingsTests(unittest.TestCase):
    def setUp(self):
        self.cat = load_catalog()

    def test_catalog_loads(self):
        self.assertEqual(len(self.cat), 40)
        modes = {f["repair"]["mode"] for f in self.cat.values()}
        self.assertEqual(modes, {"driver_free", "driver_part", "service"})

    def test_roll_respects_chance_and_draws_in_range(self):
        f = Findings([], self.cat)
        self.assertEqual(f.roll(random.Random(1), FindingsConfig(chance_pct=0), 100), [])
        found = f.roll(random.Random(2), FindingsConfig(chance_pct=100, second_pct=100), 100, "ro")
        self.assertEqual(len(found), 2)
        self.assertNotEqual(found[0].id, found[1].id)
        for d in found:
            rep = self.cat[d.id]["repair"]
            self.assertTrue(rep["cost_usd"]["min"] - 5 <= d.cost <= rep["cost_usd"]["max"] + 5)
            self.assertTrue(rep["time_minutes"]["min"] <= d.minutes <= rep["time_minutes"]["max"])
            self.assertEqual(d.wait > 0, rep["mode"] == "service")
            self.assertIn(d.text, self.cat[d.id]["phone"]["ro"]["findings"])
        again = f.roll(random.Random(3), FindingsConfig(chance_pct=100, second_pct=100), 100)
        self.assertFalse({d.id for d in again} & {d.id for d in found})      # never one already open

    def test_buttons(self):
        f = Findings([], self.cat)
        d = f.roll(random.Random(5), FindingsConfig(chance_pct=100, second_pct=0), 0)[0]
        d.cost = 0
        self.assertEqual(f.button(d, "ro"), "Repară (gratis)")
        d.cost = 20
        self.assertIn("($20)", f.button(d))

    def test_repair_police_and_storage(self):
        f = Findings([], self.cat)
        f.roll(random.Random(7), FindingsConfig(chance_pct=100, second_pct=100), 10)
        cited = f.police(random.Random(1), FindingsConfig(cite_pct=100))
        self.assertTrue(all(fine >= 0 for _, fine in cited))
        self.assertEqual(f.police(random.Random(1), FindingsConfig(cite_pct=0)), [])
        with tempfile.TemporaryDirectory() as dd:
            p = Path(dd) / "ptf.json"
            f.save(p)
            g = Findings.load(p, self.cat)
            self.assertEqual([d.id for d in g.open], [d.id for d in f.open])
            first = g.open[0].id
            self.assertEqual([d.id for d in g.repair([first])], [first])
            self.assertEqual(len(g.open), 1)
            g.repair()
            self.assertEqual(g.open, [])


    def test_written_up_once_a_game_day(self):
        """0.74.25.44 (the maintainer: "5 fines for the washer fluid - far too many")."""
        from companion.pretrip_findings import CITE_AGAIN_MIN
        f = Findings([], self.cat)
        f.roll(random.Random(7), FindingsConfig(chance_pct=100, second_pct=100), 10)
        for d in f.open:
            d.hidden = False
        cfg = FindingsConfig(cite_pct=100, fine_pct=100)
        first = [d.id for d, fine in f.police(random.Random(1), cfg, 1000) if fine > 0]
        self.assertTrue(first)
        self.assertEqual([d.id for d, fine in f.police(random.Random(1), cfg, 1000 + 60) if fine > 0 and d.id in first], [])
        again = [d.id for d, fine in f.police(random.Random(1), cfg, 1000 + CITE_AGAIN_MIN + 1) if fine > 0]
        self.assertEqual(sorted(set(first) & set(again)), sorted(first))          # a day later: again
        with tempfile.TemporaryDirectory() as dd:                                 # remembered over a restart
            p = Path(dd) / "ptf.json"
            f.save(p)
            g = Findings.load(p, self.cat)
            self.assertTrue(all(d.cited == 1000 + CITE_AGAIN_MIN + 1 for d in g.open if d.id in first))


class HiddenDefectTests(unittest.TestCase):
    """0.74.23.14: a defect missed (easy pre-check) or not checked: on the truck, not shown; an officer finds it."""

    def test_hidden_kept_saved_and_revealed_by_police(self):
        import tempfile
        from pathlib import Path
        from companion.pretrip_findings import Defect, Findings, FindingsConfig
        cat = {"X": {"id": "X", "slug": "x", "zone": "lights", "frequency": {}, "repair": {},
                     "gameplay": {"fine_usd": {"min": 100, "max": 100}}}}
        f = Findings([Defect("X", hidden=True)], cat)
        self.assertEqual(f.known(), [])
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "f.json"
            f.save(p)
            g = Findings.load(p, cat)
        self.assertTrue(g.open[0].hidden)
        cited = g.police(random.Random(1), FindingsConfig(cite_pct=100, fine_pct=100))
        self.assertEqual([d.id for d, _ in cited], ["X"])
        self.assertEqual([d.id for d in g.known()], ["X"])

if __name__ == "__main__":
    unittest.main()
