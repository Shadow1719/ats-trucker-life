import io
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from companion.phone_map import PhoneMap, WIDTH, HEIGHT


def tile(colour):
    image = Image.new('RGBA', (256, 256), colour)
    out = io.BytesIO(); image.save(out, format='PNG'); return out.getvalue()


class PhoneMapTests(unittest.TestCase):
    def test_centred_marker_radar_composite_and_atomic_two_slot_publish(self):
        calls = []
        def fetch(url):
            calls.append(url)
            if '/v2/radar/' in url: return tile((0, 0, 255, 255))
            if 'Reference_' in url: return tile((0, 0, 0, 0))
            return tile((0, 128, 0, 255))
        with tempfile.TemporaryDirectory() as folder:
            service = PhoneMap(folder, fetch)
            frame = {'host': 'https://tilecache.rainviewer.com', 'path': '/v2/radar/test', 'time': int(time.time())}
            image = service.render([41, -88], frame)
            self.assertEqual(image.size, (WIDTH, HEIGHT))
            self.assertEqual(image.getpixel((WIDTH//2, HEIGHT//2)), (23, 216, 176))
            self.assertGreater(image.getpixel((30, 100))[2], 150)
            count = len(calls); service.render([41, -88], frame)
            self.assertEqual(len(calls), count)  # cached neighbourhood
            service._work([41, -88], frame, False, ('test',))
            with Image.open(Path(folder)/'phone-map/frame-1.png') as saved:
                self.assertEqual(saved.size, (WIDTH, HEIGHT))
            service._work([41, -88], frame, False, ('test2',))
            self.assertEqual(len(list((Path(folder)/'phone-map').glob('frame-*'))), 2)   # + tiles/ (0.64.4 disk cache)
            self.assertTrue(any((Path(folder)/'phone-map'/'tiles').iterdir()))
            self.assertEqual(service.result['map_slot'], 0)

    def test_roads_are_widened_and_drawn_amber(self):
        road = Image.new('RGBA', (256, 256), (0, 0, 0, 0))
        for x in range(256):
            road.putpixel((x, 128), (117, 121, 39, 200))            # GIBS: 1 px olive road
            road.putpixel((x, 40), (156, 158, 162, 255))            # a grey border: not a road
        buf = io.BytesIO(); road.save(buf, format='PNG')
        service = PhoneMap('.', lambda url: buf.getvalue())
        out = service.roads(0, 0)
        self.assertEqual(out.size, (WIDTH, HEIGHT))
        col = [out.getpixel((50, y)) for y in range(HEIGHT)]
        amber = [y for y, c in enumerate(col) if c[3] > 150 and c[0] > 200 and c[2] < 150]
        self.assertTrue(amber)                                      # the road shows
        self.assertFalse(any(c[3] > 40 for c in col[15:25]))       # the border is left to the reference layer

    def test_live_arrow_gets_position_and_no_marker_in_image(self):
        with tempfile.TemporaryDirectory() as folder:
            service = PhoneMap(folder, lambda url: tile((0, 0, 0, 0)) if 'Reference_' in url else tile((0, 128, 0, 255)))
            image = service.render([41, -88], None, marker=False)
            self.assertNotEqual(image.getpixel((WIDTH//2, HEIGHT//2)), (23, 216, 176))
            arrow = service.render([41, -88], None, bearing=90)
            self.assertEqual(arrow.getpixel((WIDTH//2+5, HEIGHT//2)), (23, 216, 176))   # points east
            service._work([41, -88], None, False, ('k',), live_arrow=True)
            from companion.radar_weather import ats_latlon
            pos = [-30000.0, 0.0, -20000.0]
            ll = ats_latlon(pos)
            service.result['_origin'] = service.origin(ll); service.key = None
            with patch('threading.Thread'):
                r = service.tick(ll, None, True, live_arrow=True, north=2.5, pos=pos)
            self.assertAlmostEqual(float(r['map_tx']), WIDTH/2, delta=1)
            self.assertAlmostEqual(float(r['map_ty']), HEIGHT/2, delta=1)
            self.assertEqual(r['map_north'], '2.5')
            jx = [float(v) for v in r['map_j'].split(',')]
            self.assertGreater(jx[0], 0)                            # game +x = east = right
            self.assertGreater(jx[3], 0)                            # game +z = south = down
            self.assertNotIn('_origin', r)

    def test_switching_from_the_game_base_to_the_radar_map(self):
        # 0.74.19 (the maintainer: a TypeError box every second after choosing "Like the radar window")
        with tempfile.TemporaryDirectory() as folder:
            m = PhoneMap(folder)
            m.key = ('game', 120, 34, 'None', False, None, False, 12.0)        # left by the game base
            m.busy = True                                                     # no download in this test
            out = m.tick((38.6, -90.2), None, True, base='satellite')
            self.assertEqual(out.get('map_ready'), 0)

    def test_no_network_when_off_or_position_unknown(self):
        def fail(_): raise AssertionError('No request expected')
        service = PhoneMap('.', fail)
        for ll, enabled in ((None, True), ([41, -88], False), ([float('nan'), 0], True)):
            self.assertEqual(service.tick(ll, None, enabled)['map_ready'], 0)
        self.assertFalse(service.busy)

    def test_stationary_map_keeps_freshness_without_redownloading(self):
        service = PhoneMap('.')
        service.key = (2920, 3070, 'None', False)
        from companion.radar_weather import tile_point
        x, y, px, py = tile_point([41, -88], 8)                # 0.69.7: zoom 8
        # 0.74.26: + the layers that are on, the grid's time, the cloud step, the alerts (none here)
        service.key = ((x*256+px)//4, (y*256+py)//4, 'None', False, None, 'satellite', (), None, None, None)
        service.result = {'map_ready': 1, 'map_at': '1'}
        with patch('threading.Thread') as thread:
            result = service.tick([41, -88], None, True)
        thread.assert_not_called()
        self.assertGreater(int(result['map_at']), 1)

    def test_untrusted_radar_metadata_is_not_requested_and_teleport_hides_old_map(self):
        service = PhoneMap('.')
        service.key = (0, 0, 'old', False)
        service.result = {'map_ready': 1}
        with patch('threading.Thread') as thread:
            result = service.tick([41, -88], {'host': 'https://evil.invalid', 'path': '/secret', 'time': time.time()}, True)
        self.assertEqual(result['map_ready'], 0)
        self.assertIsNone(thread.call_args.kwargs['args'][1])

    def test_failed_download_does_not_publish_partial_map(self):
        def fail(_): raise OSError('offline')
        with tempfile.TemporaryDirectory() as folder:
            service = PhoneMap(folder, fail)
            service._work([41, -88], None, False, ('test',))
            self.assertEqual(service.result['map_ready'], 0)
            self.assertFalse(service.busy)
            self.assertFalse((Path(folder)/'phone-map').exists())
