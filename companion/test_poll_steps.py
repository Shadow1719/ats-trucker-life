"""0.74.25.35: the 1 s poll - one part failing never stops the others; slow parts are reported once a minute."""
import tempfile
import threading
import unittest
from pathlib import Path

from companion.desktop_ui import DesktopApp


class App:
    _poll_step = DesktopApp._poll_step
    _poll_report = DesktopApp._poll_report
    SLOW_TICK_S = DesktopApp.SLOW_TICK_S

    def __init__(self):
        self.logs = []

    def _log(self, m):
        self.logs.append(m)


class PollStepTests(unittest.TestCase):
    def test_a_failing_part_is_logged_once_and_the_next_one_runs(self):
        app, ran = App(), []

        def boom():
            raise ValueError("bad data")
        for _ in range(3):
            app._poll_step("phone", boom)
            app._poll_step("cb", ran.append, 1)
        self.assertEqual(ran, [1, 1, 1])
        self.assertEqual(len(app.logs), 1)
        self.assertIn("Poll phone: ValueError: bad data", app.logs[0])
        self.assertIn("test_poll_steps.py", app.logs[0])

    def test_slow_parts_once_a_minute(self):
        app = App()
        app.__dict__["_poll_worst"] = {"web": 0.4, "cb": 0.01}
        for _ in range(59):
            app._poll_report(0.5)
        self.assertEqual(app.logs, [])
        app._poll_report(0.5)
        self.assertEqual(len(app.logs), 1)
        self.assertIn("web 400 ms", app.logs[0])
        self.assertNotIn("cb", app.logs[0])
        self.assertEqual(app._poll_worst, {})


class LogApp:
    _log = DesktopApp._log
    _log_drain = DesktopApp._log_drain

    def __init__(self, d):
        self.data_dir = Path(d)
        self._tk_thread = threading.current_thread()
        self.shown = []

    def _log_show(self, line):
        self.shown.append(line)


class LogTests(unittest.TestCase):
    def test_other_threads_wait_for_the_poll(self):
        with tempfile.TemporaryDirectory() as d:
            app = LogApp(d)
            app._log("main")
            t = threading.Thread(target=app._log, args=("from a thread",))
            t.start()
            t.join()
            self.assertEqual(len(app.shown), 1)
            self.assertEqual(len(app._log_lines), 2)
            app._log_drain()
            self.assertTrue(app.shown[-1].endswith("from a thread"))
            self.assertIn("from a thread", (Path(d) / "activity.log").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
