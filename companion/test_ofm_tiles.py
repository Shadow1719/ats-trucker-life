"""2026-11-06 (the maintainer: "change the map"): our base map tiles drawn from an OpenFreeMap vector tile (ofm_tiles.py) -
a vector tile made here (water, a motorway, a town), drawn light / dark / roads-only; our addresses checked; the app's
tile cache serves them without asking any server for a picture."""
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock


def _varint(v):
    out = bytearray()
    while True:
        b = v & 0x7F
        v >>= 7
        out.append(b | (0x80 if v else 0))
        if not v:
            return bytes(out)


def _field(n, wt, payload):
    key = _varint((n << 3) | wt)
    if wt == 0:
        return key + _varint(payload)
    return key + _varint(len(payload)) + payload


def _zz(v):
    return (v << 1) ^ (v >> 31)


def _geom(kind, pts):
    """MoveTo the first point, LineTo the rest (+ ClosePath for a polygon)."""
    out, x, y = [], 0, 0
    out.append((1 & 7) | (1 << 3))
    out += [_zz(pts[0][0] - x), _zz(pts[0][1] - y)]
    x, y = pts[0]
    if len(pts) > 1:
        out.append((2 & 7) | ((len(pts) - 1) << 3))
        for px, py in pts[1:]:
            out += [_zz(px - x), _zz(py - y)]
            x, y = px, py
    if kind == 3:
        out.append(7 | (1 << 3))
    return b"".join(_varint(v) for v in out)


def _layer(name, feats):
    """feats: (type, {key: str value}, points)"""
    keys, vals, body = [], [], b""
    for typ, props, pts in feats:
        tags = []
        for k, v in props.items():
            if k not in keys:
                keys.append(k)
            if v not in vals:
                vals.append(v)
            tags += [keys.index(k), vals.index(v)]
        f = _field(2, 2, b"".join(_varint(t) for t in tags)) + _field(3, 0, typ) + _field(4, 2, _geom(typ, pts))
        body += _field(2, 2, f)
    out = _field(15, 0, 2) + _field(1, 2, name.encode()) + body
    out += b"".join(_field(3, 2, k.encode()) for k in keys)
    out += b"".join(_field(4, 2, _field(1, 2, v.encode())) for v in vals)
    out += _field(5, 0, 4096)
    return _field(3, 2, out)


def vector_tile() -> bytes:
    return (_layer("water", [(3, {"class": "lake"}, [(0, 0), (2048, 0), (2048, 2048), (0, 2048)])])
            + _layer("transportation", [(2, {"class": "motorway"}, [(0, 3072), (4096, 3072)])])
            + _layer("place", [(1, {"class": "town", "name": "Testville"}, [(3072, 1024)])]))


class OfmTilesTests(unittest.TestCase):
    def png(self, style, z=11):
        from PIL import Image
        from companion import ofm_tiles as ot
        data = ot.render(z, 100, 200, style, data=vector_tile())
        return Image.open(io.BytesIO(data)).convert("RGBA")

    def test_the_vector_tile_is_read(self):
        from companion import ofm_tiles as ot
        layers = ot.decode(vector_tile())
        self.assertEqual(set(layers), {"water", "transportation", "place"})
        ext, rows = layers["transportation"]
        self.assertEqual(ext, 4096)
        typ, props, geom = rows[0]
        self.assertEqual((typ, props), (2, {"class": "motorway"}))
        self.assertEqual(ot._geometry(geom), [[(0, 3072), (4096, 3072)]])
        self.assertEqual(layers["place"][1][0][1]["name"], "Testville")

    def test_light_and_dark_draw_water_road_and_land(self):
        from companion import ofm_tiles as ot
        for style in ("light", "dark"):
            im = self.png(style)
            pal = ot.STYLES[style]
            water, land, road = im.getpixel((40, 40))[:3], im.getpixel((200, 40))[:3], im.getpixel((128, 192))[:3]
            near = lambda a, b: max(abs(x - y) for x, y in zip(a, b)) <= 8     # noqa: E731 - the 2x picture scaled down
            self.assertTrue(near(water, pal["water"]), (style, water))
            self.assertTrue(near(land, pal["bg"]), (style, land))
            self.assertTrue(near(road, pal["motorway"]), (style, road))

    def test_roads_only_is_transparent_but_the_road(self):
        im = self.png("roads")
        self.assertEqual(im.getpixel((40, 40))[3], 0)                 # the lake is not drawn
        r, g, b, a = im.getpixel((128, 192))
        self.assertGreater(a, 200)
        self.assertGreater(r, 200)
        self.assertLess(b, 150)                                       # amber

    def test_zoomed_past_the_data_draws_a_quarter(self):
        from companion import ofm_tiles as ot
        from PIL import Image
        seen = []

        def fetch(z, x, y):
            seen.append((z, x, y))
            return vector_tile()
        im = Image.open(io.BytesIO(ot.render(15, 2 * 100 * 2, 2 * 200 * 2 + 1, "light", fetch=fetch)))   # z15 from z14
        self.assertEqual(seen, [(14, 400 >> 1, 801 >> 1)])
        self.assertEqual(im.size, (256, 256))

    def test_our_addresses(self):
        from companion import ofm_tiles as ot
        self.assertEqual(ot.parse(ot.PREFIX + "dark/5/3/7.png"), ("dark", 5, 3, 7))
        for bad in (ot.PREFIX + "evil/5/3/7.png", ot.PREFIX + "dark/5/99/7.png", ot.PREFIX + "dark/5/3/7.jpg",
                    "https://tiles.openfreemap.org/planet/x/5/3/7.pbf", ot.PREFIX + "dark/../5/3/7.png"):
            with self.assertRaises(ValueError, msg=bad):
                ot.parse(bad)
        with self.assertRaises(ValueError):
            ot.get("https://evil.net/planet")

    def test_the_tile_cache_draws_ours_and_keeps_both(self):
        from companion import ofm_tiles as ot, tile_cache as tc
        calls = []
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(ot, "vector", side_effect=lambda z, x, y: calls.append((z, x, y)) or vector_tile()):
            cache = tc.TileCache(Path(tmp), fetch=lambda url: self.fail(f"asked a server for {url}"))
            url = ot.PREFIX + "light/11/100/200.png"
            got = cache.get(url)
            self.assertIsNotNone(got)
            self.assertEqual(got[1], "image/png")
            again = cache.get(url)
            self.assertEqual(again[0], got[0])
            self.assertEqual(calls, [(11, 100, 200)])                 # drawn once, then from the disk
            self.assertEqual(len(list(Path(tmp).glob("*/*.tile"))), 1)   # 2026-11-06: z<13 vectors stay in memory
            cache.get(ot.PREFIX + "light/13/100/200.png")
            self.assertEqual(len(list(Path(tmp).glob("*/*.tile"))), 3)   # z13+: the picture and its vector tile

    def test_the_map_page_asks_for_ours(self):
        js = (Path(__file__).resolve().parent / "web" / "common" / "map.js").read_text(encoding="utf-8")
        self.assertNotIn("https://tile.openstreetmap.org/{z}", js)
        self.assertIn("https://tiles.openfreemap.org/tl/dark/{z}/{x}/{y}.png", js)
        self.assertIn("tiles\\.openfreemap\\.org", js)


if __name__ == "__main__":
    unittest.main()
