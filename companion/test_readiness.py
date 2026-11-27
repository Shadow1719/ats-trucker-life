"""2026-11-08 (the maintainer: "o atentionare inainte sa pornesti jocul, DACA aplicatia face ceva sau ii lipseste ceva. eu nu am de
unde sa stiu ca lipsesc fisiere"): the app says what it is doing and what is missing, in time."""
import tempfile
import unittest
from pathlib import Path

from companion import readiness as r
from companion.modules import Module


class CoreFindingTests(unittest.TestCase):
    def test_licensed_pc_on_the_free_core_the_session_of_2026_11_08(self):
        self.assertEqual(r.core_finding(True, "full", "base", False, True), "ready_core_base_game")   # game on: close it
        self.assertEqual(r.core_finding(True, "full", "base", False, False), "ready_core_installing")  # closed: wait
        self.assertEqual(r.core_finding(True, None, "base", True, False), "ready_core_fetching")
        self.assertIsNone(r.core_finding(True, "full", "full", False, True))

    def test_free_pc_any_core_is_fine_none_is_not(self):
        self.assertIsNone(r.core_finding(False, None, "base", False, True))
        self.assertEqual(r.core_finding(False, None, None, False, False), "ready_core_none")
        self.assertEqual(r.core_finding(False, None, None, False, True), "ready_core_none_game")


class FilesTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)

    def test_a_pattern_a_folder_and_a_file_in_any_addon_folder(self):
        (self.root / "a" / "assets" / "needs").mkdir(parents=True)
        (self.root / "a" / "assets" / "needs" / "insp_thump_1.wav").write_bytes(b"x")
        (self.root / "b" / "data").mkdir(parents=True)
        (self.root / "b" / "data" / "x.json").write_text("{}")
        m = Module("m", "paid", assets=("needs/insp_*", "needs/act_*"), data=("x.json", "y.json"))
        self.assertEqual(r.missing_files(m, [self.root / "a", self.root / "b"]), ["assets/needs/act_*", "data/y.json"])

    def test_an_empty_folder_counts_as_missing(self):
        (self.root / "knock_audio").mkdir()
        self.assertFalse(r.has_content(self.root / "knock_audio"))
        (self.root / "knock_audio" / "a.wav").write_bytes(b"x")
        self.assertTrue(r.has_content(self.root / "knock_audio"))
        self.assertFalse(r.has_content(self.root / "nope"))

    def test_tail_reads_only_the_end(self):
        f = self.root / "l.log"
        f.write_text("\n".join(f"line {i}" for i in range(5000)))
        got = r.tail(f, max_bytes=200, lines=5)
        self.assertEqual(got[-1], "line 4999")
        self.assertEqual(len(got), 5)
        self.assertEqual(r.tail(self.root / "none.log"), [])


class StateTests(unittest.TestCase):
    def test_the_worst_one_wins(self):
        self.assertEqual(r.state_of([]), "ok")
        self.assertEqual(r.state_of([{"level": "missing"}]), "missing")
        self.assertEqual(r.state_of([{"level": "missing"}, {"level": "restart"}]), "restart")
        self.assertEqual(r.state_of([{"level": "restart"}, {"level": "wait"}]), "wait")


class TickTests(unittest.TestCase):
    def test_a_finding_is_logged_once_and_told_in_game(self):
        from unittest import mock

        class App(r.ReadyMixin):
            def __init__(self):
                self.logs, self.toasts, self.root = [], [], mock.Mock()
                self.items = [{"id": "x", "level": "missing", "text": "the text"}]

            def t(self, k, **kw):
                return k

            def _log(self, s):
                self.logs.append(s)

            def _toast(self, *a):
                self.toasts.append(a)

            def ready_items(self, game):
                return self.items
        a = App()
        with mock.patch("companion.updater.ats_running", return_value=True):
            a._ready_tick()
            a._ready_tick()
            self.assertEqual(len(a.logs), 1)
            self.assertEqual(len(a.toasts), 1)
            self.assertEqual(a.ready_state()["state"], "missing")
            self.assertNotIn("log", a.ready_state())             # the logs only while the panel is open
            a._log_panel_on, a._log_lines = True, ["one"]
            with mock.patch.object(a, "_ready_core_log", return_value=["core"]):
                s = a.ready_state()
            self.assertEqual((s["log"], s["core_log"]), (["one"], ["core"]))
            a.items = []
            a._ready_tick()
            self.assertIn("solved", a.logs[-1])


if __name__ == "__main__":
    unittest.main()
