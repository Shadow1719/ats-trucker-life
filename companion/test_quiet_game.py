"""0.50: Quiet game writes the pop-up switches into the profiles' config.cfg and puts the player's values back."""
import tempfile
import unittest
from pathlib import Path

from companion import quiet_game as qg

CFG = 'uset g_show_tutorial_hints "1"\nuset g_hud_notifications_keep_hidden "0"\nuset g_other "5"\n'


class QuietGameTests(unittest.TestCase):
    def setUp(self):
        self.ats = Path(tempfile.mkdtemp())
        self.cfg = self.ats / "profiles" / "ABC" / "config.cfg"
        self.cfg.parent.mkdir(parents=True)
        self.cfg.write_text(CFG, encoding="utf-8")

    def test_quiet_then_restore(self):
        changed, orig = qg.apply(self.ats, {"tutorial": True, "heavy": True}, {}, self.ats / "bk")
        self.assertEqual(changed, ["ABC"])
        vals = qg.read_values(self.cfg.read_text(encoding="utf-8"))
        self.assertEqual(vals["g_show_tutorial_hints"], "0")
        self.assertEqual(vals["g_heavy_cargo_popup"], "0")             # missing before: added
        self.assertEqual(vals["g_other"], "5")                         # the rest untouched
        self.assertEqual(vals["g_hud_notifications_keep_hidden"], "0")  # not ticked: untouched
        self.assertEqual(len(list((self.ats / "bk").iterdir())), 1)
        self.assertEqual(orig["ABC"], {"g_show_tutorial_hints": "1", "g_heavy_cargo_popup": None})
        changed, orig = qg.apply(self.ats, {}, orig)                   # all off: the player's own values back
        self.assertEqual(self.cfg.read_text(encoding="utf-8").strip(), CFG.strip())
        self.assertEqual(orig, {})

    def test_no_change_no_write(self):
        changed, _ = qg.apply(self.ats, {}, {})
        self.assertEqual(changed, [])
        qg.apply(self.ats, {"notifications": True}, {})
        changed, _ = qg.apply(self.ats, {"notifications": True}, {"ABC": {"g_hud_notifications_keep_hidden": "0"}})
        self.assertEqual(changed, [])

    def test_window_block(self):                                       # 0.74.23.39: config_local.cfg, both folders
        loc = self.ats / "profiles" / "ABC" / "config_local.cfg"
        loc.write_text('uset g_cam_interior_zoom "0"\nuset g_cam_window_block "0.0"\nuset r_interior "1"\n', encoding="utf-8")
        steam = self.ats / "steam_profiles" / "DEF" / "config_local.cfg"
        steam.parent.mkdir(parents=True)
        steam.write_text('uset r_interior "1"\n', encoding="utf-8")
        self.assertEqual(qg.apply_window_block(self.ats, True, self.ats / "bk"), ["ABC", "DEF"])
        vals = qg.read_values(loc.read_text(encoding="utf-8"))
        self.assertEqual(vals["g_cam_window_block"], "1.0")
        self.assertEqual(vals["g_cam_interior_zoom"], "0")             # the rest untouched
        self.assertEqual(qg.read_values(steam.read_text(encoding="utf-8"))["g_cam_window_block"], "1.0")   # added
        self.assertEqual(len(list((self.ats / "bk").iterdir())), 2)
        self.assertEqual(qg.apply_window_block(self.ats, True), [])    # already so: nothing written
        self.assertEqual(self.cfg.read_text(encoding="utf-8"), CFG)    # config.cfg never touched
        self.assertEqual(qg.apply_window_block(self.ats, False), ["ABC", "DEF"])
        self.assertEqual(qg.read_values(loc.read_text(encoding="utf-8"))["g_cam_window_block"], "0.0")


if __name__ == "__main__":
    unittest.main()
