"""2026-11-06 (the maintainer: "download all the tiles in the background, not wait for my zoom" + "a manual day / night switch
+ auto"): the order the map's tiles are drawn ahead in, the styles, a cached tile skipped; the map's day / night
button and what the app tells it."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from companion import map_prefetch as mp
from companion import ofm_tiles as ot


class PlanTests(unittest.TestCase):
    def test_truck_first_then_the_view_then_the_whole_area(self):
        box = (45.0, -115.0, 50.0, -110.0)
        urls = mp.plan((47.0, -112.0), {"lat": 30.0, "lon": -90.0, "zoom": 7}, box, ["light"])   # the view elsewhere
        z = [int(u[len(ot.PREFIX):].split("/")[1]) for u in urls]
        self.assertEqual(z[0], 14)                                  # street level round the truck first
        self.assertEqual(len(urls), len(set(urls)))                 # nothing twice
        first_area = urls.index(f"{ot.PREFIX}light/3/{mp.tile_of(47.0, -112.0, 3)[0]}/{mp.tile_of(47.0, -112.0, 3)[1]}.png")
        self.assertGreater(first_area, 0)
        self.assertTrue(all(zz <= mp.AREA_MAXZ for zz in z[first_area:]))
        tx, ty = mp.tile_of(47.0, -112.0, 9)
        area9 = [u for u in urls[first_area:] if "/9/" in u]
        self.assertEqual(area9[0], f"{ot.PREFIX}light/9/{tx}/{ty}.png")   # the area: nearest to the truck first

    def test_styles_follow_the_map(self):
        g = lambda d: d.get                                          # noqa: E731
        self.assertEqual(mp.styles_for(g({"map_base": "light", "map_night_auto": True})), ["light", "dark"])
        self.assertEqual(mp.styles_for(g({"map_base": "dark", "map_night_auto": False})), ["dark"])
        self.assertEqual(mp.styles_for(g({"map_base": "osm", "map_night_auto": True})), ["light"])
        self.assertEqual(mp.styles_for(g({"map_base": "satellite"})), ["roads"])

    def test_the_game_area_is_a_box_round_the_cities(self):
        s, w, n, e = mp.area_box()
        self.assertTrue(20 < s < n < 75 and -180 < w < e < -50)
        self.assertLess(sum(len(mp.area_tiles((s, w, n, e), z)) for z in range(3, mp.AREA_MAXZ + 1)), 20000)

    def test_a_cached_tile_is_skipped_and_the_rest_drawn(self):
        from companion import tile_cache as tc
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(mp, "area_box", return_value=None), \
                mock.patch.object(mp, "TRUCK_RINGS", {14: 0}):
            cache = tc.TileCache(Path(tmp), fetch=lambda u: b"")
            got = []
            cache.get = lambda u: got.append(u) or (b"png", "image/png")
            settings = {"map_base": "dark", "map_night_auto": False}
            p = mp.Prefetcher(cache, settings.get, lambda: (47.0, -112.0), lambda: False)
            have = mp.plan((47.0, -112.0), None, None, ["dark"])[0]
            cache.path(have).parent.mkdir(parents=True, exist_ok=True)
            cache.path(have).write_bytes(b"x")                       # already on disk
            self.assertTrue(p._fresh(have, time.time()))
            p.start()
            time.sleep(0.5)
            p.stop.set()
            p.join(3)
            self.assertNotIn(have, got)


class DayNightTests(unittest.TestCase):
    def test_the_map_has_its_button_and_the_page_sends_both_settings(self):
        web = Path(__file__).resolve().parent / "web" / "common"
        js, core = (web / "map.js").read_text(encoding="utf-8"), (web / "core.js").read_text(encoding="utf-8")
        self.assertIn('data-dn="1"', js)
        self.assertIn('DAYNIGHT_NEXT = {auto: "day", day: "night", night: "auto"}', js)
        self.assertIn('key: "map_night_auto", value: m === "auto"', core)
        self.assertIn('key: "map_base", value: m === "night" ? "dark" : "light"', core)

    def test_the_app_tells_the_map_its_mode(self):
        src = (Path(__file__).resolve().parent / "live_ui.py").read_text(encoding="utf-8")
        self.assertIn('out["opts"]["map_daynight"]', src)


if __name__ == "__main__":
    unittest.main()
