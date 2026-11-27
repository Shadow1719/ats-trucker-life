"""2026-11-05 (the maintainer: "auto-update now - does a private repo work?"): the Base app's releases from our own store
(services/licence-worker /v1/releases/<channel>) in the shape of a GitHub release; the test channel with the dev
tier's early token as the Bearer, GitHub's own token never sent there."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from companion import updater


class StoreChannelTests(unittest.TestCase):
    def make(self, channel="test", auth="early-tok"):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        (d / "github_token.txt").write_text("gh-secret", encoding="utf-8")
        self.calls = []

        def fetch(url, token, accept):
            self.calls.append((url, token))
            if url.endswith("/latest"):
                return json.dumps({"tag_name": "v0.74.25.90", "body": "n", "assets": []}).encode()
            return json.dumps([{"tag_name": "v0.74.25.90", "assets": []}]).encode()
        return updater.Updater(d, d, "0.74.25.85", updater.releases_url(channel), fetch=fetch, edition="base",
                               auth=auth, game_running=lambda: False)

    def test_urls_and_the_bearer(self):
        u = self.make()
        self.assertTrue(u.ours())
        self.assertEqual(u._api("/latest"), updater.RELEASES + "test/latest")
        self.assertEqual(u._api("?per_page=5"), updater.RELEASES + "test?per_page=5")
        self.assertEqual(u._api("/tags/v1.2"), updater.RELEASES + "test/tags/v1.2")
        try:
            u.latest()
        except Exception:  # noqa: BLE001 - a compiled check may refuse the unsigned fake; the call is what we test
            pass
        self.assertEqual(self.calls[0], (updater.RELEASES + "test/latest", "early-tok"))   # never the GitHub token
        self.assertNotIn("gh-secret", [t for _u, t in self.calls])

    def test_public_channel_and_github_unchanged(self):
        self.assertEqual(updater.releases_url("anything"), updater.RELEASES + "public")
        u = self.make("public", auth=None)
        self.assertEqual(u._token(), None)
        g = updater.Updater(Path("."), Path("."), "1.0", "Shadow1719/x", fetch=lambda *a: b"{}", edition="dev")
        self.assertFalse(g.ours())
        self.assertEqual(g._api("/latest"), "https://api.github.com/repos/Shadow1719/x/releases/latest")
        self.assertEqual(g._api("?per_page=3"), "https://api.github.com/repos/Shadow1719/x/releases?per_page=3")

    def test_an_empty_channel_is_no_update_and_installs_use_the_bearer(self):
        import urllib.error
        u = self.make("public", auth=None)

        def none(url, token, accept):
            raise urllib.error.HTTPError(url, 404, "no_release", {}, None)
        u.fetch = none
        self.assertIsNone(u.latest())                       # before the launch: nothing, not an error
        src = (Path(updater.__file__)).read_text(encoding="utf-8")
        self.assertEqual(src.count("read_token(self.data_dir)"), 1)    # only _token(): installs send the channel's


if __name__ == "__main__":
    unittest.main()
