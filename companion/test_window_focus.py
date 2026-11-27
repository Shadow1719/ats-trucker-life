"""Map focus is retried asynchronously and requested for an existing map too."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from companion.ui_web import WebUiMixin


class MapFocusTests(unittest.TestCase):
    def test_existing_map_is_raised_without_launching_another(self):
        app = SimpleNamespace(ui_server=SimpleNamespace(port=1234, token="test"),
                              settings={"wx_source": "live"},
                              _web_watch_on=True, _web_feed=Mock(), _web_roads=Mock(), _map_focus=Mock(),
                              _map_proc=SimpleNamespace(poll=lambda: None))
        with patch.dict("os.environ", {"ATS_UI_DEMO": "0"}), patch("companion.ui_web.open_window") as launch:
            WebUiMixin._map_open(app)
        app._map_focus.assert_called_once_with()
        launch.assert_not_called()

    def test_delayed_window_uses_tk_retry_and_correct_process(self):
        root = Mock()
        root.winfo_id.return_value = 17
        root.winfo_viewable.return_value = True
        app = SimpleNamespace(root=root, _map_proc=SimpleNamespace(pid=42, poll=lambda: None), _map_focus=Mock())
        with patch("companion.ui_web.sys.platform", "win32"), \
                patch("companion.window_focus.raise_map_window", return_value=False) as focus:
            WebUiMixin._map_focus(app)
        focus.assert_called_once_with(42, 17)
        delay, callback = root.after.call_args.args
        self.assertEqual(delay, 200)
        callback()
        app._map_focus.assert_called_once_with(1)

    def test_edge_reused_browser_does_not_open_duplicate_map(self):
        app = SimpleNamespace(ui_server=SimpleNamespace(port=1234, token="test"),
                              settings={"wx_source": "live"},
                              _web_watch_on=True, _web_feed=Mock(), _web_roads=Mock(), _map_focus=Mock(return_value=True),
                              _map_proc=SimpleNamespace(poll=lambda: 0))
        with patch.dict("os.environ", {"ATS_UI_DEMO": "0"}), patch("companion.ui_web.open_window") as launch:
            WebUiMixin._map_open(app)
        app._map_focus.assert_called_once_with()
        launch.assert_not_called()

    def test_retry_has_a_limit(self):
        root = Mock()
        app = SimpleNamespace(root=root, _map_proc=SimpleNamespace(pid=42, poll=lambda: None))
        with patch("companion.ui_web.sys.platform", "win32"), \
                patch("companion.window_focus.raise_map_window", return_value=False):
            WebUiMixin._map_focus(app, 25)
        root.after.assert_not_called()

    def test_map_open_is_blocked_before_starting_server_or_browser(self):
        for source in ("app", "off", None):
            app = SimpleNamespace(settings={"wx_source": source}, _log=Mock(), t=lambda key: key)
            with patch("companion.ui_web.UiServer") as server, patch("companion.ui_web.open_window") as launch:
                WebUiMixin._map_open(app)
            server.assert_not_called()
            launch.assert_not_called()
            app._log.assert_called_once_with("live_map_only")
