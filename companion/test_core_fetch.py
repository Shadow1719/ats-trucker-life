"""0.74.26 (the maintainer 2026-11-03: "the core stays closed"): the installer carries no core; the app downloads it from the
signed release and uses it only while it matches the signed SHA-256 (core_fetch.py, release_manifest.core_from)."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from companion import core_fetch, ed25519, release_manifest as rm

SECRET = bytes(range(1, 33))
PUBLIC = ed25519.public_key(SECRET)
CORE = b"MZ the closed core"


def release(core=CORE, listed_sha=None, version="0.74.26.2"):
    m = {"format": 1, "version": version, "compiled": {"zip": "compiled.zip", "sha256": "x"},
         "core": {"dll": f"TruckerLifeCore-{version}.dll", "sha256": listed_sha or hashlib.sha256(core).hexdigest()}}
    raw = json.dumps(m).encode()
    blobs = {"compiled.zip": b"Z", f"TruckerLifeCore-{version}.dll": core, "release.json": raw,
             "release.sig": ed25519.sign(SECRET, raw).hex().encode()}
    rel = {"tag_name": "v" + version, "assets": [{"name": n, "url": "api://" + n} for n in blobs]}
    return rel, (lambda url, *a: blobs[url.split("://", 1)[1]])


class CoreFetchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def test_the_signed_core_is_downloaded_checked_and_used(self):
        rel, fetch = release()
        info = rm.core_from(rel, fetch, public=PUBLIC)
        self.assertEqual(info["version"], "0.74.26.2")
        self.assertTrue(core_fetch.needed(self.data, info))
        dll = core_fetch.download(self.data, info, lambda url: fetch(url))
        self.assertEqual(dll.read_bytes(), CORE)
        self.assertEqual(core_fetch.installed(self.data), dll)
        self.assertEqual(core_fetch.installed_version(self.data), "0.74.26.2")
        self.assertFalse(core_fetch.needed(self.data, info))             # the same core: nothing to do
        with mock.patch("companion.core_swap.SHIPPED", self.data / "nope.dll"):
            self.assertEqual(core_fetch.own_core(self.data), dll)

    def test_bytes_that_do_not_match_are_never_written(self):
        rel, fetch = release(listed_sha=hashlib.sha256(b"something else").hexdigest())
        info = rm.core_from(rel, fetch, public=PUBLIC)
        with self.assertRaises(ValueError):
            core_fetch.download(self.data, info, lambda url: fetch(url))
        self.assertIsNone(core_fetch.installed(self.data))
        self.assertFalse((self.data / "core").exists() and any((self.data / "core").glob("*.dll")))

    def test_a_core_changed_after_the_check_is_not_used(self):
        rel, fetch = release()
        dll = core_fetch.download(self.data, rm.core_from(rel, fetch, public=PUBLIC), lambda url: fetch(url))
        dll.write_bytes(b"MZ changed")
        self.assertIsNone(core_fetch.installed(self.data))
        with mock.patch("companion.core_swap.SHIPPED", self.data / "nope.dll"):
            self.assertIsNone(core_fetch.own_core(self.data))

    def test_an_unsigned_release_gives_no_core(self):
        rel, fetch = release()
        rel["assets"] = [a for a in rel["assets"] if a["name"] != "release.sig"]
        self.assertIsNone(rm.core_from(rel, fetch, public=PUBLIC))
        rel, fetch = release()
        with self.assertRaises(rm.ReleaseError):
            rm.core_from(rel, fetch, public=ed25519.public_key(bytes(32)))   # another key


def full_zip(dll=b"MZ the FULL core", seed=SECRET, kind="full", sha=None):
    import io
    import zipfile
    from companion.core_names import CORE_DLL
    raw = json.dumps({"version": "0.9.52", "sha256": sha or hashlib.sha256(dll).hexdigest(), "kind": kind}).encode()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("core.json", raw)
        z.writestr("core.sig", ed25519.sign(seed, raw).hex())
        z.writestr(CORE_DLL, dll)
    return buf.getvalue()


class FullCoreTests(unittest.TestCase):
    """2026-11-04 (the maintainer: "full core on licence"): the full core from the licence server, signed with our addon key."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_signed_full_core_is_written_and_marked_full(self):
        urls = []
        got = core_fetch.download_full(self.data, "tok", "mh", get=lambda u: urls.append(u) or full_zip(), public=PUBLIC)
        self.assertIsNotNone(got)
        self.assertTrue(core_fetch.is_full(self.data))
        self.assertEqual(core_fetch.installed(self.data).read_bytes(), b"MZ the FULL core")
        self.assertIn("/v1/core?t=tok&m=mh", urls[0])
        self.assertIsNone(core_fetch.download_full(self.data, "tok", "mh", get=lambda u: full_zip(), public=PUBLIC))  # same

    def test_a_bad_package_is_never_written(self):
        for bad in (full_zip(seed=bytes(32)), full_zip(sha="0" * 64), full_zip(kind="base"), b"not a zip"):
            with self.assertRaises(ValueError):
                core_fetch.download_full(self.data, "tok", "mh", get=lambda u, b=bad: b, public=PUBLIC)
        self.assertIsNone(core_fetch.installed(self.data))

    def test_the_release_core_replaces_it_when_the_licence_is_gone(self):
        core_fetch.download_full(self.data, "tok", "mh", get=lambda u: full_zip(), public=PUBLIC)
        info = {"version": "0.74.26.2", "url": "x", "sha256": hashlib.sha256(CORE).hexdigest()}
        self.assertTrue(core_fetch.needed(self.data, info))                     # a different core: the Base one again
        core_fetch.download(self.data, info, lambda url: CORE)
        self.assertFalse(core_fetch.is_full(self.data))


if __name__ == "__main__":
    unittest.main()
