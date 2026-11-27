import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from companion import plugin_housekeeping as hk


class HousekeepingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.plugins = root / "plugins"
        self.probe = self.plugins / "spfPlugins" / "SPFProbe"
        self.probe.mkdir(parents=True)
        (self.probe / "SPFProbe.dll").write_bytes(b"dll")
        (self.probe / "autostart.txt").write_text("x")
        self.backup = root / "backup"
        self.backup.mkdir()
        self.p = mock.patch.object(hk, "backup_dir", lambda: self.backup)
        self.p.start()

    def tearDown(self):
        self.p.stop()
        self.tmp.cleanup()

    def test_moves_backups_and_stray_log_and_marker(self):
        (self.probe / "SPFProbe.dll.bak-20261024").write_bytes(b"old")
        (self.probe / "SPFProbe.dll.bak").write_bytes(b"old2")
        (self.plugins / "spf-framework.dll.bak-20261024-091546").write_bytes(b"fw")
        (self.probe / "SPFProbe.log").write_text("log at root")
        (self.plugins / hk.MARK).write_text(json.dumps({"SPFProbe": "0.8.40"}))

        done = hk.tidy(self.plugins)

        # the probe folder holds only its real files now
        left = sorted(f.name for f in self.probe.iterdir())
        self.assertEqual(left, ["SPFProbe.dll", "autostart.txt", "components.json", "logs"])
        self.assertFalse((self.plugins / hk.MARK).exists())
        self.assertFalse(list(self.plugins.glob("spf-framework*.bak*")))
        # the backups are kept outside, nothing lost
        self.assertTrue((self.backup / "SPFProbe.dll.bak-20261024").exists())
        self.assertTrue(any(f.name.startswith("spf-framework") for f in self.backup.iterdir()))
        self.assertEqual(json.loads((self.probe / "components.json").read_text())["SPFProbe"], "0.8.40")
        self.assertTrue(any("moved" in d for d in done))
        # 0.74.21: the old root log is not lost - its text is in logs/ now
        self.assertEqual((self.probe / "logs" / "SPFProbe.log").read_text(), "log at root")

    def test_marker_duplicate_drops_old(self):
        (self.plugins / hk.MARK).write_text(json.dumps({"a": "1"}))
        (self.probe / hk.MARK_NEW).write_text(json.dumps({"a": "2"}))
        hk.tidy(self.plugins)
        self.assertFalse((self.plugins / hk.MARK).exists())
        self.assertEqual(json.loads((self.probe / hk.MARK_NEW).read_text())["a"], "2")

    def test_clean_folder_is_untouched(self):
        (self.probe / "components.json").write_text("{}")
        self.assertEqual(hk.tidy(self.plugins), [])

    def test_stash(self):
        f = self.probe / "SPFProbe.dll"
        dest = hk.stash(f, "STAMP")
        self.assertEqual(dest, self.backup / "SPFProbe.dll.bak-STAMP")
        self.assertTrue(dest.is_file())
        self.assertIsNone(hk.stash(self.probe / "missing.dll"))

    def test_never_touches_others(self):
        (self.plugins / "OtherPlugin.dll").write_bytes(b"x")
        (self.plugins / "spf-framework.dll").write_bytes(b"spf")
        mc = self.plugins / "spfPlugins" / "MotionCab"
        mc.mkdir(parents=True)
        (mc / "motioncab.dll").write_bytes(b"mc")
        hk.tidy(self.plugins)
        self.assertTrue((self.plugins / "OtherPlugin.dll").exists())
        self.assertTrue((self.plugins / "spf-framework.dll").exists())
        self.assertTrue((mc / "motioncab.dll").exists())


if __name__ == "__main__":
    unittest.main()


class CoreRenameTests(unittest.TestCase):
    """0.74.24: spfPlugins/SPFProbe becomes spfPlugins/TruckerLifeCore, keys and SPF's on / off included."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.plugins = root / "plugins"
        old = self.plugins / "spfPlugins" / "SPFProbe"
        (old / "config").mkdir(parents=True)
        (old / "logs").mkdir()
        (old / "SPFProbe.dll").write_bytes(b"dll")
        (old / "autostart.txt").write_text("app")
        (old / "logs" / "SPFProbe.log").write_text("old log")
        (old / "config" / "settings.json").write_text(json.dumps({"ui": {}, "keybinds": {
            "SPFProbe.CB": {"report_police": {"bindings": [{"key": "KEY_4"}]}}}}))
        fw = self.plugins / "spfAssets" / "config"
        fw.mkdir(parents=True)
        (fw / "framework_settings.json").write_text(json.dumps({"settings": {"plugin_states": {
            "SPFProbe": {"enabled": True}, "MotionCab": {"enabled": False}}}}))
        self.backup = root / "backup"
        self.backup.mkdir()
        self.p = mock.patch.object(hk, "backup_dir", lambda: self.backup)
        self.p.start()

    def tearDown(self):
        self.p.stop()
        self.tmp.cleanup()

    def test_the_old_folder_becomes_the_core(self):
        done = hk.migrate_core(self.plugins)
        new = self.plugins / "spfPlugins" / "TruckerLifeCore"
        self.assertTrue(done)
        self.assertFalse((self.plugins / "spfPlugins" / "SPFProbe").exists())
        self.assertEqual((new / "TruckerLifeCore.dll").read_bytes(), b"dll")
        self.assertEqual((new / "autostart.txt").read_text(), "app")
        self.assertEqual((new / "logs" / "SPFProbe.log").read_text(), "old log")        # history kept
        kb = json.loads((new / "config" / "settings.json").read_text())["keybinds"]
        self.assertEqual(list(kb), ["TruckerLifeCore.CB"])
        states = json.loads((self.plugins / "spfAssets" / "config" / "framework_settings.json").read_text())
        self.assertEqual(states["settings"]["plugin_states"], {"MotionCab": {"enabled": False},
                                                                "TruckerLifeCore": {"enabled": True}})
        self.assertEqual(hk.migrate_core(self.plugins), [])                             # once

    def test_nothing_while_ats_runs(self):
        self.assertEqual(hk.migrate_core(self.plugins, ats_running=lambda: True), [])
        self.assertTrue((self.plugins / "spfPlugins" / "SPFProbe" / "SPFProbe.dll").is_file())

    def test_both_folders_the_new_one_wins(self):
        new = self.plugins / "spfPlugins" / "TruckerLifeCore"
        new.mkdir(parents=True)
        (new / "TruckerLifeCore.dll").write_bytes(b"new")
        hk.migrate_core(self.plugins)
        self.assertFalse((self.plugins / "spfPlugins" / "SPFProbe").exists())          # never two cores
        self.assertEqual((new / "TruckerLifeCore.dll").read_bytes(), b"new")
        self.assertEqual((new / "autostart.txt").read_text(), "app")                   # its settings carried over
        self.assertTrue(list(self.backup.glob("SPFProbe-*")))
