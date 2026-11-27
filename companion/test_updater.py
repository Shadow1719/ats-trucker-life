"""0.38: updates from GitHub releases (network and game check faked)."""
import shutil
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from companion import updater


def release_zip(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in files.items():
            z.writestr("owner-repo-abc123/" + name, text)
    return buf.getvalue()


class UpdaterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)      # 0.74.23.17: each run left ~1.3 GB in Temp
        self.app = self.tmp / "ade" / "src" / "app"
        (self.app / "companion").mkdir(parents=True)
        (self.app / "companion" / "ade.py").write_text('VERSION = "0.38.0"\n')
        (self.app / "companion" / "keep.py").write_text("mine\n")
        self.data = self.tmp / "data"
        self.data.mkdir()
        self.backup = self.tmp / "plugin-backup"
        self.backup.mkdir()
        from unittest import mock
        bp = mock.patch("companion.plugin_housekeeping.backup_dir", lambda: self.backup)
        bp.start()
        self.addCleanup(bp.stop)
        self.probe = self.tmp / "probe"
        self.probe.mkdir()
        (self.probe / "TruckerLifeCore.dll").write_bytes(b"old")
        self.urls = []
        self.running = False

    def fetch(self, url, token, accept):
        self.urls.append((url, token, accept))
        if url.endswith("/releases/latest"):
            return json.dumps({"tag_name": "v0.38.1", "zipball_url": "ZIP", "body": "notes",
                               "assets": [{"name": "SPFProbe.dll", "url": "DLL"},
                                          {"name": "voice-v1.datapack.zip", "url": "PACK"}]}).encode()
        if url == "PACK":
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as z:
                z.writestr("driver_voices/elevenlabs/need_hungry_9.wav", "w")
                z.writestr("../outside.wav", "no")
            return buf.getvalue()
        if url == "ZIP":
            return release_zip({"companion/ade.py": 'VERSION = "0.38.1"\n', "companion/new.py": "x\n",
                                "../evil.py": "no\n", ".github/workflows/x.yml": "no\n"})
        if url == "DLL":
            return b"new-probe"
        raise AssertionError(url)

    def up(self, version="0.38.0"):
        return updater.Updater(self.app, self.data, version, "o/r", fetch=self.fetch,
                               game_running=lambda: self.running, probe_dir=lambda: self.probe)

    def test_version_compare(self):
        self.assertTrue(updater.newer("v0.38.1", "0.38.0"))
        self.assertTrue(updater.newer("v0.40.0", "0.38.9"))
        self.assertFalse(updater.newer("v0.38.0", "0.38.0"))
        self.assertFalse(updater.newer("v0.37.9", "0.38.0"))

    def test_latest_only_when_newer_and_token_sent(self):
        (self.data / "github_token.txt").write_text("tok\n")
        rel = self.up().latest()
        self.assertEqual(rel["version"], "0.38.1")
        self.assertEqual(rel["probe"], "DLL")
        self.assertEqual(self.urls[0][1], "tok")
        self.assertIsNone(self.up("0.38.1").latest())

    def test_install_backs_up_copies_and_installs_probe(self):
        up = self.up()
        res = up.install(up.latest())
        self.assertEqual((self.app / "companion" / "ade.py").read_text(), 'VERSION = "0.38.1"\n')
        self.assertTrue((self.app / "companion" / "new.py").is_file())
        self.assertEqual((self.app / "companion" / "keep.py").read_text(), "mine\n")      # nothing deleted
        self.assertFalse((self.tmp / "ade" / "src" / "evil.py").exists())               # no path tricks
        self.assertFalse((self.app / ".github").exists())
        backup = Path(res["backup"])
        self.assertEqual((backup / "companion" / "ade.py").read_text(), 'VERSION = "0.38.0"\n')
        self.assertEqual(backup.parent, self.tmp / "ade")
        self.assertEqual((self.probe / "TruckerLifeCore.dll").read_bytes(), b"new-probe")
        self.assertFalse(list(self.probe.glob("TruckerLifeCore.dll.bak-*")))                   # not next to the DLL
        self.assertEqual(len(list(self.backup.glob("TruckerLifeCore.dll.bak-*"))), 1)           # kept outside the game
        self.assertEqual(res["packs"], ["voice-v1.datapack.zip"])                         # content into the data folder
        self.assertTrue((self.data / "driver_voices" / "elevenlabs" / "need_hungry_9.wav").is_file())
        self.assertFalse((self.tmp / "outside.wav").exists())
        self.assertEqual(up.install_packs(up.latest()["packs"], None), [])               # only once

    def test_refuses_while_the_game_runs(self):
        up = self.up()
        rel = up.latest()
        self.running = True
        with self.assertRaises(RuntimeError):
            up.install(rel)
        self.assertEqual((self.app / "companion" / "ade.py").read_text(), 'VERSION = "0.38.0"\n')
        self.assertEqual((self.probe / "TruckerLifeCore.dll").read_bytes(), b"old")

    def test_refuses_the_dev_source_folder(self):
        """0.74.25.52: the development folder (0.74.25.54: marked by .dev_source) is never overwritten by an update."""
        up = self.up()
        rel = up.latest()
        (self.app / ".dev_source").write_text("sandbox")
        with self.assertRaises(RuntimeError):
            up.install(rel)
        self.assertEqual((self.app / "companion" / "ade.py").read_text(), 'VERSION = "0.38.0"\n')
        self.assertEqual((self.probe / "TruckerLifeCore.dll").read_bytes(), b"old")

    def test_a_git_checkout_with_the_core_sources_still_updates(self):
        """0.74.25.54: the maintainer's a test PC runs from a git checkout that has tools/spf-probe - that is not the dev folder."""
        up = self.up()
        rel = up.latest()
        (self.app / "tools" / "spf-probe").mkdir(parents=True)
        up.install(rel)
        self.assertNotEqual((self.app / "companion" / "ade.py").read_text(), 'VERSION = "0.38.0"\n')

    def test_two_installs_in_the_same_second(self):
        """0.74.9: the maintainer's WinError 183 - the backup folder of the same second already existed."""
        from unittest import mock
        (self.app.parent / "install.json").write_text("{}")
        up = self.up()
        rel = up.latest()
        with mock.patch.object(updater.time, "strftime", lambda *a: "20261027-134515"):
            a = up.install(rel)["backup"]
            b = up.install(rel)["backup"]
        self.assertNotEqual(a, b)
        self.assertTrue(Path(a).is_dir() and Path(b).is_dir())

    def test_no_token_file_is_fine(self):
        self.assertIsNone(updater.read_token(self.data))


if __name__ == "__main__":
    unittest.main()


class NasChannelTests(unittest.TestCase):
    """0.40: test builds from a folder (the NAS share), published by tools/deploy/publish_test.py."""

    def test_publish_then_install(self):
        import subprocess, sys
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        updates = tmp / "updates"
        pack = tmp / "voice-v1.datapack.zip"
        with zipfile.ZipFile(pack, "w") as z:
            z.writestr("driver_voices/elevenlabs/x_1.wav", "w")
        root = Path(__file__).resolve().parents[1]
        for _ in range(2):                                         # two builds: .1 then .2
            subprocess.run([sys.executable, str(root / "tools" / "deploy" / "publish_test.py"), "--dir", str(updates),
                            "--notes", "test", "--pack", str(pack)], check=True, capture_output=True)
        info = json.loads((updates / "latest.json").read_text())
        from companion.ade import VERSION
        self.assertEqual(info["version"], VERSION + ".2")
        app = tmp / "ade" / "src" / "app"
        (app / "companion").mkdir(parents=True)
        (app / "companion" / "ade.py").write_text(f'VERSION = "{VERSION}"\n')
        data = tmp / "data"; data.mkdir()
        up = updater.Updater(app, data, VERSION, local_dir=updates, game_running=lambda: False, probe_dir=lambda: None)
        rel = up.latest()
        self.assertEqual(rel["version"], VERSION + ".2")
        res = up.install(rel)
        self.assertIn(f'VERSION = "{VERSION}.2"', (app / "companion" / "ade.py").read_text())   # knows it is the test build
        self.assertTrue((app / "companion" / "updater.py").is_file())
        self.assertEqual(res["packs"], ["voice-v1.datapack.zip"])
        again = updater.Updater(app, data, VERSION + ".2", local_dir=updates)
        self.assertIsNone(again.latest())                                                      # no endless reinstall
        self.assertEqual(again.ensure_packs(), [])
        # 0.74.20 (the maintainer: back to the version that worked): every build is listed, newest first; an OLDER one installs
        vers = again.versions()
        self.assertEqual([v["version"] for v in vers], [VERSION + ".2", VERSION + ".1"])
        self.assertEqual(vers[0]["notes"], "test")
        back = up.install(vers[1])
        self.assertEqual(back["version"], VERSION + ".1")
        self.assertIn(f'VERSION = "{VERSION}.1"', (app / "companion" / "ade.py").read_text())
