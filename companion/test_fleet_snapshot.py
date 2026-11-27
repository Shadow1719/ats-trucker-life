"""0.74.11 Fleet F1: the game's fleet read from a save (fleet_snapshot.py)."""
import unittest

from companion import fleet_snapshot as fs
from companion.save_editor_functional.parser import Document

SAVE = """SiiNunit
{
economy : _nameless.1 {
 bank: _nameless.2
 game_time: 18652
 experience_points: 31352
 long_dist: 2
}
bank : _nameless.2 {
 money_account: 1439
 loans: 0
}
player : _nameless.3 {
 hq_city: helena
 trucks: 1
 trucks[0]: _nameless.10
 truck_profit_logs: 1
 truck_profit_logs[0]: _nameless.30
 trailers: 0
 drivers: 2
 drivers[0]: driver.342
 drivers[1]: driver.172
}
garage : garage.helena {
 vehicles: 1
 vehicles[0]: _nameless.10
 drivers: 2
 drivers[0]: driver.342
 drivers[1]: driver.172
 trailers: 0
 status: 6
 profit_log: _nameless.31
 productivity: &3f27b31f
}
garage : garage.chicago {
 vehicles: 0
 drivers: 0
 trailers: 0
 status: 0
}
vehicle : _nameless.10 {
 license_plate: "<color value=FF131415>  PA99765|montana"
 odometer: 788
 engine_wear: &3c23d70a
 accessories: 0
}
driver_player : driver.342 {
 profit_log: _nameless.32
}
driver_ai : driver.172 {
 long_dist: 1
 fragile: 3
 state: 1
 experience_points: 2682
 training_policy: 2
 assigned_truck: _nameless.10
 profit_log: _nameless.33
}
profit_log : _nameless.33 {
 stats_data: 2
 stats_data[0]: _nameless.40
 stats_data[1]: _nameless.41
}
profit_log_entry : _nameless.40 {
 revenue: 1000
 wage: 400
 maintenance: 100
 fuel: 200
 distance: 1609
 timestamp_day: 5
}
profit_log_entry : _nameless.41 {
 revenue: 500
 wage: 300
 maintenance: 0
 fuel: 100
 distance: 0
 timestamp_day: 6
}
}
"""


class FleetSnapshotTests(unittest.TestCase):
    def snap(self):
        return fs.snapshot(Document.parse(SAVE), fs.names_from_locale('name[172]: "+Lien H."\nname[15]: "Carl S."'))

    def test_roster_as_the_vanilla_menu(self):
        s = self.snap()
        self.assertEqual((s["money"], s["hq"], s["game_time"]), (1439, "Helena", 18652))
        self.assertEqual([g["city"] for g in s["garages"]], ["Helena"])            # not-owned garages left out
        self.assertAlmostEqual(s["garages"][0]["productivity"], 0.655, places=3)
        you, lien = s["drivers"]
        self.assertTrue(you["player"])
        self.assertEqual(you["xp"], 31352)
        self.assertEqual((lien["name"], lien["female"], lien["garage"]), ("Lien H.", True, "Helena"))
        self.assertEqual(lien["truck"], "PA99765 (Montana)")
        self.assertEqual((lien["skills"]["fragile"], lien["policy"]), (3, "long_dist"))

    def test_the_games_log_and_totals(self):
        lien = self.snap()["drivers"][1]
        t = lien["log"]
        self.assertEqual((t["revenue"], t["wage"], t["profit"], t["days"]), (1500, 700, 400, 2))
        self.assertEqual(t["per_mile"], 0.4)                                         # $400 over 1,609 km = 1,000 mi
        self.assertEqual(t["per_day"], 200)
        self.assertEqual(len(lien["days"]), 2)

    def test_num(self):
        self.assertAlmostEqual(fs.num("&3f800000"), 1.0)
        self.assertEqual(fs.num("12"), 12)
        self.assertIsNone(fs.num("nil"))
