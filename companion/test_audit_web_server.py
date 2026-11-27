"""WEB-05 / WEB-06 / WEB-07 (audit 2026-11-03): the local page server checks the Host, takes /api/do as JSON from its
own origin only, sends a CSP / no-referrer / frame policy on its pages, and opens windows with the token in the
fragment."""
import http.client
import json
import re
import unittest
from pathlib import Path

from companion import ui_web


class ServerHeaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ui_web.UiServer(token="tok")
        cls.srv.start()
        cls.srv.update({"hello": 1})

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()

    def req(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.port, timeout=5)
        h = {"Host": f"127.0.0.1:{self.srv.port}"}
        h.update(headers or {})
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        out = r.status, dict((k.lower(), v) for k, v in r.getheaders()), r.read()
        c.close()
        return out

    def post(self, body, ctype="application/json", **headers):
        data = json.dumps(body).encode()
        return self.req("POST", "/api/do?k=tok", data, {"Content-Type": ctype, **headers})[0]

    def test_a_foreign_host_is_refused(self):
        """DNS rebinding: evil.example resolved to 127.0.0.1 - neither the API nor the static pages answer it."""
        self.assertEqual(self.req("GET", "/api/state?k=tok")[0], 200)
        self.assertEqual(self.req("GET", "/api/state?k=tok", headers={"Host": f"localhost:{self.srv.port}"})[0], 200)
        self.assertEqual(self.req("GET", "/api/state?k=tok", headers={"Host": f"evil.example:{self.srv.port}"})[0], 403)
        self.assertEqual(self.req("GET", "/v6/", headers={"Host": "evil.example"})[0], 403)
        self.assertEqual(self.post({"a": "button", "b": "cb_police"}, Host=f"evil.example:{self.srv.port}"), 403)
        self.srv.take()

    def test_do_takes_json_from_our_origin_only(self):
        self.assertEqual(self.post({"a": "x"}), 200)
        self.assertEqual(self.post({"a": "x"}, "application/json; charset=utf-8",
                                   Origin=f"http://127.0.0.1:{self.srv.port}"), 200)
        self.assertEqual(self.srv.take(), [{"a": "x"}, {"a": "x"}])
        self.assertEqual(self.post({"a": "y"}, "text/plain"), 403)                       # <form enctype=text/plain>
        self.assertEqual(self.post({"a": "y"}, "application/x-www-form-urlencoded"), 403)
        self.assertEqual(self.post({"a": "y"}, Origin="https://evil.example"), 403)
        self.assertEqual(self.post({"a": "y"}, Origin="null"), 403)
        self.assertEqual(self.srv.take(), [])

    def test_pages_carry_the_csp(self):
        for page in ("/v6/", "/v7/", "/map/", "/panels/"):
            code, h, body = self.req("GET", page)
            self.assertEqual(code, 200, page)
            csp = h.get("content-security-policy", "")
            self.assertIn("script-src 'self'", csp)
            self.assertNotIn("unsafe-inline' ;", csp.replace("style-src 'self' 'unsafe-inline';", ""))
            self.assertNotIn("'unsafe-eval'", csp)
            self.assertIn("frame-ancestors 'self'", csp)
            self.assertEqual(h.get("referrer-policy"), "no-referrer")
            # nothing the CSP would block: no inline <script> body, no on*= handler in the page
            self.assertIsNone(re.search(rb"<script(?![^>]*\ssrc=)[^>]*>", body), page)
            self.assertIsNone(re.search(rb"\son[a-z]+\s*=", body), page)
        self.assertEqual(self.req("GET", "/api/state?k=tok")[1].get("referrer-policy"), "no-referrer")

    def test_the_outside_hosts_the_pages_fetch_are_allowed(self):
        """Every https host a page fetch()es is in connect-src (tiles and pictures go through img-src https:)."""
        csp = self.req("GET", "/v6/")[1]["content-security-policy"]
        connect = re.search(r"connect-src ([^;]+)", csp).group(1).split()
        web = Path(ui_web.WEB)
        for js in web.rglob("*.js"):
            for host in re.findall(r"fetch\(`(https://[^/`$]+)", js.read_text(encoding="utf-8")):
                self.assertIn(host, connect, f"{js.name}: {host}")

    def test_windows_get_the_token_in_the_fragment(self):
        url = self.srv.window_url("v6")
        self.assertTrue(url.endswith("/v6/#k=tok"), url)
        self.assertNotIn("?", url)
        self.assertNotIn("tok", self.srv.plain(url))


if __name__ == "__main__":
    unittest.main()
