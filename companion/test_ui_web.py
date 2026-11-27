"""0.56: the local server of the web UIs (v6 / v7) and the settings they may change."""
import json
import unittest
import urllib.error
import urllib.request

from companion import ui_state, ui_web


class CleanValueTests(unittest.TestCase):
    def test_requests_go_through_the_one_settings_list(self):
        """0.69: the pages change any setting by feature + key; the app checks it (set_value), never the page."""
        calls = []

        class App(ui_web.WebUiMixin):
            def set_value(self, f, k, v):
                calls.append(("set", f, k, v))
                return True, v, None

            def restore_feature(self, f):
                calls.append(("restore", f))

            def run_action(self, f, a, arg=None):
                calls.append(("action", f, a, arg))
        app = App()
        app.t = lambda k, **kw: k
        app._log = lambda *a: None
        app._web_feed = lambda force=False: None
        app._web_request({"a": "setv", "f": "lights", "key": "s.lights_factor", "value": 9})
        app._web_request({"a": "set", "key": "wx_source", "value": "live"})       # the map pages
        app._web_request({"a": "restore", "f": "traffic"})
        app._web_request({"a": "action", "f": "rain_mod", "id": "rain_apply"})
        app._web_request({"a": "action", "f": "rain_mod", "id": "econ_build"})    # not this feature's button
        self.assertEqual(calls, [("set", "lights", "s.lights_factor", 9), ("set", "live_wx", "s.wx_source", "live"),
                                 ("restore", "traffic"), ("action", "rain_mod", "rain_apply", None)])

    def test_needs_block_counts_only_present_supplies(self):
        class N:
            class config:
                enabled, warn_at, stock_enabled, carry_enabled = True, 75, True, True
            level = {"fatigue": 10, "thirst": 80, "hunger": 20, "stretch": 5}
            stock, have, hidden, hidden_cap, carry, food_pending = {"water": 3}, {"water"}, {}, {}, {}, False

            def _cap(self, tag):
                return 6
        from companion.actions_needs import needs_block      # 0.74.26: the needs addon owns it
        out = needs_block(N(), lambda k, **kw: k)
        self.assertEqual([s["tag"] for s in out["supplies"]], ["water"])
        self.assertEqual(out["levels"]["thirst"], 80)


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ui_web.UiServer(token="tok")
        cls.srv.start()
        cls.base = f"http://127.0.0.1:{cls.srv.port}"
        cls.srv.update({"hello": 1})

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()

    def get(self, path):
        try:
            with urllib.request.urlopen(self.base + path, timeout=5) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, b""

    def post(self, path, body):
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code

    def test_state_needs_the_token(self):
        self.assertEqual(self.get("/api/state?k=tok"), (200, b'{"hello": 1}'))
        self.assertEqual(self.get("/api/state?k=bad")[0], 403)
        self.assertEqual(self.get("/api/state")[0], 403)

    def test_requests_are_queued_for_the_app_thread(self):
        self.assertEqual(self.post("/api/do?k=tok", {"a": "button", "b": "cb_police"}), 200)
        self.assertEqual(self.post("/api/do?k=bad", {"a": "button", "b": "cb_police"}), 403)
        self.assertEqual(self.post("/api/do?k=tok", ["not", "a", "dict"]), 400)
        self.assertEqual(self.srv.take(), [{"a": "button", "b": "cb_police"}])
        self.assertEqual(self.srv.take(), [])

    def test_static_pages_and_nothing_outside(self):
        code, body = self.get("/v6/")
        self.assertEqual(code, 200)
        self.assertIn(b"v6.js", body)
        self.assertEqual(self.get("/v7/v7.js")[0], 200)
        self.assertEqual(self.get("/common/core.js")[0], 200)
        self.assertEqual(self.get("/../ui_web.py")[0], 404)
        self.assertEqual(self.get("/v6/..%2F..%2Fui_web.py")[0], 404)
        self.assertEqual(self.get("/v6/nothing.js")[0], 404)

    def test_server_listens_on_loopback_only(self):
        self.assertEqual(self.srv.server.server_address[0], "127.0.0.1")


if __name__ == "__main__":
    unittest.main()


class WatchTests(unittest.TestCase):
    """The web window: closing it closes the app; a window that dies at once never does."""

    def make(self):
        import time as _t

        class Root:
            def __init__(self):
                self.shown = False

            def after(self, *a):
                pass

            def deiconify(self):
                self.shown = True

        class Proc:
            def poll(self):
                return 0

        class App(ui_web.WebUiMixin):
            pass
        app = App()
        app.root, app.ui_server, app._web_shown, app._web_proc = Root(), ui_web.UiServer(token="t"), "v6", Proc()
        app.ui_server.port = 1
        app.closed = False
        app.on_close = lambda: setattr(app, "closed", True)
        app._log = lambda *a: None
        return app, _t

    def test_closing_the_window_closes_the_app(self):
        app, _t = self.make()
        app._web_t0 = _t.monotonic() - 60
        app._web_watch()
        self.assertTrue(app.closed)

    def test_a_window_that_dies_at_once_shows_v5_instead(self):
        import webbrowser
        app, _t = self.make()
        app._web_t0 = _t.monotonic()
        opened = []
        orig, webbrowser.open = webbrowser.open, opened.append
        try:
            app._web_watch()
        finally:
            webbrowser.open = orig
        self.assertFalse(app.closed)
        self.assertTrue(app.root.shown)
        self.assertEqual(len(opened), 1)
