"""0.74.26: Base and dev on one PC - each app's own core in the game, the other one kept and given back (core_swap.py)."""
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from companion import core_swap as cs


class CoreSwapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.folder, self.backup = root / "game" / "TruckerLifeCore", root / "backup"
        self.folder.mkdir(parents=True)
        self.base = root / "base_core.dll"
        self.base.write_bytes(b"BASE")
        (self.folder / "TruckerLifeCore.dll").write_bytes(b"DEV")      # the dev app's core, there first (no mark)

    def tearDown(self):
        self.tmp.cleanup()

    def core(self):
        return (self.folder / "TruckerLifeCore.dll").read_bytes()

    def ensure(self, owner, own, running=False):
        return cs.ensure(self.folder, owner, own, lambda: running, backup=self.backup)

    def test_base_takes_the_game_and_dev_gets_its_own_back(self):
        self.assertIsNotNone(self.ensure("base", self.base))
        self.assertEqual(self.core(), b"BASE")
        self.assertEqual(cs.slot("dev", self.backup).read_bytes(), b"DEV")
        self.assertEqual(cs.read_owner(self.folder)["owner"], "base")
        self.assertIsNone(self.ensure("base", self.base))                   # already in: nothing
        self.assertIsNotNone(self.ensure("dev", None))
        self.assertEqual(self.core(), b"DEV")
        self.assertEqual(cs.slot("base", self.backup).read_bytes(), b"BASE")
        self.assertIsNone(self.ensure("dev", None))

    def test_the_start_with_ats_goes_with_its_core(self):
        (self.folder / "autostart.txt").write_text("dev.bat")
        self.ensure("base", self.base)
        (self.folder / "autostart.txt").write_text("base.exe")            # Base points it at itself
        self.ensure("dev", None)
        self.assertEqual((self.folder / "autostart.txt").read_text(), "dev.bat")
        self.ensure("base", self.base)
        self.assertEqual((self.folder / "autostart.txt").read_text(), "base.exe")
        cs.release(self.folder, "base", backup=self.backup)
        self.assertEqual((self.folder / "autostart.txt").read_text(), "dev.bat")

    def test_the_dev_addon_takes_its_kept_core_before_its_shipped_one(self):
        shipped = Path(self.tmp.name) / "dev_shipped.dll"
        shipped.write_bytes(b"DEV-OLD")
        self.ensure("base", self.base)                                   # the newer dev core kept
        cs.ensure(self.folder, "dev", shipped, backup=self.backup, kept_first=True)
        self.assertEqual(self.core(), b"DEV")
        self.assertIsNone(cs.ensure(self.folder, "dev", shipped, backup=self.backup, kept_first=True))   # never replaced
        self.assertEqual(self.core(), b"DEV")

    def test_the_dev_addon_on_a_pc_without_a_kept_core_brings_its_own(self):
        shipped = Path(self.tmp.name) / "dev_shipped.dll"
        shipped.write_bytes(b"DEVFULL")
        (self.folder / "TruckerLifeCore.dll").unlink()
        self.ensure("base", self.base)
        cs.ensure(self.folder, "dev", shipped, backup=self.backup, kept_first=True)
        self.assertEqual(self.core(), b"DEVFULL")

    def test_nothing_while_the_game_runs(self):
        self.assertIsNone(self.ensure("base", self.base, running=True))
        self.assertEqual(self.core(), b"DEV")
        self.assertFalse(cs.slot("dev", self.backup).exists())

    def test_dev_alone_never_touches_anything(self):
        self.assertIsNone(self.ensure("dev", None))
        self.assertEqual(self.core(), b"DEV")
        self.assertFalse((self.folder / cs.OWNER_FILE).exists())

    def test_a_new_base_build_replaces_the_old_base_core(self):
        self.ensure("base", self.base)
        self.base.write_bytes(b"BASE2")
        self.assertIsNotNone(self.ensure("base", self.base))
        self.assertEqual(self.core(), b"BASE2")
        self.assertEqual(cs.slot("dev", self.backup).read_bytes(), b"DEV")   # the dev core kept, not overwritten

    def test_a_fresh_pc_gets_the_base_core(self):
        (self.folder / "TruckerLifeCore.dll").unlink()
        self.assertIsNotNone(self.ensure("base", self.base))
        self.assertEqual(self.core(), b"BASE")
        self.assertFalse(cs.slot("dev", self.backup).exists())

    def test_uninstalling_base_gives_dev_its_core_back(self):
        self.ensure("base", self.base)
        self.assertIsNotNone(cs.release(self.folder, "base", backup=self.backup))
        self.assertEqual(self.core(), b"DEV")
        self.assertEqual(cs.read_owner(self.folder)["owner"], "dev")
        self.assertIsNone(cs.release(self.folder, "base", backup=self.backup))   # not ours any more: untouched

    def test_uninstalling_base_alone_leaves_no_core(self):
        (self.folder / "TruckerLifeCore.dll").unlink()
        self.ensure("base", self.base)
        cs.release(self.folder, "base", backup=self.backup)
        self.assertFalse((self.folder / "TruckerLifeCore.dll").exists())
        self.assertFalse((self.folder / cs.OWNER_FILE).exists())

    def test_the_start_with_ats_is_written_only_with_our_core_in(self):
        # the maintainer's PC 2026-11-02 (found on a source checkout): Base wrote autostart.txt before its core was in - the dev
        # app's kept start then named Base. Only the app whose core is in may touch it.
        from companion.base_app import BaseApp
        app = BaseApp.__new__(BaseApp)
        with mock.patch("companion.autostart.find_ats_dir", return_value=self.folder.parents[0]),                 mock.patch("companion.autostart.PROBE_REL", Path(self.folder.name)):
            self.assertFalse(app._core_is_mine())                         # the dev core (no mark) is in
            self.ensure("base", self.base)
            self.assertTrue(app._core_is_mine())

    def test_the_apps_say_whose_core_they_put_in(self):
        from companion import desktop_ui
        from companion.base_app import BaseApp
        from companion.host import AppHost
        self.assertEqual(BaseApp.CORE_OWNER, "base")
        self.assertEqual(desktop_ui.DesktopApp.CORE_OWNER, "dev")
        self.assertIsNone(AppHost.CORE_OWNER)


if __name__ == "__main__":
    unittest.main()
