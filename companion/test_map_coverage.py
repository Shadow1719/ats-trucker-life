import tempfile
import unittest
import zipfile
from pathlib import Path

from companion.map_coverage import Coverage


class CoverageTests(unittest.TestCase):
    def test_sectors_from_file_names_later_archive_wins_and_cache(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            base, mod = d / "base_map.scs", d / "c2c.scs"
            with zipfile.ZipFile(base, "w") as z:
                for name in ("sec+0001-0002.base", "sec+0001-0002.data", "sec+0002-0002.base"):
                    z.writestr(f"map/usa/{name}", "x")
            with zipfile.ZipFile(mod, "w") as z:
                z.writestr("map/usa/sec+0002-0002.base", "x")
                z.writestr("def/other.sii", "x")
            cov = Coverage(d)
            r = cov.scan([base, mod])
            self.assertEqual((r["read"], r["sectors"]), (2, 2))
            self.assertEqual(cov.owner(4000 * 1.5, 4000 * -1.5), "base_map.scs")      # sector (1, -2)
            self.assertEqual(cov.owner(4000 * 2.5, 4000 * -1.5), "c2c.scs")           # the mod over the base
            self.assertIsNone(cov.owner(0, 0))
            again = Coverage(d).scan([base, mod])
            self.assertEqual(again["read"], 0)                                         # nothing changed: from cache


if __name__ == "__main__":
    unittest.main()
