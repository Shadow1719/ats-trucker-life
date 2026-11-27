"""0.40.1: the app leaves the game's Steam job once, never in a loop, and only when the GAME is in its job."""
import tempfile
import unittest
from pathlib import Path

from companion import jobcheck


class JobCheckTests(unittest.TestCase):
    def test_only_the_games_job_counts(self):
        self.assertTrue(jobcheck.in_game_job(["steam.exe", "amtrucks.exe", "pythonw.exe"]))
        self.assertFalse(jobcheck.in_game_job(["taskhostw.exe", "pythonw.exe"]))      # Task Scheduler's own job
        self.assertFalse(jobcheck.in_game_job([]))                                      # in no job at all

    def test_once_a_minute(self):
        data = Path(tempfile.mkdtemp())
        started = []
        self.assertTrue(jobcheck.escape(Path("run.bat"), data, now=1000.0, launch=started.append))
        self.assertFalse(jobcheck.escape(Path("run.bat"), data, now=1030.0, launch=started.append))   # no loop
        self.assertTrue(jobcheck.escape(Path("run.bat"), data, now=1100.0, launch=started.append))
        self.assertEqual(len(started), 2)

    def test_real_job_list_reads(self):
        names = jobcheck.job_process_names()
        self.assertIsInstance(names, list)
        self.assertNotIn("amtrucks.exe", names)                                         # no game on this box


if __name__ == "__main__":
    unittest.main()
