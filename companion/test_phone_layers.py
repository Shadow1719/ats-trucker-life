"""0.74.26 (the maintainer: "the layers I leave on in the app's map show on the phone too"): the phone map's clouds,
temperature, wind and alerts (phone_map.py) - drawn only when their switch is on."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from companion import phone_map as pmod
from companion.wind_grid import Grid


def grid():
    lats = [30.0, 35.0, 40.0, 45.0]
    lons = [-130.0, -125.0, -120.0, -115.0]
    u = [[5.0] * 4 for _ in lats]
    v = [[0.0] * 4 for _ in lats]
    t = [[30.0] * 4 for _ in lats]
    return Grid("2026-11-03T00:00:00Z", lats, lons, u, v, t)


class PhoneLayerTests(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.pm = pmod.PhoneMap(Path(self.tmp.name))
        blank = Image.new("RGBA", (256, 256), (20, 30, 40, 255))
        p = mock.patch.object(self.pm, "tile", return_value=blank)
        p.start()
        self.addCleanup(p.stop)

    def render(self, layers, **kw):
        return self.pm.render((38.58, -121.49), None, False, marker=False, base="osm", layers=layers, grids=[grid()], **kw)

    def test_temperature_shows_only_when_on(self):
        off = self.render({})
        on = self.render({"temp": True})
        px = (144, 200)
        self.assertEqual(off.getpixel(px), (20, 30, 40))
        self.assertNotEqual(on.getpixel(px), (20, 30, 40))         # 30 C: the app's orange over the map

    def test_wind_and_alerts_draw_over_the_map(self):
        plain = self.render({})
        windy = self.render({"wind": True})
        self.assertNotEqual(list(plain.getdata()), list(windy.getdata()))
        alerts = [{"color": "#e000e0", "polys": [[[-121.6, 38.5], [-121.4, 38.5], [-121.4, 38.7], [-121.6, 38.7]]]}]
        warned = self.render({"alerts": True}, alerts=alerts)
        self.assertNotEqual(list(plain.getdata()), list(warned.getdata()))
        x, y = self.pm.pixel((38.6, -121.5))
        left, top = self.pm.origin((38.58, -121.49))
        r, g, b = warned.getpixel((int(x - left), int(y - top)))
        self.assertLess(abs(r - 20) + abs(b - 40), 120)           # a faint fill, the map still shows through

    def test_the_colours_and_the_redraw_key(self):
        self.assertEqual(pmod.alert_color("Tornado Warning"), "#e000e0")
        self.assertEqual(pmod.PhoneMap.tcolor(-50), (150, 90, 210))
        self.assertEqual(pmod.PhoneMap.tcolor(45), (150, 25, 70))
        lat, lon = pmod.PhoneMap.lonlat(*self.pm.pixel((38.58, -121.49)), self.pm.zoom)
        self.assertAlmostEqual(lat, 38.58, places=3)
        self.assertAlmostEqual(lon, -121.49, places=3)


if __name__ == "__main__":
    unittest.main()
