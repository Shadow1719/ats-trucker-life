"""0.73.88: a second start brings the window that is already open to the front - the WebView2 one, never the hidden
Tk engine (the old v5 window) that carries the same title."""
import unittest

from companion.instance import WINDOW_TITLE, pick_window


class PickWindowTests(unittest.TestCase):
    def test_the_visible_window_wins_over_the_hidden_engine(self):
        hidden_engine, webview = 11, 22
        self.assertEqual(pick_window([(hidden_engine, WINDOW_TITLE, False), (5, "Other", True),
                                      (webview, WINDOW_TITLE, True)]), webview)

    def test_the_hidden_one_only_when_alone(self):
        self.assertEqual(pick_window([(11, WINDOW_TITLE, False)]), 11)

    def test_the_tk_engine_is_never_brought_up(self):
        # 0.74.21 (the maintainer: "a second start opens v5, and closing either closes both")
        tk, web = (11, WINDOW_TITLE, False, "TkTopLevel"), (22, WINDOW_TITLE, False, "WinUIDesktopWin32WindowClass")
        self.assertEqual(pick_window([tk, web]), 22)                 # even a hidden (minimised) web window first
        self.assertEqual(pick_window([tk]), 0)                       # a hidden Tk window alone: never shown
        self.assertEqual(pick_window([(11, WINDOW_TITLE, True, "TkTopLevel")]), 11)   # the v5 skin itself

    def test_nothing_of_ours(self):
        self.assertEqual(pick_window([(5, "Other", True)]), 0)


if __name__ == "__main__":
    unittest.main()
