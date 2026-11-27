"""0.74.25.35: the settings page's values are built again only after a change (or after SV_MAX_AGE)."""
import unittest
from types import SimpleNamespace
from unittest import mock

from companion import app_settings, shortcut, ui_state


class App:
    def __init__(self):
        self.store = SimpleNamespace(rev=0)
        self.settings = SimpleNamespace(get=lambda k: ["cb"] if k == "set_open" else None)
        self._fstatus = {"cb": "ok"}
        self.lang = "en"

    def settings_store(self):
        return self.store


class CacheTests(unittest.TestCase):
    def test_built_again_after_a_write_an_action_or_the_max_age(self):
        app, builds = App(), []

        def build(a, st, now):
            builds.append(now)
            return {"v": {"s.x": len(builds)}}
        with mock.patch.object(ui_state, "_settings_values", build), mock.patch.object(ui_state.time, "monotonic") as mono:
            mono.return_value = 100.0
            first = ui_state.settings_values(app)
            ui_state.settings_values(app)
            self.assertEqual(len(builds), 1)
            self.assertEqual(first["status"], {"cb": "ok"})
            self.assertEqual(first["open"], ["cb"])
            app._fstatus = {"cb": "changed"}                      # statuses are always fresh
            self.assertEqual(ui_state.settings_values(app)["status"], {"cb": "changed"})
            app.store.rev += 1                                    # a value set from the page
            self.assertEqual(ui_state.settings_values(app)["v"]["s.x"], 2)
            app_settings.REV[0] += 1                              # a setting written anywhere
            ui_state.settings_values(app)
            app._act_rev = 1                                      # a card's button
            ui_state.settings_values(app)
            self.assertEqual(len(builds), 4)
            mono.return_value = 100.0 + ui_state.SV_MAX_AGE + 0.1
            ui_state.settings_values(app)
            self.assertEqual(len(builds), 5)


class DesktopTests(unittest.TestCase):
    def test_the_desktop_folder_is_asked_once(self):
        calls = []
        with mock.patch.object(shortcut, "_DESKTOP", []), mock.patch.object(shortcut, "sys") as fake_sys, \
                mock.patch.object(shortcut, "_ps", lambda s: calls.append(s) or "C:\\Users\\X\\Desktop"):
            fake_sys.platform = "win32"
            shortcut.desktop_dir()
            shortcut.desktop_dir()
        self.assertEqual(len(calls), 1)


class SettingsWriteTests(unittest.TestCase):
    def test_the_same_plain_value_is_not_written_again_a_list_is(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            s = app_settings.Settings(Path(d) / "settings.json")
            with mock.patch.object(app_settings, "atomic_write_json") as w:
                s.set("reshade_light_strength", 55)
                s.set("reshade_light_strength", 55)
                s.set("reshade_light_strength", 55.0)            # another type: written
                items = ["cb"]
                s.set("radial_x_items", items)
                items.append("laptop")                            # changed in place, then set: written
                s.set("radial_x_items", items)
            self.assertEqual(w.call_count, 4)


if __name__ == "__main__":
    unittest.main()
