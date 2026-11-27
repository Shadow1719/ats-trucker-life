import unittest

from companion.temp_profile import TempProfile, curve


class TempProfileTests(unittest.TestCase):
    def test_curve_low_at_6_high_at_15(self):
        self.assertAlmostEqual(curve(-2, 14, 6), -2)
        self.assertAlmostEqual(curve(-2, 14, 15), 14)
        self.assertTrue(-2 < curve(-2, 14, 23) < 14)

    def test_profile_on_the_game_clock(self):
        calls = []

        def fetch(lat, lon):
            calls.append((lat, lon))
            return {"daily": {"temperature_2m_min": [-2.0], "temperature_2m_max": [14.0]}}
        p = TempProfile(fetch=fetch)
        self.assertIsNone(p.value(900))
        self.assertTrue(p.due((46.8, -100.8), now=0))
        self.assertTrue(p.refresh((46.8, -100.8), now=0))
        self.assertAlmostEqual(p.value(15 * 60), 14.0)               # Bismarck, 15:00 in the game: the day's high
        self.assertAlmostEqual(p.value(6 * 60 + 1440), -2.0, 1)      # 06:00 the next game day: the low
        self.assertFalse(p.due((46.9, -100.8), now=60))              # 11 km, a minute later: no new fetch
        self.assertTrue(p.due((47.9, -100.8), now=60))               # 120 km: a new one
        self.assertTrue(p.due((46.8, -100.8), now=4000))             # an hour: a new one

    def test_offline_keeps_the_last_profile(self):
        p = TempProfile(fetch=lambda la, lo: {"daily": {"temperature_2m_min": [5], "temperature_2m_max": [20]}})
        p.refresh((40, -100), now=0)

        def boom(la, lo):
            raise OSError("offline")
        p._fetch = boom
        self.assertTrue(p.refresh((40, -100), now=5000))
        self.assertAlmostEqual(p.value(900), 20.0)


if __name__ == "__main__":
    unittest.main()
