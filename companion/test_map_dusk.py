"""2026-11-05: the map's day and night follow the sun in game - light by day, the dark map fading in through the dusk."""
import unittest
from unittest import mock

from companion import radar_weather as rw


class MapDuskTests(unittest.TestCase):
    def test_day_dusk_night_dawn(self):
        lat = 37.0
        self.assertEqual(rw.map_dusk(14 * 60, lat), 0.0)                  # afternoon
        self.assertEqual(rw.map_dusk(20 * 60, lat), 0.0)                  # summer evening, the sun still up
        self.assertEqual(rw.map_dusk(20 * 60 + 40, lat), 1.0)             # after sunset (the window fades in seconds)
        self.assertEqual(rw.map_dusk(23 * 60, lat), 1.0)
        self.assertEqual(rw.map_dusk(3 * 60, lat), 1.0)
        self.assertEqual(rw.map_dusk(8 * 60, lat), 0.0)

    def test_it_only_grows_through_the_evening(self):
        vals = [rw.map_dusk(m, 37.0) for m in range(19 * 60, 22 * 60, 5)]
        self.assertEqual(vals, sorted(vals))

    def test_the_north_has_a_shorter_summer_night(self):
        def dark_minutes(lat):
            return sum(1 for m in range(0, 1440, 5) if rw.map_dusk(m, lat) >= 0.5) * 5
        self.assertLess(dark_minutes(60.0), dark_minutes(32.0))            # Alaska vs Texas, on the game's 21 June

    def test_winter_date_from_the_daylight_mod_is_darker_earlier(self):
        evening = 18 * 60 + 30
        self.assertEqual(rw.map_dusk(evening, 40.0, rw.GAME_DAY), 0.0)      # 21 June: still day at 18:30
        self.assertGreater(rw.map_dusk(evening, 40.0, 355), 0.9)            # 21 December: night

    def test_no_position_falls_back_to_fixed_hours(self):
        self.assertEqual(rw.map_dusk(21 * 60, None), 1.0)
        self.assertEqual(rw.map_dusk(12 * 60, None), 0.0)
        self.assertEqual(rw.map_dusk(None, 40.0), 0.0)


if __name__ == "__main__":
    unittest.main()
