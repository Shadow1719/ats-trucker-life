"""0.74.25.36: old raw recordings (sessions/spf-*) are deleted - beyond the 30 newest and older than 14 days."""
import os
import tempfile
import time
import unittest
from pathlib import Path

from companion.spf_session import new_session_dir, prune_sessions


class PruneTests(unittest.TestCase):
    def test_keeps_the_newest_and_the_young_ones(self):
        with tempfile.TemporaryDirectory() as d:
            root, now = Path(d), time.time()
            for i in range(40):
                p = root / f"spf-202610{i:02d}-120000"
                p.mkdir()
                (p / "raw.ndjson").write_text("x")
                age = (40 - i) * 86400                         # spf-...00 is the oldest
                os.utime(p, (now - age, now - age))
            (root / "notes").mkdir()                           # not a recording: never touched
            gone = prune_sessions(root, keep=30, days=14, now=now)
            left = sorted(p.name for p in root.iterdir())
            self.assertEqual(gone, 10)
            self.assertIn("notes", left)
            self.assertNotIn("spf-20261000-120000", left)
            self.assertIn("spf-20261010-120000", left)         # one of the 30 newest, although old
            self.assertEqual(len(left), 31)

    def test_a_new_session_prunes_first(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            old = root / "spf-20200101-000000"
            old.mkdir()
            os.utime(old, (0, 0))
            for i in range(30):
                (root / f"spf-2026{i:04d}-000000").mkdir()
            new_session_dir(root)
            self.assertFalse(old.exists())


if __name__ == "__main__":
    unittest.main()
