"""0.74.26 (the maintainer: "the same realism settings for everybody who plays Trucker Life; changed afterwards = the player's
business"): game_settings.py writes Trucker Life's values once per profile, never the personal ones."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from companion import game_settings as gs
from companion.quiet_game import read_values, set_value

CFG = 'uset g_fatigue "1"\nuset g_mph "0"\nuset g_lang "ro_ro"\nuset g_trailer_stability "0.5"\n'
LOCAL = 'uset g_brake_intensity "0.8"\nuset r_interior "1"\n'


class GameSettingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ats = Path(self.tmp.name)
        self.prof = self.ats / "profiles" / "41"
        self.prof.mkdir(parents=True)
        (self.prof / "profile.sii").write_text("SiiNunit")
        (self.prof / "config.cfg").write_text(CFG)
        (self.prof / "config_local.cfg").write_text(LOCAL)
        self.addCleanup(self.tmp.cleanup)

    def test_the_realism_values_go_in_and_the_personal_ones_stay(self):
        changed = gs.apply_to(self.prof, self.ats / "backup")
        cfg = read_values((self.prof / "config.cfg").read_text())
        local = read_values((self.prof / "config_local.cfg").read_text())
        self.assertEqual(cfg["g_fatigue"], "0")
        self.assertEqual(cfg["g_trailer_stability"], "0.15")
        self.assertEqual(local["g_brake_intensity"], "0.333333")
        self.assertEqual((cfg["g_mph"], cfg["g_lang"], local["r_interior"]), ("0", "ro_ro", "1"))   # untouched
        self.assertIn("g_fatigue", changed)
        self.assertEqual(len(list((self.ats / "backup").iterdir())), 2)        # both files kept as they were
        self.assertEqual(gs.apply_to(self.prof), [])                             # already there: nothing

    def test_once_per_profile_then_the_player_decides(self):
        self.assertEqual(gs.due(self.ats, {}), [self.prof])
        self.assertEqual(gs.due(self.ats, {"41": gs.BASELINE_VERSION}), [])

    def test_a_new_version_writes_only_what_it_adds(self):
        # the maintainer 2026-11-03: a setting he changed after the first time is never put back
        gs.apply_to(self.prof)
        cfg = self.prof / "config.cfg"
        cfg.write_text(set_value(cfg.read_text(), "g_fatigue", "1"))
        with patch.object(gs, "SINCE", {"g_police": 2}), patch.object(gs, "BASELINE_VERSION", 2):
            cfg.write_text(set_value(cfg.read_text(), "g_police", "0"))
            self.assertEqual(gs.apply_to(self.prof, had=1), ["g_police"])
        self.assertEqual(read_values(cfg.read_text())["g_fatigue"], "1")        # his change stays

    def test_no_personal_setting_in_the_baseline(self):
        personal = {"g_mph", "g_lang", "g_fahrenheit", "g_gallon", "g_world_map_zoom", "g_mirrors", "g_hshifter_layout",
                    "g_cam_interior_zoom", "g_clock_24", "g_currency"}
        self.assertFalse(personal & set(gs.BASELINE))
        self.assertTrue(all(f in ("config.cfg", "config_local.cfg") for f, _v in gs.BASELINE.values()))


if __name__ == "__main__":
    unittest.main()
