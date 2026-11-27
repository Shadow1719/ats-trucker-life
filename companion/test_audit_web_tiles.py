"""WEB-03 (audit 2026-11-03): the tile cache fetches only the map's own hosts (anchored, not a prefix regex), follows
no redirects, takes only images and caps the body."""
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from companion import tile_cache as tc

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 20


class RuleTests(unittest.TestCase):
    def test_hosts_are_anchored(self):
        for good in ("https://tilecache.rainviewer.com/v2/radar/1/512/3/1/2/2/0_0.png",
                     "https://rainviewer.com/x.png",
                     "https://tile.openstreetmap.org/5/7/12.png",
                     "https://gibs.earthdata.nasa.gov/wmts/x.png",
                     "https://mesonet.agron.iastate.edu/cache/x.png",
                     "https://view.eumetsat.int/geoserver/x.png"):
            self.assertIsNotNone(tc.rule(good), good)
        for bad in ("https://evilrainviewer.com/x.png",
                    "https://attacker-rainviewer.com/p",
                    "https://rainviewer.com.evil.net/x.png",
                    "https://tile.openstreetmap.org.evil.net/1/1/1.png",
                    "https://evil.net/https://tile.openstreetmap.org/1.png",
                    "https://user@tile.openstreetmap.org/1/1/1.png",
                    "https://tile.openstreetmap.org:8443/1/1/1.png",
                    "http://tile.openstreetmap.org/1/1/1.png",
                    "https://tile.openstreetmap.org\\@evil.net/1.png",
                    "", None):
            self.assertIsNone(tc.rule(bad), bad)


class _H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):  # noqa: N802
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/png")
            self.end_headers()
            return
        if self.path == "/html":
            body, kind = b"<html>secret</html>", "text/html"
        elif self.path == "/huge":
            body, kind = PNG + b"x" * (5 << 20), "image/png"     # 5 MB: past the 4 MB cap
        else:
            body, kind = PNG, "image/png"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class FetchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), _H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def test_an_image_is_fetched(self):
        self.assertEqual(tc.TileCache._fetch(self.base + "/png"), PNG)

    def test_a_redirect_is_not_followed(self):
        with self.assertRaises(Exception):
            tc.TileCache._fetch(self.base + "/redirect")

    def test_not_an_image_is_refused(self):
        with self.assertRaises(OSError):
            tc.TileCache._fetch(self.base + "/html")

    def test_the_body_is_capped(self):
        with self.assertRaises(OSError):
            tc.TileCache._fetch(self.base + "/huge")


class GetTests(unittest.TestCase):
    def test_a_non_image_answer_is_neither_stored_nor_served(self):
        with tempfile.TemporaryDirectory() as d:
            cache = tc.TileCache(Path(d), fetch=lambda url: b"<html>router admin</html>")
            self.assertIsNone(cache.get("https://tile.openstreetmap.org/5/7/12.png"))
            self.assertEqual(list(Path(d).rglob("*.tile")), [])


if __name__ == "__main__":
    unittest.main()
