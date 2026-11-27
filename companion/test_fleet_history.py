"""Fleet: the kept history (7/30/90 game days) and the alerts the vanilla menu hides (fleet_history.py)."""
import tempfile
import unittest
from pathlib import Path

from companion.fleet_history import FleetHistory, alerts, enrich


def row(day, rev=1000, wage=300, dist=1609):
    return {"day": day, "revenue": rev, "wage": wage, "maintenance": 50, "fuel": 150, "distance_km": dist,
            "cargo": None, "from": None, "to": None}


def snap(days, gt_day=20, truck="CA1", wear=5.0, quit=0):
    return {"game_time": gt_day * 1440 + 600, "quit_warned": quit,
            "drivers": [{"id": "driver.1", "name": "Marek A.", "player": False, "truck": truck, "days": days, "log": {}},
                        {"id": "driver.2", "name": "Player", "player": True, "truck": None, "days": [], "log": {}}],
            "trucks": [{"plate": "CA1", "wear": {"engine": wear, "chassis": 1.0}, "days": []}]}


class FleetHistoryTests(unittest.TestCase):
    def setUp(self):
        self.h = FleetHistory(Path(tempfile.mkdtemp()) / "p.json")

    def test_rows_after_today_are_not_in_the_window(self):
        #  P21: an older save loaded (today 9) must not count the rows of day 10 in "the last 7 days"
        self.h.merge(snap([row(8), row(10)]))
        t = self.h.totals("driver", "driver.1", 9, 7)
        self.assertEqual(t["revenue"], 1000)

    def test_merge_dedupes_and_keeps_more_than_the_save(self):
        self.assertEqual(self.h.merge(snap([row(15), row(16)])), 2)
        self.assertEqual(self.h.merge(snap([row(16), row(17)])), 1)        # 16 already kept, the save forgot 15
        self.h.save()
        again = FleetHistory(self.h.path)
        t = again.totals("driver", "driver.1", 20, 7)
        self.assertEqual((t["revenue"], t["active_days"], t["profit"]), (3000, 3, 1500))
        self.assertEqual(again.totals("driver", "driver.1", 20, 30)["covered"], 6)   # days 15..20 known

    def test_alerts(self):
        s = enrich(snap([row(12)], gt_day=20, truck=None, quit=1), self.h)
        texts = [a["text"] for a in s["alerts"]]
        self.assertEqual(s["alerts"][0]["level"], "bad")
        self.assertTrue(any("no truck" in t for t in texts))
        self.assertTrue(any("about to quit" in t for t in texts))
        self.assertFalse(any(a["who"] == "Player" for a in s["alerts"]))   # the player is never nagged

    def test_worn_idle_and_losing(self):
        self.h.merge(snap([row(14, rev=100, wage=400), row(15, rev=100, wage=400), row(16, rev=100, wage=400)]))
        s = enrich(snap([], gt_day=20, wear=45.0), self.h)
        texts = " ".join(a["text"] for a in s["alerts"])
        self.assertIn("worn truck", texts)
        self.assertIn("no work logged for 4", texts)
        self.assertIn("lost $", texts)
        self.assertEqual(alerts({"drivers": [], "trucks": []}, 0), [])
