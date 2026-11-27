"""0.74.25.52: the dev command inbox (<data>/dev_core_cmd.txt -> the core, through the running app)."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from companion import probe_dashboard


class _Stop(Exception):
    pass


class DevInboxTest(unittest.TestCase):
    def _run_once(self, data, dev=True, sent=True):
        calls = {"n": 0}

        def sleep(_s):
            calls["n"] += 1
            if calls["n"] > 1:
                raise _Stop

        got = []
        with mock.patch("companion.edition.dev", return_value=dev), \
                mock.patch.object(probe_dashboard.time, "sleep", sleep), \
                mock.patch.object(probe_dashboard, "send_command", lambda x: got.append(x) or sent):
            try:
                probe_dashboard.dev_inbox(data)
            except _Stop:
                pass
        return got

    def test_lines_go_to_the_core_and_the_file_empties(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "dev_core_cmd.txt").write_text("WORLD near 150\n\nTELEPORT 1 2 3\n", encoding="utf-8")
            self.assertEqual(self._run_once(d), ["WORLD near 150", "TELEPORT 1 2 3"])
            self.assertEqual((Path(d) / "dev_core_cmd.txt").read_text(encoding="utf-8"), "")
            log = (Path(d) / "dev_core_cmd.log").read_text(encoding="utf-8")
            self.assertIn("sent WORLD near 150", log)
            self.assertEqual(len(log.splitlines()), 2)

    def test_not_connected_is_logged(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "dev_core_cmd.txt").write_text("WORLD info\n", encoding="utf-8")
            self._run_once(d, sent=False)
            self.assertIn("NOT SENT WORLD info", (Path(d) / "dev_core_cmd.log").read_text(encoding="utf-8"))

    def test_base_build_never_reads_it(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "dev_core_cmd.txt").write_text("WORLD info\n", encoding="utf-8")
            self.assertEqual(self._run_once(d, dev=False), [])
            self.assertEqual((Path(d) / "dev_core_cmd.txt").read_text(encoding="utf-8"), "WORLD info\n")


if __name__ == "__main__":
    unittest.main()
