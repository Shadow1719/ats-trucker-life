import tempfile
import unittest
from pathlib import Path

from companion import autostart
from companion.app_settings import Settings


class AutostartTests(unittest.TestCase):
    def test_probe_found_without_game_connection_and_switch_writes_file(self):
        with tempfile.TemporaryDirectory() as td:
            probe = Path(td) / "SPFProbe"
            probe.mkdir()
            (probe / "SPFProbe.dll").write_bytes(b"")
            self.assertEqual(autostart.find_probe_dir(None, str(probe)), probe)        # remembered folder
            self.assertEqual(autostart.find_probe_dir(str(probe / "SPFProbe.log")), probe)  # from bank.log
            f = autostart.set_autostart(probe, True, target=Path("C:/x/run.bat"))
            self.assertEqual(f.read_text(encoding="utf-8"), str(Path("C:/x/run.bat")))
            self.assertTrue(autostart.autostart_enabled(probe))
            autostart.set_autostart(probe, False)
            self.assertFalse(autostart.autostart_enabled(probe))

    def test_folder_without_probe_dll_is_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertNotEqual(autostart.find_probe_dir(None, td), Path(td))

    def test_switches_survive_a_restart(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "settings.json"
            s = Settings(p)
            s.set("start_with_ats", True)
            s.set("speed_chime", False)
            again = Settings(p)
            self.assertTrue(again.get("start_with_ats"))   # was dropped on load before 0.14.0
            self.assertFalse(again.get("speed_chime"))
            self.assertTrue(again.get("show_trailer_damage"))
            self.assertTrue(again.get("supplies"))


if __name__ == "__main__":
    unittest.main()
