"""Our SPF files in the game folder, on / off (game_plugins)."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from companion import game_plugins as gp


class GamePlugins(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.plugins = Path(self._tmp.name) / "bin" / "win_x64" / "plugins"
        (self.plugins / "spfPlugins" / "SPFProbe").mkdir(parents=True)
        (self.plugins / "spfPlugins" / "SPFProbe" / "SPFProbe.dll").write_bytes(b"probe")
        (self.plugins / "spfAssets").mkdir()
        (self.plugins / "spf-framework.dll").write_bytes(b"spf")
        (self.plugins / "OtherPlugin.dll").write_bytes(b"x")            # not ours: must never move

    def tearDown(self):
        self._tmp.cleanup()

    def test_off_then_on_round_trip(self):
        self.assertEqual(gp.state(self.plugins), "on")
        self.assertEqual(sorted(gp.disable(self.plugins)), sorted(gp.OURS))
        self.assertEqual(gp.state(self.plugins), "off")
        self.assertFalse((self.plugins / "spf-framework.dll").exists())
        self.assertTrue((self.plugins / "OtherPlugin.dll").exists())     # someone else's: untouched
        self.assertTrue((gp.park_dir(self.plugins) / "spfPlugins" / "SPFProbe" / "SPFProbe.dll").exists())
        self.assertEqual(sorted(gp.enable(self.plugins)), sorted(gp.OURS))
        self.assertEqual(gp.state(self.plugins), "on")
        self.assertEqual((self.plugins / "spfPlugins" / "SPFProbe" / "SPFProbe.dll").read_bytes(), b"probe")
        self.assertFalse(gp.park_dir(self.plugins).exists())             # park folder cleaned up

    def test_idempotent(self):
        self.assertEqual(gp.enable(self.plugins), [])                    # already on
        gp.disable(self.plugins)
        self.assertEqual(gp.disable(self.plugins), [])                   # already off

    def test_clash_fails_closed(self):
        gp.disable(self.plugins)
        (self.plugins / "spf-framework.dll").write_bytes(b"reinstalled")  # e.g. a reinstall while off
        with self.assertRaises(gp.GamePluginsError):
            gp.enable(self.plugins)
        self.assertEqual((self.plugins / "spf-framework.dll").read_bytes(), b"reinstalled")
        self.assertTrue((gp.park_dir(self.plugins) / "spfAssets").exists())  # nothing moved
        self.assertEqual(gp.state(self.plugins), "mixed")

    def test_plugins_dir_from_probe_dir(self):
        probe = self.plugins / "spfPlugins" / "SPFProbe"
        self.assertEqual(gp.plugins_dir(ats_dir=Path(self._tmp.name) / "nope", probe_dir=str(probe)), self.plugins)


if __name__ == "__main__":
    unittest.main()
