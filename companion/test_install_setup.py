"""0.74.2: the installer's after-copy steps (install_setup.py) on temp folders - never the real game or settings."""
import shutil
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from companion import autostart, install_setup as ins


class InstallSetupTests(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.t, True)
        self.ats = self.t / "ATS"
        (self.ats / "bin" / "win_x64" / "plugins").mkdir(parents=True)
        self.root = self.t / "install"
        (self.root / "app" / "companion").mkdir(parents=True)
        (self.root / "app" / "companion" / "ade.py").write_text('VERSION = "0.74.2.1"\n', encoding="utf-8")
        self.probe = self.t / "TruckerLifeCore.dll"
        self.probe.write_bytes(b"probe")
        for p in (mock.patch.object(ins, "data_dir", lambda: self.t / "data"),
                  mock.patch.object(autostart, "find_ats_dir", lambda *a: self.ats),
                  mock.patch.object(autostart, "game_running", lambda: False)):
            p.start()
            self.addCleanup(p.stop)
        self.pdir = self.ats / autostart.PROBE_REL

    def run_install(self, newer=None):
        rel = newer
        fake = mock.Mock()
        fake.latest.return_value = rel
        fake.install.return_value = {"files": 3, "probe": None}
        with mock.patch("companion.updater.Updater", return_value=fake):
            ins.main(["install", "--dir", str(self.root), "--channel", "test", "--nas", r"\\nas\updates",
                      "--probe", str(self.probe)])
        return fake

    def test_install_sets_the_channel_places_the_probe_and_marks(self):
        self.run_install()
        st = json.loads((self.t / "data" / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual((st["update_channel"], st["update_nas_path"]), ("test", r"\\nas\updates"))
        self.assertEqual((self.pdir / "TruckerLifeCore.dll").read_bytes(), b"probe")
        self.assertEqual(json.loads((self.root / "install.json").read_text(encoding="utf-8"))["version"], "0.74.2.1")
        self.assertIn("done", (self.root / "install.log").read_text(encoding="utf-8"))

    def test_an_existing_choice_is_kept(self):
        (self.t / "data").mkdir()
        (self.t / "data" / "settings.json").write_text(json.dumps({"update_channel": "stable"}), encoding="utf-8")
        self.run_install()
        st = json.loads((self.t / "data" / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(st["update_channel"], "stable")                     # the player's choice stays
        self.assertNotIn("update_nas_path", st)

    def test_a_newer_build_is_installed_with_the_updater(self):
        fake = self.run_install(newer={"version": "0.74.3.1"})
        fake.install.assert_called_once()

    def test_game_running_leaves_the_probe(self):
        with mock.patch.object(autostart, "game_running", lambda: True):
            self.run_install()
        self.assertFalse((self.pdir / "TruckerLifeCore.dll").exists())

    def test_uninstall_removes_only_what_we_put_there(self):
        self.run_install()
        plugins = self.pdir.parent.parent
        (plugins / "spf-framework.dll").write_bytes(b"spf")
        (plugins / "OtherPlugin.dll").write_bytes(b"x")                      # someone else's: never touched
        ins.main(["uninstall", "--dir", str(self.root), "--game-files"])
        self.assertFalse(self.pdir.exists())
        self.assertTrue((plugins / "spf-framework.dll").exists())            # no mark: SPF was not ours to remove
        self.assertTrue((plugins / "OtherPlugin.dll").exists())
        self.run_install()
        (self.pdir / "components.json").write_text(json.dumps({"spf": "1.2.5"}), encoding="utf-8")
        ins.main(["uninstall", "--dir", str(self.root), "--game-files", "--data"])
        self.assertFalse((plugins / "spf-framework.dll").exists())           # the app installed it: it goes
        self.assertTrue((plugins / "OtherPlugin.dll").exists())
        self.assertFalse((self.t / "data").exists())


if __name__ == "__main__":
    unittest.main()
