"""0.75.1 (the maintainer 2026-11-06, a maximized map at zoom 3: a blank band on the left, a stale strip at the edge): a map wider
than the world needs the same wrapped tile column twice - each screen column must keep its own picture."""
import re
import unittest
from pathlib import Path


class MapWrapTests(unittest.TestCase):
    def test_a_tile_is_named_by_its_screen_column(self):
        js = (Path(__file__).resolve().parent / "web" / "common" / "map.js").read_text(encoding="utf-8")
        m = re.search(r"const xx = \(\(x % n\) \+ n\) % n, id = `\$\{key\}/\$\{zt\}/\$\{(\w+)\}/\$\{y\}`", js)
        self.assertIsNotNone(m, "the tile id line moved - check the wrap fix")
        self.assertEqual(m.group(1), "x")              # not xx: two screen columns of one wrapped tile, two pictures

    def test_the_address_is_still_the_wrapped_tile(self):
        js = (Path(__file__).resolve().parent / "web" / "common" / "map.js").read_text(encoding="utf-8")
        self.assertIn('.replace("{x}", xx)', js)
        self.assertIn("tmpl(zt, xx, y)", js)


if __name__ == "__main__":
    unittest.main()
