"""0.79.0 (the maintainer: "many addon updates are coming, sold or not"): addons updated without an app update - every build
reads its channel's catalog from the licence server; a paid addon bought on this PC is updated with its licence; an
entry built for a newer app waits for that app; the catalog tool lists the paid addons without their files."""
import hashlib
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from companion import addon_updates as au, addons, ed25519, licences
from companion.test_addon_updates import package
from companion.test_licences import ADDON_PUB, ADDON_SEED

ROOT = Path(__file__).resolve().parents[1]


def paid_package(path: Path, aid: str, version: str, code: bytes = b"P = 1\n") -> Path:
    rel = f"companion/zz_{aid}_paid.py"
    man = json.dumps({"format": 1, "id": aid, "name": aid, "version": version, "kind": "module", "licence": True,
                      "files": {rel: hashlib.sha256(code).hexdigest()}}).encode()
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(addons.MANIFEST, man)
        z.writestr(addons.SIGNATURE, ed25519.sign(ADDON_SEED, man).hex())
        z.writestr(addons.PAYLOAD + rel, code)
    return path


class ChannelTests(unittest.TestCase):
    def test_every_build_has_a_place_its_channel_on_the_licence_server(self):
        self.assertEqual(au.channel_url("stable"), au.ADDONS_URL + "public")
        self.assertEqual(au.channel_url("public"), au.ADDONS_URL + "public")
        self.assertEqual(au.channel_url("test"), au.ADDONS_URL + "test")
        self.assertTrue(au.ADDONS_URL.startswith("https://trucker-life-licences."))

    def test_the_test_channel_sends_the_token_the_public_one_nothing(self):
        seen = []

        class R:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return b"x"

        def fake(req, timeout=0):
            seen.append(dict(req.header_items()))
            return R()
        with mock.patch.object(au.urllib.request, "urlopen", fake):
            au.Source(au.channel_url("test"), token="tok").get(au.CATALOG)
            au.Source(au.channel_url("public")).get(au.CATALOG)
        self.assertEqual(seen[0].get("Authorization"), "Bearer tok")
        self.assertNotIn("Authorization", seen[1])

    def test_the_app_tick_uses_the_channel_when_no_place_is_set(self):
        src = (ROOT / "companion" / "addons_ui.py").read_text(encoding="utf-8")
        self.assertIn("addon_updates.channel_url(", src)
        self.assertIn("licensed_get=", src)
        self.assertIn("app_version=VERSION", src)


class PlanTests(unittest.TestCase):
    def test_an_entry_for_a_newer_app_waits_for_that_app(self):
        cat = {"addons": {"walk": {"version": "0.78.6", "file": "w", "min_app": "0.78.6"},
                          "radio": {"version": "0.78.5.1", "file": "r", "min_app": "0.78.5"}}}
        have = {"walk": "0.78.5", "radio": "0.78.5"}
        self.assertEqual([a for a, _e, _h in au.plan(cat, have, app_version="0.78.5")], ["radio"])
        self.assertEqual([a for a, _e, _h in au.plan(cat, have, app_version="0.78.6")], ["radio", "walk"])
        self.assertEqual(len(au.plan(cat, have)), 2)                  # no app version given: not filtered

    def test_paid_entries_go_through_the_licence(self):
        cat = {"addons": {"needs": {"version": "0.78.5.1", "licence": True, "sha256": "x"}}}
        self.assertEqual([h for _a, _e, h in au.plan(cat, {"needs": "0.78.5"})], ["licence"])
        self.assertEqual(au.plan(cat, {}), [])                         # not bought here: nothing


class LicensedUpdateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data, self.channel = self.root / "data", self.root / "channel"
        self.data.mkdir()
        self.channel.mkdir()
        addons.install(paid_package(self.root / "old.tladdon", "needs", "0.78.5"), self.data, public=ADDON_PUB)
        self.new = paid_package(self.root / "srv.tladdon", "needs", "0.78.5.1", b"P = 2\n")

    def publish(self, sha=None, min_app="0.78.5"):
        e = {"version": "0.78.5.1", "licence": True, "min_app": min_app,
             "sha256": sha or hashlib.sha256(self.new.read_bytes()).hexdigest()}
        raw = json.dumps({"format": 1, "addons": {"needs": e}}).encode()
        (self.channel / au.CATALOG).write_bytes(raw)
        (self.channel / au.CATALOG_SIG).write_text(ed25519.sign(ADDON_SEED, raw).hex(), encoding="ascii")

    def run_(self, getter):
        return au.run(self.data, au.Source(str(self.channel)), public=ADDON_PUB, app_version="0.78.5",
                      licensed_get=getter)

    def version(self):
        return au.installed_versions(self.data, public=ADDON_PUB).get("needs")

    def test_a_buyer_gets_the_newer_paid_package(self):
        self.publish()
        self.assertEqual(self.run_(lambda aid: self.new.read_bytes()), [("needs", "0.78.5.1")])
        addons.apply_staged(self.data)
        self.assertEqual(self.version(), "0.78.5.1")

    def test_not_licensed_here_or_a_changed_package_installs_nothing(self):
        self.publish()
        self.assertEqual(self.run_(lambda aid: None), [])
        self.assertEqual(self.run_(None), [])
        self.publish(sha="0" * 64)
        self.assertEqual(self.run_(lambda aid: self.new.read_bytes()), [])
        addons.apply_staged(self.data)
        self.assertEqual(self.version(), "0.78.5")

    def test_update_package_needs_a_licence_and_uses_the_refresh_download_token(self):
        self.assertIsNone(licences.update_package(self.data, "needs", send=lambda *a: {"ok": True}))
        calls = []

        def send(path, body):
            calls.append(path)
            return {"ok": True, "token": "", "download_token": "dl"}

        def fetch(tok, name, out):
            self.assertEqual((tok, name), ("dl", licences.PACKAGE))
            Path(out).write_bytes(b"PKG")
            return out
        with mock.patch.object(licences, "load", return_value={"needs": {"key": "k", "token": "t"}}), \
                mock.patch.object(licences, "_save"):
            self.assertEqual(licences.update_package(self.data, "needs", send=send, fetch=fetch), b"PKG")
            self.assertEqual(calls, ["/v1/refresh"])
            self.assertIsNone(licences.update_package(self.data, "needs",
                                                      send=lambda *a: {"ok": False, "error": "revoked"}))
        self.assertEqual(list((addons.addons_dir(self.data) / ".downloads").glob("*")), [])


class CatalogToolTests(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(ROOT / "tools" / "deploy"))
        self.addCleanup(sys.path.remove, str(ROOT / "tools" / "deploy"))
        import build_addon_catalog
        self.t = build_addon_catalog
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_paid_entries_have_no_file_and_every_entry_a_min_app(self):
        pkg = paid_package(self.root / "needs-0.78.5.tladdon", "needs", "0.78.5")
        with mock.patch.object(self.t.addons, "check", lambda raw, sig, *a: json.loads(raw)), \
                mock.patch.object(self.t, "addon_keys", mock.Mock(PUBLIC=ed25519.public_key(ADDON_SEED))):
            cat = self.t.build(None, self.root / "out", ADDON_SEED, min_app="0.78.5", paid=[pkg])
        e = cat["addons"]["needs"]
        self.assertTrue(e["licence"])
        self.assertNotIn("file", e)
        self.assertEqual((e["version"], e["min_app"]), ("0.78.5", "0.78.5"))
        self.assertEqual(e["sha256"], hashlib.sha256(pkg.read_bytes()).hexdigest())
        raw = (self.root / "out" / au.CATALOG).read_bytes()
        sig = (self.root / "out" / au.CATALOG_SIG).read_text(encoding="ascii")
        self.assertEqual(au.check_catalog(raw, sig, ed25519.public_key(ADDON_SEED))["addons"]["needs"]["version"], "0.78.5")

    def test_a_free_package_is_refused_as_paid(self):
        pkg = package(self.root / "w.tladdon", "weather", "1.0")
        with mock.patch.object(self.t.addons, "check", lambda raw, sig, *a: json.loads(raw)):
            with self.assertRaises(SystemExit):
                self.t.paid_entry(pkg, "0.78.5")

    def test_upload_puts_the_catalog_last_and_only_on_known_channels(self):
        keys = []
        cat = {"addons": {"weather": {"file": "weather-1.tladdon"}, "needs": {"licence": True}}}
        with mock.patch.object(self.t, "r2_put", lambda k, p: keys.append(k)):
            self.t.upload(self.root, cat, "public")
            with self.assertRaises(SystemExit):
                self.t.upload(self.root, cat, "other")
        self.assertEqual(keys, ["addons/public/weather-1.tladdon", "addons/public/catalog.json",
                                "addons/public/catalog.sig"])


class ShipAddonsGuardTests(unittest.TestCase):
    """An addon-only update never carries a Framework / core / other addon change: those need an app update."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROOT / "tools" / "deploy"))
        try:
            import ship_addons
        finally:
            sys.path.remove(str(ROOT / "tools" / "deploy"))
        from companion import modules
        cls.s = ship_addons
        cls.own, cls.by = ship_addons.owners(), {m.id: m for m in modules.MODULES}      # once: base_build is slow

    def owner(self, f):
        return self.s.file_owner(f, self.own, self.by)

    def test_owners(self):
        self.assertEqual(self.owner("companion/cab_door.py"), "walk")
        self.assertEqual(self.owner("companion/actions_needs.py"), "needs")
        self.assertEqual(self.owner("companion/data/cab_kitchen.json"), "needs")
        self.assertEqual(self.owner("companion/assets/sounds/cab/kitchen/a.wav"), "needs")
        for free in ("companion/test_x.py", "CHANGELOG.md", "docs/X.md", "tools/deploy/x.py"):
            self.assertEqual(self.owner(free), "", free)
        for fw in ("companion/host.py", "companion/addons_ui.py", "companion/i18n.py", "companion/web/app.js",
                   "companion/data/unknown.json", "tools/spf-probe/src/x.cpp", "companion/core/TruckerLifeCore.dll"):
            self.assertIsNone(self.owner(fw), fw)

    def test_guard_refuses_what_is_not_shipped(self):
        diff = "\n".join(["companion/cab_door.py", "companion/host.py", "companion/actions_cb.py",
                          "companion/test_0790.py"])
        with mock.patch.object(self.s, "git", return_value=diff):
            bad = dict(self.s.guard({"walk"}, "base"))
            self.assertEqual(set(bad), {"companion/host.py", "companion/actions_cb.py"})
            self.assertEqual(dict(self.s.guard({"walk", "cb"}, "base", allow={"companion/host.py"})), {})

    def test_the_next_version_is_after_the_app_and_after_what_was_shipped(self):
        with tempfile.TemporaryDirectory() as t:
            with mock.patch.object(self.s, "CATALOGS", Path(t)):
                self.assertEqual(self.s.next_version("0.78.5", {"walk"}, ["test"]), "0.78.5.1")
                (Path(t) / "test").mkdir()
                (Path(t) / "test" / "catalog.json").write_text(json.dumps({"addons": {
                    "walk": {"version": "0.78.5.2"}, "radio": {"version": "0.78.5"}, "x": {"version": "0.78.4.9"}}}))
                self.assertEqual(self.s.next_version("0.78.5", {"walk"}, ["test"]), "0.78.5.3")
        from companion.addons import version_key
        self.assertTrue(version_key("0.78.5") < version_key("0.78.5.1") < version_key("0.78.6"))


if __name__ == "__main__":
    unittest.main()
