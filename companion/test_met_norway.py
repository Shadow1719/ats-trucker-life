"""0.74.25.26: the live weather from MET Norway (met_norway.py) and the measured US wind (nws_wind.py)."""
import json
import unittest

from companion import met_norway as mn
from companion.nws_wind import NwsWind, observed

T0 = 1793433600.0                       # 2026-10-31T08:00:00Z


def iso(t):
    import time
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def doc(gust=None, hours=3):
    ts = []
    for k in range(hours):
        inst = {"air_temperature": 10.0 + k, "wind_speed": 5.0, "wind_from_direction": 270.0,
                "cloud_area_fraction": 80.0, "relative_humidity": 70.0, "dew_point_temperature": 5.0}
        if gust is not None:
            inst["wind_speed_of_gust"] = gust
        ts.append({"time": iso(T0 + 3600 * k), "data": {"instant": {"details": inst},
                   "next_1_hours": {"summary": {"symbol_code": ["rain", "heavyrainandthunder", "clearsky_day"][k % 3]},
                                    "details": {"precipitation_amount": [1.2, 8.0, 0.0][k % 3]}}}})
    ts.append({"time": iso(T0 + 3600 * hours), "data": {"instant": {"details": {"air_temperature": 3.0}},
               "next_6_hours": {"summary": {"symbol_code": "snowshowers_night"}, "details": {"precipitation_amount": 6.0}}}})
    return {"properties": {"timeseries": ts}}


class Fake:
    def __init__(self, body, status=200, headers=None):
        self.body, self.status, self.headers, self.calls = body, status, headers or {}, []

    def __call__(self, url, headers):
        self.calls.append((url, headers))
        return self.status, json.dumps(self.body) if self.body is not None else "", self.headers


class SymbolTests(unittest.TestCase):
    def test_symbols_become_the_apps_wmo_codes(self):
        self.assertEqual(mn.wmo("clearsky_day"), 0)
        self.assertEqual(mn.wmo("partlycloudy_night"), 2)
        self.assertEqual(mn.wmo("heavyrain"), 65)
        self.assertEqual(mn.wmo("lightssleetshowersandthunder"), 95)      # MET's own typo: still a thunderstorm
        self.assertEqual(mn.wmo("snowshowers_polartwilight"), 85)
        self.assertIsNone(mn.wmo("unknown"))
        from companion.live_weather import WMO
        self.assertTrue(set(mn.SYMBOL_WMO.values()) <= set(WMO))           # every code has its words


class ClientTests(unittest.TestCase):
    def test_current_in_open_meteos_shape(self):
        m = mn.MetNorway(fetch=Fake(doc(gust=9.0)))
        c = m.current(39.7392, -104.9903, now=T0 + 600)
        self.assertEqual(c["weather_code"], 63)
        self.assertEqual(c["precipitation"], 1.2)                          # mm in the hour
        self.assertEqual(c["wind_speed_10m"], 18.0)                        # 5 m/s = 18 km/h
        self.assertEqual(c["wind_gusts_10m"], 32.4)                        # measured gust kept
        self.assertEqual(c["time"], T0 + 600)                              # the current hour = now

    def test_no_gust_outside_the_nordics_is_estimated(self):
        c = mn.MetNorway(fetch=Fake(doc())).current(39.7, -105.0, now=T0)
        self.assertEqual(c["wind_gusts_10m"], round(5.0 * mn.GUST_FACTOR * 3.6, 1))

    def test_hourly_then_six_hourly_and_the_days_range(self):
        m = mn.MetNorway(fetch=Fake(doc()))
        h = m.hourly(39.7, -105.0, now=T0)
        self.assertEqual(h["weather_code"], [63, 95, 0, 85])
        self.assertEqual(h["precipitation"][-1], 6.0)                      # the 6-hour step's total
        self.assertIsNone(h["precipitation_probability"][0])               # not given outside the Nordics
        self.assertEqual(m.daily_range(39.7, -105.0, now=T0), (3.0, 12.0))

    def test_kept_until_it_expires_then_asked_politely(self):
        from email.utils import formatdate
        f = Fake(doc(), headers={"Expires": formatdate(T0 + 1800, usegmt=True), "Last-Modified": formatdate(T0 - 300, usegmt=True)})
        m = mn.MetNorway(fetch=f)
        m.current(39.73921, -104.99039, now=T0)
        m.current(39.73921, -104.99039, now=T0 + 900)                      # before Expires: no new request
        self.assertEqual(len(f.calls), 1)
        url, headers = f.calls[0]
        self.assertIn("lat=39.7392&lon=-104.9904", url)                    # at most 4 decimals (their terms)
        self.assertIn("github.com", headers["User-Agent"])                 # the app identified, with a contact
        f.status, f.body = 304, None
        # not modified: the rows kept (at 10:40 the 11:00 hour is the current one)
        self.assertEqual(m.current(39.73921, -104.99039, now=T0 + 2400)["weather_code"], 95)
        self.assertEqual(len(f.calls), 2)
        self.assertEqual(f.calls[-1][1]["If-Modified-Since"], formatdate(T0 - 300, usegmt=True))

    def test_a_refusal_or_offline_keeps_the_last_answer(self):
        f = Fake(doc())
        m = mn.MetNorway(fetch=f)
        m.current(39.7, -105.0, now=T0)
        f.status = 429
        self.assertIsNotNone(m.current(39.7, -105.0, now=T0 + 4000))
        self.assertIsNone(mn.MetNorway(fetch=Fake(None, status=403)).current(1.0, 2.0, now=T0))


class NwsTests(unittest.TestCase):
    def obs(self, gust, at):
        return {"properties": {"windSpeed": {"value": 20.0}, "windGust": {"value": gust},
                               "windDirection": {"value": 300}, "timestamp": iso(at) + "+00:00", "stationId": "KCYS"}}

    def test_a_missing_gust_is_the_wind_itself_and_old_ones_are_refused(self):
        self.assertEqual(observed(self.obs(41.0, T0), T0 + 60)["gust"], 41.0)
        self.assertEqual(observed(self.obs(None, T0), T0 + 60)["gust"], 20.0)
        self.assertIsNone(observed(self.obs(41.0, T0), T0 + 3 * 3600))

    def test_points_stations_latest_and_none_outside_the_us(self):
        pages = {"https://api.weather.gov/points/41.1400,-104.8200": {"properties": {"observationStations": "S"}},
                 "S": {"features": [{"properties": {"stationIdentifier": "KCYS"}}]},
                 "https://api.weather.gov/stations/KCYS/observations/latest": self.obs(35.0, T0)}

        def fetch(url):
            if url not in pages:
                raise OSError("404")
            return pages[url]
        n = NwsWind(fetch=fetch)
        self.assertEqual(n.at(41.14, -104.82, now=T0 + 60)["station"], "KCYS")
        self.assertIsNone(n.at(43.65, -79.38, now=T0 + 60))               # Toronto: no NWS station


if __name__ == "__main__":
    unittest.main()
