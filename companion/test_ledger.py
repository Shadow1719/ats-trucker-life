"""0.53: ledger per profile, driver record, calendar dates and holidays."""
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

from companion import game_calendar as gc
from companion.ledger import Entry, Ledger


class CalendarTests(unittest.TestCase):
    def test_dates_follow_game_days_and_weekday(self):
        made = int(datetime(2026, 9, 10, 23, 53).timestamp())        # a Thursday
        d0 = gc.date_for(made, 30)
        self.assertEqual(d0, date(2026, 9, 7))                          # the Monday of that week: game day 0 is Monday
        self.assertEqual(gc.date_for(made, 5 * 1440 + 10).weekday(), 5)   # game Saturday = calendar Saturday
        self.assertIsNone(gc.date_for(None, 10))

    def test_holidays_and_cvsa(self):
        h = gc.holidays(2026)
        self.assertEqual(h[date(2026, 11, 26)], "Thanksgiving")
        self.assertEqual(h[date(2026, 5, 25)], "Memorial Day")
        self.assertIn("Independence Day", gc.describe(date(2026, 7, 4)))
        self.assertTrue(any("Roadcheck" in x for x in gc.events_on(gc.cvsa_weeks(2026)[0][0])))


class LedgerTests(unittest.TestCase):
    def test_entries_totals_record_and_file(self):
        folder = Path(tempfile.mkdtemp())
        lg = Ledger("ABC", "the maintainer", created=int(datetime(2026, 9, 10).timestamp()))
        self.assertTrue(lg.add(Entry("fine:1", "fines", 25000, 1500)))
        self.assertFalse(lg.add(Entry("fine:1", "fines", 25000, 1500)))           # same id: once
        lg.add(Entry("pay:1", "job_pay", 300000, 3000))
        n = lg.import_store({"t1": {"category": "food", "amount_cents": 900, "game_time": 100, "status": "applied"},
                             "t2": {"category": "shower", "amount_cents": 1500, "status": "loyalty", "loyalty_cents": 1500},
                             "t3": {"category": "misc", "amount_cents": 99999, "status": "missed"}})
        self.assertEqual(n, 2)                                                      # food + the shower the card paid
        t = Ledger.totals(lg.entries)
        # 0.74.23.26 (an audit): the shower the card paid is a saving, not income
        self.assertEqual((t["spent"], t["earned"], t["saved"]), (25900, 300000, 1500))
        self.assertEqual(lg.entries[0].day, "2026-09-08")
        ev = lg.add_record("CRASH", "crash", "2026-09-08", "Dallas", "texas", 25000, "fine:1")
        self.assertEqual(ev.offence, "Crash with another vehicle")
        self.assertIsNone(lg.add_record("CRASH", "crash", "2026-09-08", "Dallas", "texas", 25000, "fine:1"))
        self.assertEqual(lg.eligibility(date(2026, 9, 9)), "ELIGIBLE")
        lg.save(folder)
        again = Ledger.load(folder, "ABC")
        self.assertEqual((len(again.entries), len(again.record), again.created), (4, 1, lg.created))
        self.assertIn("job_pay,income,3000.00", again.csv_text())


class TripTests(unittest.TestCase):
    def test_a_trip_counts_only_its_own_time(self):
        from companion.ledger import Entry, Ledger
        lg = Ledger("p")
        lg.add(Entry("old", "food", 900, 50))                 # before the job: not this trip
        lg.add(Entry("f", "fuel", 40000, 120))
        lg.add(Entry("t", "toll", 1500, 200))
        lg.add(Entry("pay", "job_pay", 210000, 300))
        rec = lg.trip(100, 300, "A -> B", km=500)
        self.assertEqual((rec["earned"], rec["spent"], rec["net"]), (210000, 41500, 168500))
        self.assertEqual(rec["costs"], {"fuel": 40000, "toll": 1500})
        self.assertAlmostEqual(rec["per_mile"], round(1685 / 310.7, 2), places=2)
        self.assertEqual(len(lg.trips), 1)


if __name__ == "__main__":
    unittest.main()
