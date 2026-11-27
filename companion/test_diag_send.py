"""0.76.0: Send to Trucker Life support - the upload to /v1/diag and the card's confirmation."""
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from companion import host
from companion.i18n import tr

ROOT = Path(__file__).resolve().parent


class SendDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.zip = self.tmp / "d.zip"
        self.zip.write_bytes(b"PK\x03\x04" + b"x" * 40)

    def test_posts_the_zip_and_returns_the_code(self):
        seen = {}

        class R(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self, *a): return False

        def fake(req, timeout=0):
            seen.update(url=req.full_url, data=req.data, ver=req.get_header("X-tl-version"), method=req.get_method())
            return R(json.dumps({"ok": True, "code": "TL-7F3K", "posted": True}).encode())
        with mock.patch("urllib.request.urlopen", fake):
            got = host.send_diagnostics(self.zip, "0.76.0", base="https://w.test")
        self.assertEqual(got["code"], "TL-7F3K")
        self.assertEqual(seen["url"], "https://w.test/v1/diag")
        self.assertEqual(seen["method"], "POST")
        self.assertEqual(seen["ver"], "0.76.0")
        self.assertEqual(seen["data"], self.zip.read_bytes())

    def test_refusals_and_offline(self):
        err = urllib.error.HTTPError("u", 429, "x", {}, io.BytesIO(b'{"ok": false, "error": "rate_limited"}'))
        with mock.patch("urllib.request.urlopen", side_effect=err):
            self.assertEqual(host.send_diagnostics(self.zip, "1", base="https://w.test")["error"], "rate_limited")
        with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("down")):
            self.assertEqual(host.send_diagnostics(self.zip, "1", base="https://w.test")["error"], "offline")

    def test_the_card_asks_first(self):
        from companion import settings_schema as ss
        general = next(f for f in ss.features() if f.id == "general")
        self.assertIn(("diag_send", "diag_send"), tuple(general.actions))
        js = (ROOT / "web" / "common" / "settings.js").read_text(encoding="utf-8")
        self.assertIn('const ASK = {diag_send: "diag_send"}', js)
        self.assertIn('arg: "confirmed"', js)
        for k in ("diag_send", "diag_send_t", "diag_send_b", "diag_send_go", "diag_send_no", "diag_sent", "diag_fail"):
            self.assertNotEqual(tr(k, "en"), k)
        self.assertIn("{c}", tr("diag_sent", "en"))


if __name__ == "__main__":
    unittest.main()
