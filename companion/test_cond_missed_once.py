"""2026-11-10: a missed stretch break was in the log twice (his log 2026-11-09) - _toast logs its text already."""
import types
import unittest

from companion.actions_needs import NeedsActionsMixin


class App(NeedsActionsMixin):
    def __init__(self):
        self.logs, self.toasts = [], []
        self.condition = types.SimpleNamespace(config=types.SimpleNamespace(enabled=True),
                                               tick=lambda *a: ["missed"], status=lambda: None)
        self.tacho = types.SimpleNamespace(day_reset_at=1)
        self._cond_reset_seen = 1
        self.settings = {}

    def t(self, k, **kw):
        return k

    def _toast(self, text, *a, **kw):              # host._toast: the log + the phone
        self.toasts.append(text)
        self._log(text)

    def _log(self, text):
        self.logs.append(text)

    def _save_condition(self):
        pass

    def _draw_condition(self, st):
        pass


class MissedOnceTests(unittest.TestCase):
    def test_missed_break_is_logged_once(self):
        app = App()
        app._condition_tick({})
        self.assertEqual(app.logs.count("cond_missed"), 1)
        self.assertEqual(app.toasts, ["cond_missed"])


if __name__ == "__main__":
    unittest.main()
