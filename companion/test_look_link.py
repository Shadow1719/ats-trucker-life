"""2026-11-10: TruckerLifeLook's weather file (look_weather.txt) and the ring's Defroster (look_link.py)."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from companion import look_link, probe_dashboard, radial_plan, radial_ui


class S(dict):
    def set(self, k, v):
        self[k] = v


class App(look_link.LookLinkMixin):
    def __init__(self, probe_dir):
        self.settings = S(probe_dir=str(probe_dir), look_defrost=False)
        self.logs = []

    def _log(self, m):
        self.logs.append(m)


class LookLinkTests(unittest.TestCase):
    def setUp(self):
        self.plugins = Path(tempfile.mkdtemp())
        self.core = self.plugins / "TruckerLifeCore"
        self.core.mkdir()
        p = mock.patch.object(probe_dashboard, "telemetry", return_value={"world.temperature": -7.46, "world.rain": 0.6})
        p.start()
        self.addCleanup(p.stop)

    def read(self):
        f = self.plugins / "TruckerLifeLook" / "look_weather.txt"
        return dict(l.split(" = ") for l in f.read_text(encoding="utf-8").splitlines())

    def test_nothing_without_look(self):
        app = App(self.core)
        app._look_tick(force=True)
        self.assertFalse((self.plugins / "TruckerLifeLook").exists())
        self.assertFalse(app.look_installed())

    def test_the_file_and_the_defroster(self):
        (self.plugins / "TruckerLifeLook").mkdir()
        app = App(self.core)
        app._om_last = {"dew": -9.44}
        app._look_tick(force=True)
        v = self.read()
        self.assertEqual((v["temp"], v["dew"], v["rain"], v["defrost"]), ("-7.5", "-9.4", "0.60", "0"))
        self.assertLess(abs(int(v["time"]) - time.time()), 5)
        self.assertTrue(app.look_defrost_toggle())             # the ring: at once, not 30 s later
        self.assertEqual(self.read()["defrost"], "1")
        self.assertFalse((self.plugins / "TruckerLifeLook" / "look_weather.tmp").exists())

    def test_no_dew_when_we_have_none_or_a_bad_one(self):
        self.assertNotIn("dew", look_link.weather_text(5.0, None, None, False, 0))
        self.assertNotIn("dew", look_link.weather_text(5.0, 9.0, None, False, 0))   # above the air: nonsense
        self.assertIn("rain = 0.00", look_link.weather_text(None, None, None, True, 0))

    def test_the_ring(self):
        self.assertIn("defrost", radial_ui.ACTIONS)
        self.assertIn("glass", radial_plan.STATE_CATS["driving"])
        s = S(radial_x_items=["radio"])
        radial_ui.add_defrost_to_ring(s)
        self.assertEqual(s["radial_x_items"], ["radio", "defrost"])


if __name__ == "__main__":
    unittest.main()
