"""0.77.0: the notice for features off on the player's ATS build; the core's per-build rows."""
import re
import unittest
from pathlib import Path

from companion import game_compat

ROOT = Path(__file__).resolve().parent


class GameCompatTests(unittest.TestCase):
    def test_nothing_off_no_notice(self):
        self.assertIsNone(game_compat.message(None))
        self.assertIsNone(game_compat.message({"build": "1.62.1.1", "known": True, "off": []}))

    def test_unknown_build_names_what_is_off(self):
        m = game_compat.message({"build": "1799999999", "known": False, "off": ["walk_ground"]})
        self.assertTrue(m.startswith("Your ATS version - not available on it yet: walking on foot"))
        self.assertTrue(m.endswith("Everything else works."))

    def test_once_per_build(self):
        from companion import probe_dashboard

        class App:
            logs, toasts = [], []
            def _log(self, m): self.logs.append(m)
            def _toast(self, *a): self.toasts.append(a)
        app = App()
        with probe_dashboard.lock:
            probe_dashboard.state["compat"] = {"build": "1799999999", "known": False, "off": ["walk_ground"]}
        try:
            game_compat.tick(app)
            game_compat.tick(app)
            self.assertEqual(len(app.toasts), 1)
        finally:
            with probe_dashboard.lock:
                probe_dashboard.state["compat"] = None

    def test_the_core_keeps_1_61_and_adds_1_62(self):
        src = (ROOT.parent / "tools" / "spf-probe" / "world_query.hpp").read_text(encoding="utf-8")
        rows = re.findall(r'\{(\d+)u, (0x[0-9a-f]+), "([0-9.]+)"\}', src)
        self.assertIn(("1791880364", "0x2504268", "1.61.3.18"), rows)
        self.assertIn(("1793560527", "0x2504268", "1.61.3.23"), rows)
        self.assertIn(("1793691899", "0x2557328", "1.62.1.1"), rows)


if __name__ == "__main__":
    unittest.main()
