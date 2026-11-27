"""0.73.16: the live + climate fusion - its acceptance cases."""
import unittest

from companion.weather_fusion import Fusion, Inputs, rain_rate, rate_class

NOW = 1_800_000_000.0


def radar(dbz, frac=1.0, age=300, core=None, covered=True):
    return {"covered": covered, "frame_time": NOW - age, "dbz": dbz, "wet_fraction": frac, "core_dbz": core}


def om(code=3, rate=0.0, temp=15.0, dew=10.0, cape=0.0, cloud=80.0, age=600):
    return {"time": NOW - age, "code": code, "rate": rate, "temp": temp, "dew": dew, "cape": cape, "cloud": cloud}


def run(f, seconds, **kw):
    st = None
    for k in range(int(seconds)):
        st = f.tick(Inputs(now=NOW + k, dt_active=1.0, **kw))
    return st


class FusionTests(unittest.TestCase):
    def test_marshall_palmer(self):
        self.assertAlmostEqual(rain_rate(30), 2.734, places=2)
        self.assertAlmostEqual(rain_rate(40), 11.53, places=1)
        self.assertEqual(rate_class(3.0), "moderate")
        self.assertEqual(rate_class(2.7, "light"), "light")          # inside the +15 % band: stays

    def test_1_moderate_rain_no_lightning(self):
        st = run(Fusion(), 90, radar=radar(30), om=om(63, 2.5), t_game=12, thunder_prior=0.2, game_month=7)
        self.assertTrue(st.wet)
        self.assertEqual((st.kind, st.cls), ("rain", "moderate"))
        self.assertFalse(st.thunder)

    def test_2_heavy_echo_and_cape_in_a_quiet_month_is_rain_only(self):
        st = run(Fusion(), 120, radar=radar(45, core=48), om=om(65, 20, cape=900), t_game=12,
                 thunder_prior=0.002, thunder_none=True, game_month=11, real_month=11)
        self.assertEqual(st.cls, "heavy")
        self.assertFalse(st.thunder)

    def test_3_real_july_storm_in_a_game_january_keeps_the_rain_not_the_lightning(self):
        st = run(Fusion(), 150, radar=radar(48), om=om(95, 30, temp=31, dew=22, cape=2500), t_game=-3,
                 thunder_prior=0.0, game_month=1, real_month=7)
        self.assertTrue(st.wet)
        self.assertFalse(st.thunder)
        self.assertIn("THUNDER_SEASON_SUPPRESSED", st.reasons)
        self.assertEqual(st.kind, "snow")                            # the game's -3 C decides the type

    def test_summer_storm_flashes(self):
        st = run(Fusion(), 60, radar=radar(48), om=om(95, 30, temp=30, dew=20, cape=2000), t_game=28,
                 thunder_prior=0.2, game_month=7, real_month=7)
        self.assertTrue(st.thunder)

    def test_4_model_drizzle_without_echo_and_no_invented_drizzle(self):
        st = run(Fusion(), 40, radar=radar(None, frac=0.0), om=om(53, 0.2), t_game=10)
        self.assertEqual(st.kind, "drizzle")
        st = run(Fusion(), 40, radar=radar(8, frac=1.0), om=om(1, 0.0), t_game=10)
        self.assertFalse(st.wet)

    def test_5_no_coverage_is_not_dry(self):
        f = Fusion()
        st = run(f, 5, radar=radar(None, covered=None), om=None, t_game=10,
                 climate={"falling": "rain", "level": "moderate"})
        self.assertTrue(st.wet)                                      # straight to the climate, never "dry"
        self.assertEqual(st.source, "CLIMATE_FALLBACK")

    def test_7_dry_real_air_vetoes_the_model_fog(self):
        st = run(Fusion(), 90, radar=radar(None, frac=0.0), om=om(45, 0.0, dew=-8), t_game=6,
                 climate={"fog": True, "fog_level": "dense"})
        self.assertEqual(st.fog, "")
        self.assertIn("FOG_DRY_VETO", st.reasons)
        st = run(Fusion(), 10, radar=radar(None, frac=0.0), om=om(1, 0.0, dew=5.5), t_game=6,
                 climate={"fog": True, "fog_level": "dense"})
        self.assertEqual(st.fog, "dense")                           # moist air: the game-dawn fog stays

    def test_9_distance_escape(self):
        f = Fusion()
        run(f, 20, radar=radar(30), om=om(63, 2.5), t_game=12)
        self.assertTrue(f.wet)
        seen = []
        for k in range(12):
            seen += f.tick(Inputs(now=NOW + 20 + k, dt_active=1.0, radar=radar(None, frac=0.0), om=om(3, 0.0),
                                  t_game=12, moved_km=0.5)).reasons
        self.assertFalse(f.wet)                                      # 6 km dry, before the 60 s minimum
        self.assertIn("DISTANCE_ESCAPE", seen)

    def test_wet_spell_has_a_minimum_without_driving(self):
        f = Fusion()
        run(f, 20, radar=radar(30), om=om(63, 2.5), t_game=12)
        run(f, 35, radar=radar(None, frac=0.0), om=om(3, 0.0), t_game=12)
        self.assertTrue(f.wet)                                       # 55 s: still inside the 60 s minimum

    def test_10_stale_radar_falls_back_after_the_hold(self):
        f = Fusion()
        run(f, 20, radar=radar(30), om=None, t_game=12)
        st = run(f, 130, radar=radar(30, age=50 * 60), om=None, t_game=12, climate={})
        self.assertEqual(st.source, "CLIMATE_FALLBACK")
        self.assertFalse(f.wet)

    def test_14_freezing_surface_is_a_mix_never_freezing_rain(self):
        st = run(Fusion(), 30, radar=radar(25), om=om(66, 1.0, temp=0, dew=-1), t_game=1.0)
        self.assertEqual(st.kind, "mix")


if __name__ == "__main__":
    unittest.main()
