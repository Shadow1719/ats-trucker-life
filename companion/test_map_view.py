import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from companion.app_settings import Settings
from companion.map_view import clean_view, clean_window
from companion.ui_web import WebUiMixin


class MapViewTests(unittest.TestCase):
    def test_window_survives_settings_reload_and_accepts_second_monitor(self):
        with tempfile.TemporaryDirectory() as folder:
            settings = Settings(Path(folder)/'settings.json')
            app = SimpleNamespace(settings=settings)
            bounds = {'x': -1500, 'y': 80, 'width': 1100, 'height': 760}
            WebUiMixin._web_request(app, {'a': 'map_window', 'bounds': bounds})
            self.assertEqual(Settings(settings.path).get('map_window'), bounds)
            WebUiMixin._web_request(app, {'a': 'map_window', 'bounds': {'width': 0}})
            self.assertEqual(Settings(settings.path).get('map_window'), bounds)

    def test_invalid_window_bounds_are_rejected(self):
        for bounds in [None, {}, {'x': True, 'y': 0, 'width': 900, 'height': 700},
                       {'x': 0, 'y': float('inf'), 'width': 900, 'height': 700},
                       {'x': 0, 'y': 0, 'width': 0, 'height': 700}]:
            self.assertIsNone(clean_window(bounds))

    def test_view_survives_settings_reload(self):
        with tempfile.TemporaryDirectory() as folder:
            settings = Settings(Path(folder)/'settings.json')
            app = SimpleNamespace(settings=settings)
            view = {'lat': 44.2, 'lon': -85.5, 'zoom': 7}
            WebUiMixin._web_request(app, {'a': 'map_view', 'view': view})
            self.assertEqual(Settings(settings.path).get('map_view'), view)
            WebUiMixin._web_request(app, {'a': 'map_view', 'view': {'lat': 900}})
            self.assertEqual(Settings(settings.path).get('map_view'), view)

    def test_invalid_values_are_rejected(self):
        for view in [None, {}, {'lat': True, 'lon': 0, 'zoom': 5},
                     {'lat': 0, 'lon': float('nan'), 'zoom': 5},
                     {'lat': 0, 'lon': 0, 'zoom': 4.5},
                     {'lat': 0, 'lon': 181, 'zoom': 5}]:
            self.assertIsNone(clean_view(view))
