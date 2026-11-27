"""0.78.0: the low sun ahead; the cab light at night; core CABCTL names."""
import unittest
from pathlib import Path

from companion import sun_glare
from companion.core_src import core_source   # 2026-11-10: the core with its cut-out blocks

ROOT = Path(__file__).resolve().parent


class SunGlareTests(unittest.TestCase):
    def test_sun_rises_east_sets_west(self):
        e, az = sun_glare.sun(6 * 60 + 30, 35.0)            # 06:30 summer time, 21 June
        self.assertTrue(-5 < e < 15, e)
        self.assertTrue(50 < az < 80, az)
        e, az = sun_glare.sun(20 * 60, 35.0)
        self.assertTrue(-2 < e < 15, e)
        self.assertTrue(280 < az < 310, az)

    def test_glare_only_low_and_ahead(self):
        e, az = sun_glare.sun(20 * 60, 35.0)
        self.assertGreater(sun_glare.glare(20 * 60, 35.0, az), 0.25)           # driving into the sunset
        self.assertEqual(sun_glare.glare(20 * 60, 35.0, (az + 180) % 360), 0.0)   # sun behind
        self.assertEqual(sun_glare.glare(13 * 60, 35.0, 180.0), 0.0)            # noon: high
        self.assertEqual(sun_glare.glare(None, 35.0, 0.0), 0.0)

    def test_side(self):
        _, az = sun_glare.sun(20 * 60, 35.0)
        self.assertEqual(sun_glare.side(20 * 60, 35.0, (az - 20) % 360), "right")
        self.assertEqual(sun_glare.side(20 * 60, 35.0, (az + 20) % 360), "left")

    def test_core_presses_only_these_controls(self):
        src = core_source()
        self.assertIn('const char* CABCTL_NAMES[] = {"cabinlight", "winlshadeup", "winlshadedwn", "winrshadeup", "winrshadedwn"};', src)
        for n in ("cabinlight", "winlshadedwn", "winrshadedwn"):
            self.assertIn(f'g_vin->Virt_AddButton(g_vdev, "{n}"', src)

    def test_cab_light_only_ours_goes_off(self):
        from companion import cab_door, probe_dashboard
        sent = []

        class S(dict):
            def get(self, k, d=None): return dict.get(self, k, d)

        class App(cab_door.CabDoorMixin if hasattr(cab_door, "CabDoorMixin") else object):
            settings = S()
            def _log(self, m): pass
            def _cab_dark(self): return True
        orig = probe_dashboard.send_command
        probe_dashboard.send_command = lambda c: sent.append(c) or True
        try:
            a = App()
            cab_door_cls = type(a)
            cab_door_cls._cab_light_auto(a, False)               # never turned on by us: nothing
            cab_door_cls._cab_light_auto(a, True)
            cab_door_cls._cab_light_auto(a, True)                # already ours: no second toggle
            cab_door_cls._cab_light_auto(a, False)
        finally:
            probe_dashboard.send_command = orig
        self.assertEqual(sent, ["CABCTL cabinlight", "CABCTL cabinlight"])


if __name__ == "__main__":
    unittest.main()
