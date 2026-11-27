import unittest

from companion.reactions import Reactions


def run(r, seconds, d, t0=0.0, gt0=1000.0):
    out = []
    for i in range(seconds):
        x = dict(d)
        x["game.time"] = gt0 + i / 3
        k = r.tick(t0 + i, x)
        if k:
            out.append(k)
    return out


def hard_stop(r, ai_brakes_after, cars=40):
    """Rolling at 25 m/s, losing 8 m/s in a second, then 4 s more; ai_brakes_after = AI hard brakes seen right after."""
    base = {"world.vehicles": cars, "world.vehicles_slow": 0, "world.hard_brakes": 5}
    out = [r.tick(0.0, dict(base, **{"game.time": 1000.0, "truck.speed": 25.0})),
           r.tick(1.0, dict(base, **{"game.time": 1000.3, "truck.speed": 17.0}))]
    for i in range(2, 6):
        out.append(r.tick(float(i), dict(base, **{"game.time": 1000.0 + i / 3, "truck.speed": 10.0,
                                                  "world.hard_brakes": 5 + ai_brakes_after})))
    return [k for k in out if k]


class ReactionTests(unittest.TestCase):
    def test_own_hard_stop_alone_is_silent(self):
        # 0.73.90 (the maintainer: "I braked hard myself, alone") - nobody braked with us: nothing said
        self.assertEqual(hard_stop(Reactions(), ai_brakes_after=0), [])

    def test_hard_stop_with_a_car_braking_behind_reacts(self):
        class Always:
            def random(self):
                return 0.0
        self.assertEqual(hard_stop(Reactions(rng=Always()), ai_brakes_after=1), ["idiot"])

        class Never:
            def random(self):
                return 0.99
        self.assertEqual(hard_stop(Reactions(rng=Never()), ai_brakes_after=1), ["hard_brake"])

    def test_empty_night_once_then_cooldown(self):
        r = Reactions()
        night = {"truck.speed": 25, "world.vehicles": 1, "world.vehicles_slow": 0}
        self.assertEqual(run(r, 300, night, gt0=23 * 60), ["empty_night"])
        self.assertEqual(run(Reactions(), 300, night, gt0=14 * 60), [])          # daytime: no
        self.assertEqual(run(Reactions(), 300, dict(night, **{"world.vehicles": 8}), gt0=23 * 60), [])

    def test_jam_needs_a_fast_road_and_slow_traffic(self):
        jam = {"truck.speed": 3, "truck.navigation.speed.limit": 29, "world.vehicles": 30, "world.vehicles_slow": 20}
        self.assertEqual(run(Reactions(), 90, jam), ["heavy_traffic"])
        city = dict(jam, **{"truck.navigation.speed.limit": 13})               # slow city street: normal
        self.assertEqual(run(Reactions(), 90, city), [])

    def test_temperature_and_rain_start(self):
        self.assertEqual(run(Reactions(), 60, {"truck.speed": 20, "world.temperature": -4}), ["cold"])
        self.assertEqual(run(Reactions(), 60, {"truck.speed": 20, "world.temperature": 36}), ["hot"])
        r = Reactions()
        run(r, 5, {"truck.speed": 20, "world.rain": 0.0})
        self.assertEqual(run(r, 30, {"truck.speed": 20, "world.rain": 0.6}, t0=10), ["rain"])
        self.assertEqual(run(Reactions(), 60, {"truck.speed": 20, "world.rain": 0.6}), [])   # raining since load: no

    def test_no_world_data_no_reactions(self):
        self.assertEqual(run(Reactions(), 300, {"truck.speed": 25}, gt0=23 * 60), [])


class WeatherRemarkTests(unittest.TestCase):
    def test_time_of_day_and_temperature(self):
        r = Reactions()
        r.rng.random = lambda: 0.0                                   # always say it
        got = run(r, 200, {"truck.speed": 20, "world.temperature": 20}, gt0=7 * 60)
        self.assertEqual(got, ["weather_morning_nice"])                # once per part of the day
        r2 = Reactions(); r2.rng.random = lambda: 0.0
        self.assertEqual(run(r2, 200, {"truck.speed": 20, "world.temperature": 26}, gt0=23 * 60), ["weather_night_warm"])
        r3 = Reactions(); r3.rng.random = lambda: 0.99                # the chance said no: quiet until the next part
        self.assertEqual(run(r3, 300, {"truck.speed": 20, "world.temperature": 20}, gt0=7 * 60), [])
        self.assertEqual(run(Reactions(), 300, {"truck.speed": 20, "world.temperature": 20, "world.rain": 0.8}, gt0=7 * 60), [])

    def test_no_fair_weather_talk_in_fog_or_overcast(self):
        # 0.74.20 (the maintainer: "sun overhead, and I'm not complaining" in a dense fog)
        for extra in ({"wx.fog": True}, {"world.weather_bad": 1}):
            r = Reactions(); r.rng.random = lambda: 0.0
            self.assertEqual(run(r, 300, {"truck.speed": 20, "world.temperature": 20, **extra}, gt0=7 * 60), [])


if __name__ == "__main__":
    unittest.main()
