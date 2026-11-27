"""0.56: the Climate weather model ( data)."""
import json
import unittest
from datetime import date, timedelta

from companion import weather
from companion.weather import Climate, WeatherModel, I

CLIMATE = Climate()


def days(start: date, n: int):
    return (start + timedelta(days=k) for k in range(n))


class ZoneTests(unittest.TestCase):
    def test_states_and_provinces(self):
        c = CLIMATE
        self.assertEqual(len(c.zones), 142)
        self.assertEqual(c.zone_for("arkansas"), "AR_state")
        self.assertEqual(c.zone_for("california"), "CA_central_valley")              # the main zone
        self.assertEqual(c.zone_for("california", "Los Angeles"), "CA_south_coast")
        self.assertEqual(c.zone_for("california", "Fresno"), "CA_central_valley")    # the station's own city
        self.assertEqual(c.zone_for("texas", "El Paso"), "TX_west")
        self.assertEqual(c.zone_for("wyoming", "Rock Springs"), "WY_south_high_plains")
        self.assertEqual(c.zone_for("britcolumb", "Kamloops"), "BC_south_interior")
        self.assertEqual(c.zone_for("kquebec"), "QC_southwest")                       # map-mod tokens
        self.assertIsNone(c.zone_for("mexico"))
        self.assertIsNone(c.zone_for(None))

    def test_req020_keys_are_state_qualified(self):
        c = Climate()
        n = c.load_city_zones({"US/OR/Portland": "OR_willamette", "US/ME/Portland": "ME_coast",
                               "CA/BC/Vancouver": "BC_south_coast", "US/WA/Vancouver": "WA_west",
                               "US/TX/Nowhere": "CA_desert", "Portland": "OR_willamette", "US/CA/X": "nope"})
        self.assertEqual(n, 4)                                    # wrong state / bad key / unknown zone ignored
        self.assertEqual(c.zone_for("oregon", "Portland"), "OR_willamette")
        self.assertEqual(c.zone_for("maine", "Portland"), "ME_coast")
        self.assertEqual(c.zone_for("britcolumb", "Vancouver"), "BC_south_coast")
        self.assertEqual(c.zone_for("washington", "Vancouver"), "WA_west")

    def test_every_main_zone_and_city_zone_exists(self):
        from companion.weather import CITY_ZONE, MAIN_ZONE
        for z in list(MAIN_ZONE.values()) + list(CITY_ZONE.values()):
            self.assertIn(z, CLIMATE.zones, z)


class TruthTests(unittest.TestCase):
    def test_same_seed_same_weather_other_seed_other_weather(self):
        a, b, c = WeatherModel(CLIMATE, "p1"), WeatherModel(CLIMATE, "p1"), WeatherModel(CLIMATE, "p2")
        d0 = date(2026, 10, 1)
        sa = [a.day("WA_west", d).sky for d in days(d0, 60)]
        self.assertEqual(sa, [b.day("WA_west", d).sky for d in reversed(list(days(d0, 60)))][::-1])  # order-free
        self.assertNotEqual(sa, [c.day("WA_west", d).sky for d in days(d0, 60)])

    def test_asked_twice_never_changes(self):
        m = WeatherModel(CLIMATE, "x")
        d = date(2026, 11, 20)
        first = m.day("OR_willamette", d)
        for k in range(1, 40):
            m.day("OR_willamette", d + timedelta(days=k))
            m.day("OR_willamette", d - timedelta(days=k))
        self.assertEqual(m.day("OR_willamette", d), first)
        again = WeatherModel(CLIMATE, "x")
        again.load(m.to_dict())
        self.assertEqual(again.day("OR_willamette", d), first)

    def _stats(self, zone, month, years=30, seed="stat"):
        m = WeatherModel(CLIMATE, seed)
        n = wet = snow = storm = fog = 0
        spells, run = [], 0
        for y in range(2000, 2000 + years):
            d = date(y, month, 1)
            while d.month == month:
                day = m.day(zone, d)
                n += 1
                wet += day.wet
                snow += day.sky == "snow"
                storm += day.sky == "storm"
                fog += day.fog
                if day.wet:
                    run += 1
                elif run:
                    spells.append(run)
                    run = 0
                d += timedelta(days=1)
        return n, wet / n * 100, snow / n * 100, storm / n * 100, fog / n * 100, sum(spells) / max(1, len(spells))

    def test_thirty_years_match_the_normals(self):
        for zone, month in (("WA_west", 1), ("AZ_low_desert", 6), ("FL_south", 7), ("MN_south", 1), ("TX_north", 5)):
            row = CLIMATE.month(zone, month)
            n, wet, snow, storm, fog, spell = self._stats(zone, month)
            self.assertAlmostEqual(wet, row[I["wet"]], delta=4.0, msg=f"{zone} {month} wet")
            self.assertAlmostEqual(fog, row[I["fog"]], delta=4.0, msg=f"{zone} {month} fog")
            p, rho = row[I["wet"]] / 100, row[I["rho"]]
            if p > 0.1:                                    # mean wet spell = 1 / ((1-rho)(1-p))
                self.assertAlmostEqual(spell, 1 / ((1 - rho) * (1 - p)), delta=0.6, msg=f"{zone} {month} spell")

    def test_winter_snow_summer_storms_desert_dry(self):
        _, wet, snow, _, _, _ = self._stats("MN_south", 1, years=20)
        self.assertGreater(snow, 0.6 * wet)                   # a Minnesota January wet day is mostly snow
        _, _, snow, storm, _, _ = self._stats("FL_south", 7, years=20)
        self.assertEqual(snow, 0)
        self.assertGreater(storm, 15)                         # Miami July: storms
        _, wet, _, _, _, _ = self._stats("AZ_low_desert", 6, years=20)
        self.assertLess(wet, 5)

    def test_storm_and_fog_hours(self):
        m = WeatherModel(CLIMATE, "hours")
        storms, fogs = [], []
        for d in days(date(2010, 7, 1), 2000):
            if d.month not in (7, 8, 9):
                continue
            for e in m.day("AZ_southeast", d).events:      # monsoon afternoons
                if e.kind == "storm":
                    storms.append(e.start)
        for d in days(date(2010, 11, 1), 1500):
            for e in m.day("CA_central_valley", d).events:
                if e.kind == "fog":
                    fogs.append(e.start)
        self.assertGreater(len(storms), 30)
        self.assertGreater(sum(13 <= h < 20 for h in storms) / len(storms), 0.6)
        self.assertGreater(sum(h < 8 for h in fogs) / len(fogs), 0.7)

    def test_temperatures_follow_the_month_and_the_clock(self):
        m = WeatherModel(CLIMATE, "temp")
        highs = [m.day("TX_north", d).high_c for d in days(date(2001, 7, 1), 31)]
        row = CLIMATE.month("TX_north", 7)
        self.assertAlmostEqual(sum(highs) / len(highs), row[I["high_c"]], delta=2.5)
        d = date(2001, 7, 10)
        self.assertLess(m.at("TX_north", d, 6)["temp_c"], m.at("TX_north", d, 15)["temp_c"])
        day = m.day("TX_north", d)
        self.assertAlmostEqual(m.at("TX_north", d, 15)["temp_c"], day.high_c, delta=0.2)

    def test_now_and_what_is_coming(self):
        m = WeatherModel(CLIMATE, "now")
        d = date(2005, 1, 1)
        found = None
        for k in range(200):
            day = m.day("WA_west", d + timedelta(days=k))
            rain = [e for e in day.events if e.kind in ("rain", "storm", "snow") and e.start >= 2]
            if rain:
                found = (day.day, rain[0])
                break
        self.assertIsNotNone(found)
        when, ev = found
        before = m.at("WA_west", when, ev.start - 1)
        during = m.at("WA_west", when, (ev.start + ev.end) / 2)
        self.assertTrue(during["bad"])
        self.assertGreater(during["intensity"], 0)
        self.assertIn((when, ev), m.ahead("WA_west", when, ev.start - 1, hours=2))   # the CB can announce it ...
        if not before["bad"]:
            self.assertEqual(before["intensity"], 0)
        self.assertEqual(m.ahead("WA_west", when, ev.start + 0.01, hours=0.5), [])   # ... and nothing invented


class ForecastTests(unittest.TestCase):
    def test_right_most_of_the_time_less_far_out(self):
        m = WeatherModel(CLIMATE, "fc")
        hits = {1: [0, 0], 3: [0, 0], 6: [0, 0]}
        temp_err = {1: [], 6: []}
        for d in days(date(2003, 1, 1), 1500):
            fc = m.forecast("NY_southeast", d, 7)
            for lead in hits:
                truth = m.day("NY_southeast", d + timedelta(days=lead))
                hits[lead][0] += fc[lead]["icon"] == truth.sky
                hits[lead][1] += 1
                if lead in temp_err:
                    temp_err[lead].append(abs(fc[lead]["high_c"] - truth.high_c))
        rate = {k: v[0] / v[1] for k, v in hits.items()}
        self.assertGreater(rate[1], 0.92)
        self.assertGreater(rate[1], rate[6])
        self.assertGreater(rate[6], 0.65)
        self.assertLess(sum(temp_err[1]) / len(temp_err[1]), sum(temp_err[6]) / len(temp_err[6]))

    def test_forecast_changes_by_issue_day_truth_does_not(self):
        m = WeatherModel(CLIMATE, "fc2")
        target = date(2004, 3, 10)
        cards = [m.forecast("CO_east_plains", target - timedelta(days=k), 7)[k] for k in range(1, 7)]
        self.assertEqual(len({c["day"] for c in cards}), 1)
        self.assertEqual(m.forecast("CO_east_plains", date(2004, 3, 4), 7),
                         m.forecast("CO_east_plains", date(2004, 3, 4), 7))       # stable within the day
        truth = m.day("CO_east_plains", target)
        self.assertEqual(m.day("CO_east_plains", target), truth)
        for c in m.forecast("CO_east_plains", target, 3):
            self.assertTrue(0 <= c["pop"] <= 100)
            self.assertIn(c["icon"], ("clear", "partly", "cloudy", "rain", "storm", "snow"))


class ShippedCityZonesTests(unittest.TestCase):
    def test_req020_file_loads_whole(self):
        """: every key is taken; only spelling twins (Sault Ste Marie / Sault-Ste-Marie) merge, same zone."""
        mapping = json.loads((weather.DATA / "city_zones.json").read_text(encoding="utf-8"))
        c = weather.Climate()
        self.assertEqual(len(mapping), 1013)
        self.assertEqual(len(c.city_zone_state), 1011)
        for key, zone in mapping.items():
            country, state, city = key.split("/", 2)
            self.assertEqual(c.city_zone_state[(country, state, weather._norm_city(city))], zone, key)
        self.assertEqual(c.zone_for("oregon", "Portland"), "OR_willamette")
        self.assertEqual(c.zone_for("maine", "Portland"), "ME_coast")


if __name__ == "__main__":
    unittest.main()


class HourlyPatternTests(unittest.TestCase):
    """0.73.15: the day's weather laid over its hours by region and month."""

    @classmethod
    def setUpClass(cls):
        from companion.weather import WeatherModel
        cls.m = WeatherModel(seed="hourly-test")

    def days(self, zone, months, years=(2025, 2026, 2027)):
        from datetime import date, timedelta
        for y in years:
            d = date(y, 1, 1)
            while d.year == y:
                if d.month in months:
                    yield d, self.m.day(zone, d)
                d += timedelta(days=1)

    def test_no_winter_thunder_on_the_plains_and_summer_storms_at_night(self):
        winter = sum(e.kind == "storm" for _, day in self.days("KS_east", (12, 1, 2)) for e in day.events)
        self.assertLessEqual(winter, 2)
        starts = [e.start % 24 for _, day in self.days("KS_east", (6, 7, 8)) for e in day.events if e.kind == "storm"]
        self.assertGreater(len(starts), 20)
        self.assertGreater(sum(h >= 20 or h < 4 for h in starts) / len(starts), 0.35)    # plains: night storms

    def test_tule_fog_in_winter_mornings(self):
        fog = [e for _, day in self.days("CA_central_valley", (12, 1)) for e in day.events if e.kind == "fog"]
        self.assertGreater(len(fog), 20)
        self.assertGreater(sum(e.start % 24 < 9 for e in fog) / len(fog), 0.7)

    def test_lightning_only_in_a_storm(self):
        for d, day in self.days("FL_central", (7,), years=(2026,)):
            for h in range(0, 24, 2):
                a = self.m.at("FL_central", d, h)
                self.assertEqual(a["thunder"], a["falling"] == "storm")
