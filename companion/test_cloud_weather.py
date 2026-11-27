import json
import unittest

from companion.cloud_weather import CloudWeather
from companion.game_weather import ControlConfig, Probe, WeatherController, from_live, parse_line


class CloudTests(unittest.TestCase):
    def service(self, cover=90, observed=1000):
        self.calls = []
        self.value = {"cloud_cover": cover, "time": observed}
        def fetch(url):
            self.calls.append(url)
            return json.dumps({"current": self.value}).encode()
        return CloudWeather(fetch)

    def test_model_cover_is_cached_and_uses_truck_coordinates(self):
        service = self.service()
        self.assertTrue(service.read([39, -96], 1000)["overcast"])
        self.assertIn("39.0000,-96.0000", self.calls[0])                  # 0.74.25.26: MET Norway at the truck
        service.read([39, -96], 1100)
        self.assertEqual(len(self.calls), 1)

    def test_hysteresis_requires_80_to_enter_and_below_60_to_leave(self):
        service = self.service(79)
        self.assertFalse(service.read([39, -96], 1000)["overcast"])
        for now, cover, expected in [(1300, 80, True), (1600, 65, True), (1900, 59, False)]:
            self.value.update(cloud_cover=cover, time=now)
            self.assertEqual(service.read([39, -96], now)["overcast"], expected)

    def test_unknown_location_and_distant_cached_point_are_not_used(self):
        service = self.service()
        self.assertIsNone(service.read(None, 1000))
        service.read([39, -96], 1000)
        self.assertIsNone(service.read([42, -96], 1010))
        self.assertEqual(len(self.calls), 1)
        self.value["time"] = 1060
        self.assertIsNotNone(service.read([42, -96], 1060))
        self.assertEqual(len(self.calls), 2)

    def test_invalid_and_old_model_values_are_unknown(self):
        for cover, observed in [(None, 1000), (float('nan'), 1000), (101, 1000), (True, 1000),
                                (90, -1000), (90, 1400)]:
            self.assertIsNone(self.service(cover, observed).read([39, -96], 1000))

    def test_failure_keeps_only_fresh_nearby_data(self):
        service = self.service()
        service.read([39, -96], 1000)
        service.fetch = lambda _: (_ for _ in ()).throw(OSError("offline"))
        self.assertIsNotNone(service.read([39, -96], 1300))
        self.assertIsNone(service.read([39, -96], 2300))

    def test_dry_overcast_uses_existing_protocol_and_rain_has_priority(self):
        reading = {"source": "radar", "radar_intensity": 0, "game": "nice",
                   "cloud": {"overcast": True, "cover": 90}}
        target = from_live(reading)
        self.assertEqual((target.mode, target.rain, target.thunder), ("bad", 0, 0))
        reading.update(radar_intensity=.5, game="bad")
        self.assertEqual(from_live(reading).rain, .5)
        reading.update(radar_intensity=0, game="nice", cloud={"overcast": False, "cover": 20})
        self.assertEqual(from_live(reading).mode, "nice")

    def test_dry_sky_never_degrades_to_uncontrolled_precipitation(self):
        target = from_live({"source": "radar", "radar_intensity": 0,
                            "cloud": {"overcast": True}, "game": "bad"})
        for rain, thunder, caps in [(False, True, ['mode','rain','thunder']),
                                    (True, False, ['mode','rain','thunder']),
                                    (True, True, ['mode','rain'])]:
            ctl = WeatherController(ControlConfig(apply=True, apply_live=True, rain=rain, thunder=thunder))
            ctl.set_source('live')
            probe = Probe(True, None, 10, {"ready": True, "proto": 1, "caps": caps})
            self.assertEqual(ctl.tick(target, probe), [])
            self.assertEqual(ctl.reason, 'dry_sky_requires_rain_thunder')
        ctl = WeatherController(ControlConfig(apply=True, apply_live=True))
        ctl.set_source('live')
        probe = Probe(True, None, 10, {"ready": True, "proto": 1, "caps": ['mode','rain','thunder']})
        _, command, error = parse_line(ctl.tick(target, probe)[0])
        self.assertIsNone(error)
        self.assertEqual((command['mode'],command['rain'],command['thunder']), ('bad',0,0))
