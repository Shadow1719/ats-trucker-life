"""0.42: paint colors from the save + matching the probe's read-only paint finder."""
import unittest

from companion.paint_check import matches, parse_color, parse_float


class PaintCheckTests(unittest.TestCase):
    def test_parse(self):
        self.assertAlmostEqual(parse_float("&3ebb7e91"), 0.366, places=3)
        self.assertEqual(parse_color("(1, 0, 0)"), [1.0, 0.0, 0.0])
        self.assertEqual(parse_color("(&3ebb7e91, &3ea7c84b, &3e8ebee0)"), [0.366, 0.328, 0.279])
        self.assertIsNone(parse_color("nil"))

    def test_matches(self):
        saved = {"base_color": [0.366, 0.328, 0.279], "mask_r_color": [1, 0, 0], "mask_g_color": [0, 1, 0],
                 "mask_b_color": [0, 0, 1]}
        live = {k: list(v) for k, v in saved.items()}
        self.assertTrue(matches(live, saved))
        live["base_color"] = [0.5, 0.328, 0.279]                 # another truck or a repaint
        self.assertFalse(matches(live, saved))
        self.assertFalse(matches(live, None))
        self.assertFalse(matches({"base_color": [0.366, 0.328, 0.279]}, saved))   # one color is not enough


if __name__ == "__main__":
    unittest.main()
