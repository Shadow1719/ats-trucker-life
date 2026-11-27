"""Radar freshness, coverage, point sampling and game-hour shading; no network."""
import io
import json
import unittest
from PIL import Image

from companion.game_weather import from_live, ControlConfig, WeatherController, Probe
from companion.radar_weather import META, PALETTE, RadarWeather, ats_latlon, game_night, latest_frame, tile_point, current_sample


def png(pixel):
    image = Image.new("RGBA", (256, 256), pixel)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


class RadarTests(unittest.TestCase):
    def service(self, covered=True, rain=True):
        self.now = 1_000_000
        self.calls = []
        def fetch(url):
            self.calls.append(url)
            if url == META:
                return json.dumps({"host": "https://tilecache.rainviewer.com", "radar": {"past": [
                    {"time": self.now-600, "path": f"/v2/radar/{self.now-600}"},
                    {"time": self.now-60, "path": "/v2/radar/fa1a6d28ee97"}]}}).encode()
            if url == PALETTE:
                return b"dBZ,bw,original,Universal Blue\n20,#343434ff,#58ff42ff,#00a3e0ff\n"
            if "/coverage/" in url:
                return png((0, 0, 0, 0 if covered else 255))
            return png((0, 163, 224, 255) if rain else (0, 0, 0, 0))
        return RadarWeather(fetch)

    def test_latest_frame_not_first_or_future(self):
        service = self.service()
        service.refresh(self.now)
        self.assertEqual(service.frame["time"], self.now-60)
        before = len(self.calls)
        service.refresh(self.now+30)
        self.assertEqual(len(self.calls), before)

    def test_rain_uses_direct_intensity_and_never_infers_lightning(self):
        service = self.service()
        result = service.read([39, -96], "Truck", self.now)
        self.assertEqual(result["dbz"], 20)
        target = from_live(result)
        self.assertEqual(target.mode, "bad")
        self.assertEqual(target.rain, .2)                          # 0.67:  light
        self.assertEqual(target.thunder, 0)

    def test_no_coverage_is_unknown_not_clear(self):
        service = self.service(covered=False)
        self.assertIsNone(service.read([39, -96], "Truck", self.now))
        self.assertEqual(service.status, "no_coverage")

    def test_transparent_echo_with_coverage_means_no_echo(self):
        service = self.service(rain=False)
        self.assertEqual(service.read([39, -96], "Truck", self.now)["game"], "nice")

    def test_same_frame_and_tile_are_cached_when_truck_moves(self):
        service = self.service()
        service.read([39, -96], "Truck", self.now)
        before = len(self.calls)
        service.read([39.001, -96.001], "Truck", self.now+5)
        self.assertEqual(len(self.calls), before)

    def test_unknown_colour_does_not_become_clear(self):
        service = self.service()
        service._colours = {(255, 0, 0, 255): 40}
        self.assertIsNone(service.read([39, -96], "Truck", self.now))

    def test_stale_or_failed_data_does_not_become_clear(self):
        service = self.service()
        service.read([39, -96], "Truck", self.now)
        service.fetch = lambda _: (_ for _ in ()).throw(OSError("offline"))
        self.assertIsNone(service.read([39, -96], "Truck", self.now+2000))

    def test_metadata_cannot_redirect_requests_to_arbitrary_hosts(self):
        with self.assertRaises(ValueError):
            latest_frame({"host": "http://127.0.0.1", "radar": {}}, 1_000_000)

    def test_unknown_position_does_not_snap_to_city(self):
        service = self.service()
        self.assertIsNone(service.read(None, "Kansas City", self.now))
        self.assertEqual(service.status, "position_unknown")
        self.assertIsNone(ats_latlon(None))

    def test_sample_is_rejected_after_teleport_or_age_limit(self):
        sample = {"at": 100, "sample_ll": [39, -96]}
        self.assertIs(current_sample(sample, [39.01, -96.01], 105), sample)
        self.assertIsNone(current_sample(sample, [41, -98], 105))
        self.assertIsNone(current_sample(sample, [39, -96], 121))

    def test_lost_data_releases_control_instead_of_sending_clear(self):
        service = self.service()
        clock = [1000.0]
        controller = WeatherController(ControlConfig(apply=True, apply_live=True), clock=lambda: clock[0])
        controller.set_source("live")
        probe = Probe(True, None, 10, {"ready": True, "proto": 1, "caps": ["mode", "rain", "thunder"]})
        first = controller.tick(from_live(service.read([39, -96], "Truck", self.now)), probe)
        self.assertTrue(first[0].startswith("WEATHER "))
        controller.holding = True
        self.assertEqual(controller.tick(None, probe), [])                  # 0.65.3: a gap keeps the last weather
        clock[0] += 601
        released = controller.tick(None, probe)                              # 10 min without data: let go
        self.assertTrue(released[0].startswith("WEATHER_RELEASE "))

    def test_projection_origin_and_invalid_coordinates(self):
        ll = ats_latlon([0, 10, 0])
        self.assertAlmostEqual(ll[0], 39)
        self.assertAlmostEqual(ll[1], -96)
        self.assertIsNone(ats_latlon([float("nan"), 0, 0]))
        with self.assertRaises(ValueError):
            tile_point([90, 0])
        # Independently checked against proj4 used by truckermudgeon maps.
        for pos, expected in [([10000, 0, -5000], [39.86753953480783, -93.68521163463232]),
                              ([-50000, 0, 20000], [34.91291228548501, -106.83031705875786])]:
            for actual, want in zip(ats_latlon(pos), expected):
                self.assertAlmostEqual(actual, want, places=7)

    def test_game_night_uses_game_clock_and_wraps_days(self):
        self.assertFalse(game_night(None))
        self.assertTrue(game_night(21*60))
        self.assertTrue(game_night(1440+5*60))
        self.assertFalse(game_night(6*60))
        self.assertFalse(game_night(19*60+59))

    def test_satellite_uses_published_times_and_is_not_polled_each_tick(self):
        # 0.74.25.36: each satellite's own small answer (GIBS DescribeDomains, one EUMETView layer)
        domains = (b"<Domains xmlns:ows='http://www.opengis.net/ows/1.1'><DimensionDomain><ows:Identifier>time"
                   b"</ows:Identifier><Domain>2026-10-15/2026-10-15T03:30:00Z/PT10M,2026-10-15T03:50:00Z/"
                   b"2026-10-15T07:00:00Z/PT10M</Domain></DimensionDomain></Domains>")
        eum = (b'<WMS_Capabilities xmlns="http://www.opengis.net/wms"><Capability><Layer><Layer><Name>ir105_hrfi</Name>'
               b'<Dimension name="time" default="2026-10-15T06:50:00Z" units="ISO8601">x</Dimension></Layer></Layer>'
               b'</Capability></WMS_Capabilities>')
        calls = []
        service = RadarWeather(lambda url: calls.append(url) or (eum if "eumetsat" in url else domains))
        service.refresh_clouds(1000)
        service.refresh_clouds(1005)
        self.assertEqual(len(calls), 4)                        # GOES-East, GOES-West, Himawari, Meteosat - once
        # one step before the newest: GIBS lists a time while its tiles are still being made
        self.assertEqual(service.cloud_times["GOES-East"], "2026-10-15T06:50:00Z")
        self.assertEqual(service.cloud_times["Himawari"], "2026-10-15T06:50:00Z")
        self.assertEqual(service.cloud_times["Meteosat"], "2026-10-15T06:00:00Z")   # the hourly image
        self.assertEqual(service.cloud_times["Meteosat_layer"], "mtg_fd:ir105_hrfi")
        self.assertTrue(all(len(u) < 300 for u in calls))     # never the whole catalogue

    def test_a_satellite_that_fails_keeps_its_last_time_and_meteosat_falls_back(self):
        domains = b"<Domains><DimensionDomain><Domain>2026-10-15T00:00:00Z/2026-10-15T08:00:00Z/PT10M</Domain></DimensionDomain></Domains>"
        eum = b'<WMS_Capabilities><Capability><Layer><Dimension name="time" default="2026-10-15T07:45:00Z"/></Layer></Capability></WMS_Capabilities>'

        def fetch(url):
            if "Himawari" in url or "mtg_fd" in url:
                raise OSError("down")
            return eum if "eumetsat" in url else domains
        service = RadarWeather(fetch)
        service.cloud_times = {"Himawari": "2026-10-15T05:00:00Z"}
        service.refresh_clouds(1000)
        self.assertEqual(service.cloud_times["Himawari"], "2026-10-15T05:00:00Z")
        self.assertEqual(service.cloud_times["Meteosat_layer"], "msg_fes:ir108")
        self.assertEqual(service.cloud_times["GOES-West"], "2026-10-15T07:50:00Z")
        self.assertEqual(service.cloud_times["Meteosat"], "2026-10-15T07:00:00Z")

    def test_no_goes_no_cloud_layer(self):
        service = RadarWeather(lambda url: (_ for _ in ()).throw(OSError("offline")))
        service.refresh_clouds(1000)
        self.assertEqual(service.cloud_times, {})


if __name__ == "__main__":
    unittest.main()


class BearingTests(unittest.TestCase):
    def test_heading_to_compass(self):
        from companion.radar_weather import ats_bearing, ats_north
        pos = [0.0, 0.0, 0.0]
        n = ats_north(pos)
        self.assertLess(abs(n), 15)                                 # game north is about north
        self.assertAlmostEqual(ats_bearing(pos, 0.0), n % 360, places=5)
        self.assertAlmostEqual(ats_bearing(pos, 0.25), (n - 90) % 360, places=5)   # 0.25 = west
        self.assertAlmostEqual(ats_bearing(pos, 0.75), (n + 90) % 360, places=5)   # east
        self.assertIsNone(ats_bearing(None, 0.1))
        self.assertIsNone(ats_bearing(pos, None))

