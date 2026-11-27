"""0.73.98: the calendar page's month (calendar_view.py): recorded past, estimated future, never mixed."""
import unittest
from datetime import date

from companion.calendar_view import AHEAD_DAYS, expected_market, market_level, month_view
from companion.ledger import Entry
from companion.weather import WeatherModel


class CalendarViewTests(unittest.TestCase):
    def setUp(self):
        self.entries = [Entry("a", "job_pay", 284000, 23 * 1440 + 16 * 60 + 40, "2026-10-23", note="Phoenix -> Albuquerque"),
                        Entry("b", "fuel", 42000, 23 * 1440 + 9 * 60, "2026-10-23"),
                        Entry("c", "fines", 12000, 23 * 1440 + 11 * 60, "2026-10-23", note="Roadside inspection")]

    def test_past_is_recorded_future_is_estimated(self):
        v = month_view(2026, 10, date(2026, 10, 26), self.entries)
        self.assertEqual(len(v["days"]), 42)
        self.assertEqual(v["days"][0]["date"], "2026-09-28")                 # Monday first
        d = {x["date"]: x for x in v["days"]}
        r = d["2026-10-23"]
        self.assertEqual((r["state"], r["jobs"], r["earned"], r["spent"], r["net"]), ("recorded", 1, 284000, 54000, 230000))
        self.assertEqual([e["time"] for e in r["entries"]], ["09:00", "11:00", "16:40"])
        self.assertNotIn("market", r)                                        # no estimate on a recorded day
        self.assertEqual((d["2026-10-22"]["state"], d["2026-10-22"]["n"]), ("recorded", 0))   # nothing recorded, not "zero"
        self.assertEqual(d["2026-10-26"]["state"], "today")
        f = d["2026-10-31"]
        self.assertEqual(f["state"], "estimate")
        self.assertTrue(f["weekend"])
        self.assertIn(f["market"]["level"], ("dead", "slow"))                 # a Saturday: the weekend pattern
        self.assertNotIn("entries", f)                                       # no facts on a future day

    def test_far_future_has_no_estimate(self):
        v = month_view(2027, 2, date(2026, 10, 26), [])
        self.assertTrue(all(x["state"] == "far" for x in v["days"] if (date.fromisoformat(x["date"]) - date(2026, 10, 26)).days > AHEAD_DAYS))

    def test_market_projection_and_today_rolled(self):
        self.assertEqual(market_level(1.0), "normal")
        self.assertEqual(expected_market(2)[0], "normal")                    # a Wednesday
        self.assertEqual(expected_market(6)[0], "dead")                      # Sunday: 45 % of the day
        v = month_view(2026, 10, date(2026, 10, 26), [], market_today="Mon good")
        today = next(x for x in v["days"] if x["state"] == "today")
        self.assertEqual((today["market"]["level"], today["market"]["rolled"]), ("good", True))

    def test_climate_normal_for_the_region(self):
        cl = WeatherModel().climate
        zone = cl.zone_for("arizona", "phoenix")
        v = month_view(2026, 10, date(2026, 10, 26), [], cl, zone)
        f = next(x for x in v["days"] if x["state"] == "estimate")
        self.assertEqual(f["wx"]["kind"], "climate")
        self.assertGreater(f["wx"]["high_c"], f["wx"]["low_c"])
        self.assertTrue(v["station"])

    def test_events_and_unknown_today(self):
        v = month_view(2026, 7, None, [])
        self.assertTrue(all(x["state"] == "unknown" for x in v["days"]))
        july4 = next(x for x in v["days"] if x["date"] == "2026-07-04")
        self.assertTrue(july4["events"])


class DayLogTests(unittest.TestCase):
    def test_notes_by_day_dedup_and_shown(self):
        import tempfile
        from pathlib import Path

        from companion.calendar_log import CalendarLog
        p = Path(tempfile.mkdtemp()) / "calendar" / "prof.jsonl"
        log = CalendarLog(p)
        self.assertTrue(log.add("2026-10-23", 23 * 1440 + 5 * 60 + 55, "pretrip", "Pre-trip done", "good"))
        self.assertFalse(log.add("2026-10-23", 23 * 1440 + 5 * 60 + 58, "pretrip", "Pre-trip done", "good"))   # repeat
        self.assertTrue(log.add("2026-10-23", 23 * 1440 + 11 * 60 + 10, "road", "Roadside inspection", "warn"))
        again = CalendarLog(p)                                               # kept on disk
        self.assertEqual([e["text"] for e in again.on("2026-10-23")], ["Pre-trip done", "Roadside inspection"])
        v = month_view(2026, 10, date(2026, 10, 26), [], notes=again)
        d = next(x for x in v["days"] if x["date"] == "2026-10-23")
        self.assertEqual([(x["time"], x["kind"]) for x in d["log"]], [("05:55", "pretrip"), ("11:10", "road")])
        f = next(x for x in v["days"] if x["date"] == "2026-10-30")
        self.assertNotIn("log", f)                                           # nothing noted ahead of time


if __name__ == "__main__":
    unittest.main()


class OutlookTests(unittest.TestCase):
    """0.74.10: the weather card - the next game days, the current hour, the chart series."""

    def test_outlook_days_and_fallback(self):
        import datetime as _dt
        from companion import calendar_view as cv
        t = _dt.date(2026, 10, 27)
        o = cv.outlook(t, lambda d: {"kind": "forecast", "high_c": 5} if d == t else None)
        self.assertEqual(len(o), cv.OUTLOOK_DAYS)
        self.assertTrue(o[0]["today"] and o[0]["wx"]["kind"] == "forecast")
        self.assertIsNone(o[1]["wx"])                        # no forecast, no climate: nothing made up
        self.assertEqual(cv.outlook(None), [])

    def test_series_and_now(self):
        from companion import wx_forecast as wf
        hours = [{"t": 1000 + k * 3600, "code": 61, "temp": k, "pprob": 50, "mm": 0.1, "wind": 10, "gust": 20,
                  "dir": 0, "hum": 90} for k in range(5)]
        ser = wf.series(hours, game_now=600, real_now=1000, rate=19, step=360, n=32)
        self.assertTrue(0 < len(ser) < 32)                   # stops past the last forecast hour
        self.assertEqual(ser[1]["gt"], 960)
        n = wf.now(hours, 1000)
        self.assertEqual((n["hum"], n["sky"]), (90, "rain"))
        self.assertIsNone(wf.now(hours, 10 ** 9))
