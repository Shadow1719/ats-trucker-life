"""0.59: real places of game cities and the live weather (no network: the web answers are faked)."""
import tempfile
import unittest
from pathlib import Path

from companion.geo import Places, split_place, state_code
from companion.live_weather import LiveConfig, LiveWeather, reading


class PlacesTests(unittest.TestCase):
    def test_built_in_cities_and_state_tokens(self):
        p = Places(fetch=lambda url: self.fail("no web needed"))
        self.assertEqual(state_code("wyoming"), ("US", "WY"))
        self.assertEqual(state_code("kbritish_columbia"), ("CA", "BC"))
        self.assertEqual(state_code("OR"), ("US", "OR"))
        self.assertIsNotNone(p.lookup("Portland", "oregon"))
        self.assertNotEqual(p.lookup("Portland", "oregon"), p.lookup("Portland", "maine"))
        self.assertEqual(split_place("Rock Springs, WY"), ("Rock Springs", "WY"))
        self.assertIsNone(p.lookup("Nowhere", "chihuahua"))

    def test_no_web_geocoder_any_more(self):
        # 0.74.25.26: Open-Meteo's geocoder is non-commercial only - a city not in the list stays unknown
        # (the live weather then uses the truck's place from the map calibration)
        calls = []
        p = Places(Path(tempfile.mkdtemp()) / "places.json", fetch=lambda url: calls.append(url) or {})
        self.assertIsNone(p.lookup("Zzytown", "wyoming"))
        self.assertEqual(calls, [])

    def test_offline_is_unknown_not_an_error(self):
        def down(url):
            raise OSError("blocked")
        self.assertIsNone(Places(fetch=down).lookup("Zzytown", "wyoming"))


class LiveTests(unittest.TestCase):
    def test_reading_reduces_the_sky_to_the_games_two_states(self):
        self.assertEqual(reading({"current": {"weather_code": 63, "precipitation": 1.2}})["game"], "bad")
        self.assertEqual(reading({"current": {"weather_code": 95}})["kind"], "storm")
        self.assertEqual(reading({"current": {"weather_code": 45}})["game"], "nice")          # fog: the game has none
        self.assertEqual(reading({"current": {"weather_code": 61, "precipitation": 0.05}}, 0.2)["game"], "nice")
        self.assertIsNone(reading({"current": {"weather_code": 1234}}))

    def test_a_change_needs_confirming_readings(self):
        seq = iter([63, 63, 0, 63, 0, 0])
        lw = LiveWeather(config=LiveConfig(confirm=2), fetch=lambda url: {"current": {"weather_code": next(seq), "precipitation": 1}})
        out = [lw.update("Cheyenne, WY", (41.1, -104.8), now=i * 1000) for i in range(6)]
        self.assertEqual(out, [None, "bad", None, None, None, "nice"])
        self.assertEqual(lw.last["place"], "Cheyenne, WY")

    def test_due_by_time_or_new_place_and_off(self):
        lw = LiveWeather(config=LiveConfig(interval_min=15))
        lw.place, lw.at = "A", 0
        self.assertFalse(lw.due("A", 60))
        self.assertTrue(lw.due("A", 15 * 60))
        self.assertTrue(lw.due("B", 60))
        lw.config.mode = "off"
        self.assertFalse(lw.due("B", 60))
        self.assertEqual(LiveConfig(mode="x", interval_min=1, confirm=9).clean().__dict__,
                         {"mode": "log", "interval_min": 5.0, "min_rain_mm": 0.0, "confirm": 6})


if __name__ == "__main__":
    unittest.main()


class AlertTests(unittest.TestCase):
    def test_nws_filters_and_kinds(self):
        from companion.wx_alerts import AlertConfig, from_nws
        data = {"features": [
            {"properties": {"id": "a", "event": "Severe Thunderstorm Warning", "severity": "Severe", "headline": "STW"}},
            {"properties": {"id": "b", "event": "Tornado Watch", "severity": "Severe"}},
            {"properties": {"id": "c", "event": "Winter Storm Warning", "severity": "Moderate"}},
            {"properties": {"id": "d", "event": "Tornado Warning", "severity": "Extreme"}}]}
        got = [a["id"] for a in from_nws(data, AlertConfig())]
        self.assertEqual(got, ["a", "d"])                                       # no watch, Moderate under the bar
        got = [a["id"] for a in from_nws(data, AlertConfig(min_severity="Moderate", warnings_only=False))]
        self.assertEqual(got, ["a", "b", "c", "d"])
        self.assertEqual([a["id"] for a in from_nws(data, AlertConfig(kinds=["tornado"]))], ["d"])

    def test_model_alerts_and_once_only(self):
        from datetime import date

        from companion.weather import WeatherModel
        from companion.wx_alerts import AlertConfig, Watch, from_model
        m, cfg, w = WeatherModel(), AlertConfig(ahead_hours=12), Watch()
        found = []
        for k in range(120):                                     # a plains spring: storms come
            found += w.new(from_model(m, "KS_east", date(2026, 5, 1 + k % 28), 6.0, cfg))
        self.assertTrue(any(a["kind"] == "thunderstorm" for a in found))
        self.assertEqual(len({a["id"] for a in found}), len(found))
        self.assertEqual(w.new(found), [])

    def test_tone_is_a_wav(self):
        from companion.wx_alerts import tone
        b = tone(1.0, 50)
        self.assertTrue(b.startswith(b"RIFF"))
        self.assertGreater(len(b), 40000)


class AlertWiringTests(unittest.TestCase):
    """The app side: settings -> AlertConfig, one alert -> sound + in-game note + banner, each switchable."""

    def _app(self, **over):
        from companion.app_settings import DEFAULTS
        from companion.live_ui import LiveMixin
        from companion.wx_alerts import Watch

        class S(dict):
            def get(self, k):
                return dict.get(self, k, DEFAULTS.get(k))

            def set(self, k, v):
                self[k] = v

        class Ann:
            def __init__(self):
                self.clips = []

            def play_raw(self, c):
                self.clips += c

        class App(LiveMixin):
            lang = "en"

            def t(self, k, **kw):
                return k

            def _log(self, m):
                self.logs.append(m)

            def _phone_note(self, *a, **kw):
                self.notes.append((a, kw))

        app = App()
        app.settings = S({"ui_skin": "v6", **over})
        app.announcer, app.logs, app.notes = Ann(), [], []
        app._alert_watch, app._alert_now, app._alert_win = Watch(), None, None
        app.root = type("Root", (), {"after": lambda self, ms, fn=None: None})()     # 0.69: the banner hides itself
        return app

    A = {"id": "x1", "kind": "thunderstorm", "event": "Severe Thunderstorm Warning", "headline": "SVR TSTM until 5 PM",
         "source": "nws", "area": "Sweetwater, WY"}

    def test_defaults_build_a_clean_config(self):
        cfg = self._app()._alert_cfg()
        self.assertTrue(cfg.enabled and cfg.sound and cfg.banner and cfg.ingame)
        self.assertEqual(cfg.min_severity, "Severe")
        self.assertEqual(len(cfg.kinds), 6)

    def test_fire_plays_notes_and_shows(self):
        app = self._app()
        app._alert_fire(dict(self.A))
        self.assertEqual(len(app.announcer.clips), 1)
        self.assertEqual(len(app.notes), 1)
        self.assertEqual(app._alert_now["id"], "x1")
        app._alert_ok()
        self.assertIsNone(app._alert_now)

    def test_each_part_switches_off(self):
        app = self._app(alert_sound=False, alert_ingame=False, alert_banner=False)
        app._alert_fire(dict(self.A))
        self.assertEqual((app.announcer.clips, app.notes, app._alert_now), ([], [], None))
        self.assertTrue(app.logs)
        app = self._app(alert_on=False)
        app._alert_fire(dict(self.A))
        self.assertEqual(app.logs, [])
