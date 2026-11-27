"""0.74.26 (the maintainer: "auto-updates for Base - seamless, and not easy to abuse"): a compiled build installs only a release
signed with our key (release_manifest.py, updater.latest)."""
import hashlib
import json
import unittest
from unittest import mock

from companion import ed25519, release_manifest as rm, updater

SECRET = bytes(range(1, 33))
PUBLIC = ed25519.public_key(SECRET)


def release(version="0.74.26.1", sign_with=SECRET, files=None, manifest_version=None):
    files = files or {"compiled.zip": b"ZIP", "assets-abc.zip": b"ASSETS"}
    m = {"format": 1, "version": manifest_version or version,
         "compiled": {"zip": "compiled.zip", "sha256": hashlib.sha256(files["compiled.zip"]).hexdigest(), "assets": "abc",
                      "assets_zip": "assets-abc.zip", "assets_sha256": hashlib.sha256(files["assets-abc.zip"]).hexdigest()}}
    raw = json.dumps(m).encode()
    blobs = dict(files, **{"release.json": raw, "release.sig": ed25519.sign(sign_with, raw).hex().encode()})
    rel = {"tag_name": "v" + version, "body": "notes", "zipball_url": "zip://src",
           "assets": [{"name": n, "url": "api://" + n} for n in blobs]}
    fetch = lambda url, token, accept: blobs[url.split("://", 1)[1]]   # noqa: E731
    return rel, fetch


class ReleaseManifestTests(unittest.TestCase):
    def test_a_signed_release_gives_its_compiled_files(self):
        rel, fetch = release()
        c = rm.compiled_from(rel, fetch, public=PUBLIC)
        self.assertEqual(c["zip"], "api://compiled.zip")
        self.assertEqual(c["assets_zip"], "api://assets-abc.zip")
        self.assertEqual(c["sha256"], hashlib.sha256(b"ZIP").hexdigest())

    def test_another_key_or_another_tag_is_refused(self):
        rel, fetch = release(sign_with=bytes(32))
        with self.assertRaises(rm.ReleaseError):
            rm.compiled_from(rel, fetch, public=PUBLIC)
        rel, fetch = release(manifest_version="0.74.99.9")
        with self.assertRaises(rm.ReleaseError):
            rm.compiled_from(rel, fetch, public=PUBLIC)

    def test_no_manifest_no_compiled_install(self):
        rel = {"tag_name": "v0.74.26.1", "assets": [{"name": "TruckerLifeBase_Setup.exe", "url": "x"}]}
        self.assertIsNone(rm.compiled_from(rel, lambda *a: b""))

    def test_the_compiled_app_takes_only_a_signed_release(self):
        rel, fetch = release()
        api = json.dumps(rel).encode()
        net = lambda url, token, accept: api if "releases/latest" in url else fetch(url, token, accept)   # noqa: E731
        up = updater.Updater(".", ".", "0.74.25", repo="x/y", fetch=net)
        with mock.patch("companion.compiled_update.is_compiled", return_value=True), \
                mock.patch.object(rm.compiled_from, "__defaults__", (None, PUBLIC)):     # the test key
            got = up.latest()
        self.assertEqual(got["version"], "0.74.26.1")
        self.assertEqual(got["compiled"]["zip"], "api://compiled.zip")
        unsigned = dict(rel, assets=[a for a in rel["assets"] if a["name"] != "release.sig"])
        api = json.dumps(unsigned).encode()
        with mock.patch("companion.compiled_update.is_compiled", return_value=True):
            self.assertIsNone(up.latest())                                 # nothing a compiled build may install


if __name__ == "__main__":
    unittest.main()
