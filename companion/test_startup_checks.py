"""Slow archive checks must not block Settings construction or touch destroyed widgets."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from companion.desktop_ui import DesktopApp


class StartupChecksTests(unittest.TestCase):
    def setup_check(self):
        app = SimpleNamespace(root=Mock(), _run=Mock(), t=lambda key, **kw: key + kw.get("m", ""))
        label, scan = Mock(), Mock(return_value=["Example mod"])
        label.winfo_exists.return_value = True
        with patch("companion.desktop_ui.ttk.Label", return_value=label):
            DesktopApp._mod_conflicts_label(app, object(), scan, "conflict")
        return app, label, scan

    def test_scan_is_deferred_and_result_is_rendered_only_by_completion_callback(self):
        app, label, scan = self.setup_check()
        scan.assert_not_called()
        app._run.assert_not_called()
        app.root.after.call_args.args[1]()
        work, done = app._run.call_args.args
        with patch("companion.mod_sources.only_active", side_effect=lambda found: found):   # not this PC's active mods
            found = work()
        scan.assert_called_once_with()
        label.configure.assert_not_called()
        done(found, None)
        label.configure.assert_called_once_with(text="conflictExample mod")

    def test_destroyed_page_is_not_scanned_or_updated(self):
        app, label, scan = self.setup_check()
        label.winfo_exists.return_value = False
        app.root.after.call_args.args[1]()
        app._run.assert_not_called()
        app, label, scan = self.setup_check()
        app.root.after.call_args.args[1]()
        _, done = app._run.call_args.args
        label.winfo_exists.return_value = False
        done(["Example mod"], None)
        label.configure.assert_not_called()

    def test_empty_result_hides_pending_and_failure_does_not_claim_no_conflicts(self):
        app, label, _ = self.setup_check()
        app.root.after.call_args.args[1]()
        _, done = app._run.call_args.args
        done([], None)
        label.pack_forget.assert_called_once_with()
        done(None, OSError("missing archive"))
        label.configure.assert_called_once_with(text="mod_scan_failed")


if __name__ == "__main__":
    unittest.main()
