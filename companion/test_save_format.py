"""0.74.12: switching ATS to text saves (save_format.py)."""
import tempfile
import unittest
from pathlib import Path

from companion import save_format as sf


class SaveFormatTests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        (self.d / "config.cfg").write_text('uset g_fps_limit "60"\nuset g_save_format "0"\n', encoding="utf-8")

    def test_sets_text_saves_with_a_backup(self):
        self.assertEqual(sf.current(self.d), "0")
        self.assertEqual(len(sf.ensure_text(self.d)), 1)
        self.assertEqual(sf.current(self.d), "2")
        self.assertIn('uset g_fps_limit "60"', (self.d / "config.cfg").read_text())
        self.assertEqual(len(list(self.d.glob("config.cfg.bak-tl-*"))), 1)
        self.assertEqual(sf.ensure_text(self.d), [])                       # already text: nothing touched

    def test_a_profile_value_wins_and_is_fixed_too(self):
        p = self.d / "profiles" / "abc"
        p.mkdir(parents=True)
        (p / "config.cfg").write_text('uset g_save_format "0"\n', encoding="utf-8")
        (self.d / "config.cfg").write_text('uset g_save_format "2"\n', encoding="utf-8")
        self.assertEqual(sf.current(self.d), "0")
        sf.ensure_text(self.d)
        self.assertEqual(sf.current(self.d), "2")

    def test_missing_variable_is_added(self):
        (self.d / "config.cfg").write_text('uset g_fps_limit "60"\n', encoding="utf-8")
        self.assertIsNone(sf.current(self.d))
        sf.ensure_text(self.d)
        self.assertEqual(sf.current(self.d), "2")
