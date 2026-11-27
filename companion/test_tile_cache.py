"""0.74.26: the map's tiles kept on disk - fetched once, again only when the data behind them is new; never a proxy."""
import tempfile
import unittest
from pathlib import Path

from companion import tile_cache as tc

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 20


class TileCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.calls = []
        self.answer = PNG

        def fetch(url):
            self.calls.append(url)
            if isinstance(self.answer, Exception):
                raise self.answer
            return self.answer
        self.cache = tc.TileCache(Path(self.tmp.name), fetch=fetch)

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_base_tile_is_fetched_once(self):
        u = "https://tile.openstreetmap.org/5/7/12.png"
        self.assertEqual(self.cache.get(u, now=1000.0), (PNG, "image/png"))
        self.assertEqual(self.cache.get(u, now=1000.0 + 86400), (PNG, "image/png"))
        self.assertEqual(len(self.calls), 1)

    def test_the_latest_radar_again_at_each_data_step(self):
        u = "https://mesonet.agron.iastate.edu/cache/tile.py/1.0.0/nexrad-n0q-900913/5/7/12.png"
        p = self.cache.path(u)
        self.cache.get(u)
        import os
        import time
        t = (time.time() // 300) * 300
        os.utime(p, (t + 10, t + 10))
        self.cache.get(u, now=t + 200)                       # the same 5-minute step: from disk
        self.assertEqual(len(self.calls), 1)
        self.cache.get(u, now=t + 310)                       # a new step: fetched again
        self.assertEqual(len(self.calls), 2)

    def test_offline_gives_the_last_copy_and_nothing_else_is_fetched(self):
        u = "https://gibs.earthdata.nasa.gov/wmts/x/5/12/7.png"
        self.cache.get(u, now=0.0)
        self.answer = OSError("offline")
        self.assertEqual(self.cache.get(u, now=99 * 86400)[0], PNG)       # stale, but better than a hole
        self.assertIsNone(self.cache.get("https://gibs.earthdata.nasa.gov/other.png"))
        self.assertIsNone(self.cache.get("https://example.com/a.png"))     # not one of the map's hosts
        self.assertIsNone(tc.rule("http://tile.openstreetmap.org/1/1/1.png"))
        self.assertIsNotNone(tc.rule("https://tilecache.rainviewer.com/v2/radar/1/512/3/1/2/2/0_0.png"))

    def test_trim_keeps_the_newest(self):
        for i in range(5):
            self.cache.get(f"https://tile.openstreetmap.org/5/{i}/1.png")
        self.cache.trim(keep=2)
        self.assertEqual(len(list(Path(self.tmp.name).glob("*/*.tile"))), 2)


if __name__ == "__main__":
    unittest.main()
