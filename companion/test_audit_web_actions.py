"""WEB-04 / FW-07 (audit 2026-11-03): what an /api/do request reaches.
WEB-04: the panel buttons (Updates > versions: Install; Mods settings: a value, Put the file back) reach run_action on
        the card with that panel - and only there.
FW-07:  a key button without the phone addon (no _do_button) is dropped, not an AttributeError."""
import unittest

from companion import ui_web


def _app(with_buttons=True):
    calls = []

    class App(ui_web.WebUiMixin):
        def run_action(self, f, a, arg=None):
            calls.append((f, a, arg))

    if with_buttons:
        App._do_button = lambda self, b: calls.append(("button", b))
    app = App()
    app.t = lambda k, **kw: k
    app._log = lambda *a: None
    app._web_feed = lambda force=False: None
    return app, calls


class PanelActionTests(unittest.TestCase):
    def test_panel_buttons_reach_their_card(self):
        app, calls = _app()
        app._web_request({"a": "action", "f": "updates", "id": "upd_pick", "arg": "0.74.20"})
        app._web_request({"a": "action", "f": "mods_settings", "id": "ms_set", "arg": '["tr", "s", "k", "1"]'})
        app._web_request({"a": "action", "f": "mods_settings", "id": "ms_restore", "arg": "tr"})
        self.assertEqual(calls, [("updates", "upd_pick", "0.74.20"), ("mods_settings", "ms_set", '["tr", "s", "k", "1"]'),
                                 ("mods_settings", "ms_restore", "tr")])

    def test_panel_buttons_are_not_open_on_other_cards(self):
        app, calls = _app()
        app._web_request({"a": "action", "f": "mods_settings", "id": "upd_pick", "arg": "0.1"})
        app._web_request({"a": "action", "f": "updates", "id": "ms_set", "arg": "[]"})
        app._web_request({"a": "action", "f": "lights", "id": "ms_restore", "arg": "tr"})
        self.assertEqual(calls, [])


class ButtonTests(unittest.TestCase):
    def test_a_button_without_the_phone_addon_is_dropped(self):
        app, calls = _app(with_buttons=False)
        app._web_request({"a": "button", "b": "cb_police"})            # raised AttributeError before
        self.assertEqual(calls, [])
        app, calls = _app()
        app._web_request({"a": "button", "b": "cb_police"})
        self.assertEqual(calls, [("button", "cb_police")])


if __name__ == "__main__":
    unittest.main()
