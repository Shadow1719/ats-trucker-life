"""2026-11-04 (addon_updates.py): each addon updated on its own from a catalog signed by our addon key - only addons
installed here, only newer versions, the download checked against the catalog and the package against its own
signature; early entries only with the right Patreon tier before their public date."""
import hashlib
import json
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path

from companion import addon_updates as au, addons, ed25519
from companion.test_licences import ADDON_PUB, ADDON_SEED


def package(path: Path, aid: str, version: str, code: bytes = b"X = 1\n") -> Path:
    rel = f"companion/zz_{aid}_mod.py"
    man = json.dumps({"format": 1, "id": aid, "name": aid, "version": version, "kind": "module",
                      "files": {rel: hashlib.sha256(code).hexdigest()}}).encode()
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(addons.MANIFEST, man)
        z.writestr(addons.SIGNATURE, ed25519.sign(ADDON_SEED, man).hex())
        z.writestr(addons.PAYLOAD + rel, code)
    return path


class AddonUpdateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.data, self.channel, self.bundled = root / "data", root / "channel", root / "app"
        for d in (self.data, self.channel, self.bundled):
            d.mkdir()
        self.logs, self.early_calls = [], []

    def publish(self, entries: dict, seed=ADDON_SEED):
        cat = {"format": 1, "addons": entries}
        raw = json.dumps(cat).encode()
        (self.channel / au.CATALOG).write_bytes(raw)
        (self.channel / au.CATALOG_SIG).write_text(ed25519.sign(seed, raw).hex(), encoding="ascii")

    def offer(self, aid, version, early=None, corrupt=False):
        pkg = package(self.channel / f"{aid}-{version}.tladdon", aid, version)
        e = {"version": version, "file": pkg.name, "sha256": "0" * 64 if corrupt else hashlib.sha256(pkg.read_bytes()).hexdigest()}
        if early:
            e["early"] = early
        return e

    def install_here(self, root, aid, version):
        addons.install(package(root / f"x-{aid}.tladdon", aid, version), root, public=ADDON_PUB)

    def run_(self, **kw):
        def early_get(tok, aid):
            self.early_calls.append((tok, aid))
            return (self.channel / f"{aid}-2.0.tladdon").read_bytes()
        return au.run(self.data, au.Source(str(self.channel)), early_get=early_get, log=self.logs.append,
                      public=ADDON_PUB, **kw)

    def version(self, aid):
        return au.installed_versions(self.data, public=ADDON_PUB).get(aid)

    def test_a_newer_version_is_installed_only_for_addons_that_are_here(self):
        self.install_here(self.data, "weather", "1.0")
        self.publish({"weather": self.offer("weather", "2.0"), "radio": self.offer("radio", "2.0")})
        self.assertEqual(self.run_(), [("weather", "2.0")])
        self.assertEqual(self.version("weather"), "1.0")                           # 0.78.3: staged, the old one runs
        addons.apply_staged(self.data)                                             # ... until the next start
        self.assertEqual(self.version("weather"), "2.0")
        self.assertIsNone(self.version("radio"))                                   # not installed: not added
        self.assertEqual(self.run_(), [])                                          # the same version: nothing

    def test_the_bundled_addon_counts_and_the_update_goes_to_the_data_folder(self):
        self.install_here(self.bundled, "weather", "1.0")
        self.publish({"weather": self.offer("weather", "2.0")})
        self.assertEqual(self.run_(extra=(self.bundled,)), [("weather", "2.0")])
        self.assertEqual(self.version("weather"), "2.0")
        self.assertEqual(au.installed_versions(self.bundled, public=ADDON_PUB)["weather"], "1.0")   # left as it was

    def test_a_catalog_not_signed_by_us_or_a_changed_download_installs_nothing(self):
        self.install_here(self.data, "weather", "1.0")
        self.publish({"weather": self.offer("weather", "2.0")}, seed=bytes(32))
        with self.assertRaises(ValueError):
            self.run_()
        self.publish({"weather": self.offer("weather", "2.0", corrupt=True)})
        self.assertEqual(self.run_(), [])
        self.assertEqual(self.version("weather"), "1.0")
        self.assertTrue(any("does not match" in m for m in self.logs))

    def test_early_entries_follow_the_tier_until_their_public_date(self):
        self.install_here(self.data, "weather", "1.0")
        today = date(2026, 11, 4)
        self.publish({"weather": self.offer("weather", "2.0", early={"public": "2026-12-01", "follower": "2026-11-20"})})
        self.assertEqual(self.run_(today=today), [])                                # not connected: wait
        self.assertEqual(self.run_(today=today, early_token="t", tier="follower"), [])   # before the follower date
        self.assertEqual(self.early_calls, [])
        self.assertEqual(self.run_(today=today, early_token="t", tier="member"), [("weather", "2.0")])
        self.assertEqual(self.early_calls, [("t", "weather")])

    def test_a_follower_never_early_paying_tiers_early_everybody_from_the_public_date(self):
        e = {"public": "2026-12-01", "follower": "2026-11-20"}
        have = {"weather": "1.0"}
        cat = {"addons": {"weather": {"version": "2.0", "file": "w.tladdon", "early": e}}}
        self.assertEqual(au.plan(cat, have, "follower", date(2026, 11, 21)), [])      # 2026-11-05: nothing early
        for t in ("member", "plus", "dev"):
            self.assertEqual([h for _a, _e, h in au.plan(cat, have, t, date(2026, 11, 2))], ["early"], t)
        self.assertEqual([h for _a, _e, h in au.plan(cat, have, None, date(2026, 12, 1))], ["public"])
        self.assertEqual(au.plan(cat, have, None, date(2026, 11, 30)), [])

    def test_no_place_no_check(self):
        self.assertEqual(au.run(self.data, au.Source("")), [])
        with self.assertRaises(ValueError):
            au.Source(str(self.channel)).get("../x")


if __name__ == "__main__":
    unittest.main()


class DevTierRefreshTests(unittest.TestCase):
    """2026-11-05 (the maintainer's .95 log: the paid addons stayed 0.74.25.90): the dev tier's paid addons are updated when
    the server's package is newer - not only installed when missing."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = self.root / "data"
        self.data.mkdir()
        self.served = {}

    def get(self, tok, aid):
        return package(self.root / f"srv-{aid}.tladdon", aid, self.served[aid]).read_bytes()

    def run_dev(self):
        return au.dev_missing(self.data, ("needs", "cb"), "tok", self.get, public=ADDON_PUB)

    def have(self):
        return au.installed_versions(self.data, public=ADDON_PUB)

    def test_missing_installed_newer_updated_same_left(self):
        addons.install(package(self.root / "old.tladdon", "needs", "0.74.25.90"), self.data, public=ADDON_PUB)
        self.served = {"needs": "0.74.25.94", "cb": "0.74.25.94"}
        got = dict(self.run_dev())
        self.assertEqual(got, {"needs": "0.74.25.94", "cb": "0.74.25.94"})
        addons.apply_staged(self.data)                          # 0.78.3: the update over a loaded one goes in at the start
        self.assertEqual(self.have(), {"needs": "0.74.25.94", "cb": "0.74.25.94"})
        self.assertEqual(self.run_dev(), [])                    # the same version again: nothing installed

    def test_an_older_server_package_never_downgrades(self):
        addons.install(package(self.root / "new.tladdon", "needs", "0.74.25.95"), self.data, public=ADDON_PUB)
        self.served = {"needs": "0.74.25.90", "cb": "0.74.25.90"}
        self.assertEqual(dict(self.run_dev()), {"cb": "0.74.25.90"})
        self.assertEqual(self.have()["needs"], "0.74.25.95")
