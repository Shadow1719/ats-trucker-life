"""0.74.25.29: the debug cards live in the Dev Tools window (dev builds), never in Settings; Base has none."""
import json
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from companion import edition, settings_schema as ss, ui_state, ui_web


def fake_app():
    return SimpleNamespace(t=lambda k, **kw: k, settings={}, _profile_name="")


class SchemaTests(unittest.TestCase):
    def test_settings_never_shows_a_debug_card(self):
        sch = ui_state.schema(fake_app())
        debug = {f.id for f in ss.features() if f.debug}
        self.assertTrue(debug)
        self.assertFalse(debug & {f["id"] for f in sch["features"]})
        self.assertNotIn("debug", [c["id"] for c in sch["cats"]])

    def test_dev_tools_gets_only_the_debug_cards(self):
        sch = ui_state.schema(fake_app(), dev=True)
        ids = {f["id"] for f in sch["features"]}
        self.assertEqual(ids, {f.id for f in ss.features() if f.debug})
        self.assertTrue(all(fid in sch["order"] for fid in ids))

    def test_the_debug_switch_is_gone_from_general(self):
        general = next(f for f in ss.features() if f.id == "general")
        self.assertNotIn("s.debug_menu", [x.key for x in general.fields])


class EditionTests(unittest.TestCase):
    def test_this_checkout_is_a_dev_build(self):
        self.assertEqual(edition.edition(), "dev")

    def test_endpoint_written_only_in_a_dev_build(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(edition, "dev", return_value=False):
                edition.write_endpoint(d, 1234, "tok")
            self.assertFalse((Path(d) / edition.ENDPOINT).exists())
            edition.write_endpoint(d, 1234, "tok")
            self.assertEqual(json.loads((Path(d) / edition.ENDPOINT).read_text()), {"port": 1234, "token": "tok"})

    def test_the_test_channel_ships_dev_tools(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("publish_test", edition.ROOT / "tools" / "deploy" / "publish_test.py")
        pt = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(pt)
        self.assertTrue(pt.ship_filter("devtools/devtools.py"))
        self.assertTrue(pt.ship_filter("devtools/web/index.html"))


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ui_web.UiServer(token="tok")
        cls.srv.start()
        cls.base = f"http://127.0.0.1:{cls.srv.port}"
        cls.srv.set_schema({"who": "settings"})
        cls.srv.set_schema({"who": "dev"}, dev=True)

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()

    def get(self, path):
        try:
            with urllib.request.urlopen(self.base + path, timeout=5) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, b""

    def test_each_window_gets_its_own_schema(self):
        self.assertEqual(json.loads(self.get("/api/schema?k=tok")[1]), {"who": "settings"})
        self.assertEqual(json.loads(self.get("/api/schema?k=tok&dev=1")[1]), {"who": "dev"})
        self.assertEqual(self.get("/api/schema?k=bad&dev=1")[0], 403)

    def test_the_dev_window_polling_is_noticed(self):
        self.srv.dev_seen = 0.0
        self.get("/api/state?k=tok&dev=1")
        self.assertGreater(self.srv.dev_seen, 0.0)

    def test_the_page_only_in_a_dev_build(self):
        code, body = self.get("/devtools/")
        self.assertEqual(code, 200)
        self.assertIn(b"devtools.js", body)
        self.assertEqual(self.get("/devtools/../../companion/ui_web.py")[0], 404)
        with mock.patch.object(edition, "dev", return_value=False):
            self.assertEqual(self.get("/devtools/")[0], 404)


if __name__ == "__main__":
    unittest.main()
