"""0.73.98: a new game version -> the old generated mods deleted and built again with the same settings.
0.74.9: only on the player's word (the banner's Rebuild now); the startup check only raises the banner."""
import tempfile
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from companion import mod_bundle as mb
from companion import updater
from companion.desktop_ui import DesktopApp


class S(dict):
    def set(self, k, v):
        self[k] = v


class GameVersionTests(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp())
        self.mods, self.parts = d / "mod", d / "trucker_life_parts"
        self.mods.mkdir(); self.parts.mkdir()
        self.ver = "1.61"
        for p in (mock.patch.object(mb, "MODS", self.mods), mock.patch.object(mb, "parts_dir", lambda: self.parts),
                  mock.patch.object(mb, "game_version", lambda *a: self.ver),
                  mock.patch.object(updater, "ats_running", lambda: False)):
            p.start()
            self.addCleanup(p.stop)
        self.app = types.SimpleNamespace(settings=S(), toasts=[], logs=[], builds=0,
                                         root=types.SimpleNamespace(after=lambda ms, fn: None))
        self.app.t = lambda k, **kw: k
        self.app._toast = lambda *a: self.app.toasts.append(a)
        self.app._log = self.app.logs.append

        def build():
            self.app.builds += 1
        self.app._bundle_build = build
        self.app._game_version_check = lambda: None
        self.app._mods_stale = lambda: DesktopApp._mods_stale(self.app)

    def check(self):
        DesktopApp._game_version_check(self.app)             # startup: the banner only
        if self.app._web_mods:
            DesktopApp._mods_rebuild(self.app)               # the player pressed Rebuild now

    def bundle(self, ver):
        with zipfile.ZipFile(self.mods / mb.BUNDLE, "w") as z:
            z.writestr("manifest.sii", f'compatible_versions[]: "{ver}.*"\n')

    def test_a_new_version_deletes_and_rebuilds(self):
        self.app.settings["mods_game_version"] = "1.60"
        (self.parts / "zz_trucker_life_stop.scs").write_bytes(b"old")
        self.bundle("1.60")
        self.check()
        self.assertFalse(any(self.parts.glob("*.scs")) or (self.mods / mb.BUNDLE).exists())
        self.assertEqual(self.app.builds, 1)
        self.assertEqual(self.app.settings["mods_game_version"], "1.61")
        self.assertEqual(len(self.app.toasts), 1)
        self.check()                                                   # same version again: nothing
        self.assertEqual(self.app.builds, 1)

    def test_first_run_with_old_parts_rebuilds_once(self):
        (self.parts / "zz_trucker_life_stop.scs").write_bytes(b"old")
        self.bundle("1.61")                                            # stamped new by a later merge, parts old
        self.check()
        self.assertEqual(self.app.builds, 1)
        self.check()
        self.assertEqual(self.app.builds, 1)

    def test_first_run_nothing_built_only_remembers(self):
        self.check()
        self.assertEqual((self.app.builds, self.app.settings["mods_game_version"]), (0, "1.61"))

    def test_game_running_waits(self):
        self.app.settings["mods_game_version"] = "1.60"
        with mock.patch.object(updater, "ats_running", lambda: True):
            self.check()
        self.assertEqual((self.app.builds, self.app.settings["mods_game_version"]), (0, "1.60"))

    def test_startup_only_raises_the_banner(self):
        self.app.settings["mods_game_version"] = "1.60"
        (self.parts / "zz_trucker_life_stop.scs").write_bytes(b"old")
        DesktopApp._game_version_check(self.app)
        self.assertEqual(self.app._web_mods, {"from": "1.60", "to": "1.61"})
        self.assertTrue(any(self.parts.glob("*.scs")))                  # nothing touched yet
        self.assertEqual(self.app.builds, 0)

    def test_built_for_reads_the_manifest(self):
        self.bundle("1.60")
        self.assertEqual(mb.built_for(self.mods), "1.60")


if __name__ == "__main__":
    unittest.main()
