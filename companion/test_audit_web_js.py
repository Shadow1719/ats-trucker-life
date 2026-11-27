"""Audit 2026-11-03: the page tests in node (a stub DOM, no browser) - WEB-01/02/03 (map.js), WEB-07 (core.js' token),
WEB-08 (settings.js), FW-01 / FW-09 (the v6 Dashboard with a Base snapshot). Skipped where node is not installed."""
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = [ROOT / "tools" / "weather" / "test_audit_web_map.cjs", ROOT / "tools" / "weather" / "test_audit_web_pages.cjs"]


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class NodePageTests(unittest.TestCase):
    def test_the_page_scripts(self):
        r = subprocess.run(["node", "--test", *map(str, TESTS)], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout[-4000:] + r.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
