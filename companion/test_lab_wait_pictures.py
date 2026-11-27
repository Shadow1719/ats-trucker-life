"""dev 2026-11-07 LAB (the maintainer's waiting-screen pictures): a picture behind every waiting screen."""
import unittest
from pathlib import Path
from unittest import mock

from companion import probe_dashboard as pd
from companion.core_src import core_source   # 2026-11-10: the core with its cut-out blocks

ROOT = Path(__file__).resolve().parents[1]


class WaitPicturesTests(unittest.TestCase):
    def setUp(self):
        self.sent = []
        p = mock.patch.object(pd, "send_command", side_effect=lambda line: self.sent.append(line) or True)
        p.start()
        self.addCleanup(p.stop)
        for name, value in (("skip_picture_gate", None), ("_skip_picture_on", False)):
            g = mock.patch.object(pd, name, value)
            g.start()
            self.addCleanup(g.stop)

    def test_every_kind_has_its_picture_at_1080p(self):
        d = pd.skip_picture_dir()
        self.assertIsNotNone(d)
        for kind in pd.SKIP_KINDS:
            self.assertTrue((d / "1080p" / f"{pd.SKIP_PICTURES[kind]}.jpg").is_file(), kind)
        self.assertTrue((d / "1080p" / "wait_tyre.jpg").is_file())

    def test_lab_off_the_lines_stay_0800s(self):
        pd.skip_screen("sleep", "Sleep", "zz")
        pd.skip_screen_off()
        self.assertEqual(len(self.sent), 2)
        self.assertTrue(self.sent[0].startswith("SKIPFX sleep "))
        self.assertEqual(self.sent[1], "SKIPFX 0")

    def test_lab_on_the_kinds_picture_before_the_screen(self):
        pd.skip_picture_gate = lambda: True
        pd.skip_screen("wait", "No loads", "")
        folder, name = self.sent[0][len("SKIPBG "):].split("\t")
        self.assertEqual(name, "wait_noload")
        self.assertTrue((Path(folder) / "1080p" / "wait_noload.jpg").is_file())
        self.assertTrue(self.sent[1].startswith("SKIPFX wait "))

    def test_a_caller_names_another_picture_unknown_one_none(self):
        pd.skip_picture_gate = lambda: True
        pd.skip_screen("repair", "Spare", "", picture="wait_tyre")
        self.assertTrue(self.sent[0].endswith("\twait_tyre"))
        pd.skip_screen("repair", "Spare", "", picture="no_such_picture")
        self.assertEqual(self.sent[2], "SKIPBG 0")             # the tyre must not stay behind this one

    def test_off_clears_the_picture_too(self):
        pd.skip_picture_gate = lambda: True
        pd.skip_screen("sleep", "Sleep", "")
        pd.skip_screen_off()
        self.assertEqual(self.sent[-2:], ["SKIPBG 0", "SKIPFX 0"])

    def test_core_picks_the_size_by_the_games_height(self):
        src = (ROOT / "tools" / "spf-probe" / "hud_overlay.hpp").read_text(encoding="ascii")
        self.assertIn('vh >= 2000.0f ? "4k" : vh >= 1400.0f ? "2k" : "1080p"', src)
        self.assertIn("skip_picture(ui, dl, vw, vh, a);", src)
        self.assertIn('line.rfind("SKIPBG ", 0) == 0',
                      core_source())

    def test_base_build_ships_them(self):
        self.assertIn('"wait_screens"', (ROOT / "tools" / "deploy" / "base_build.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
