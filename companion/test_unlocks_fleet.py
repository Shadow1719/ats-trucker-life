import tempfile
import unittest
from pathlib import Path

from companion.fleet import read_fleet
from companion.save_editor_functional.parser import SaveEditorError
from companion.save_fields import unlock_preview, write_unlocks

E = "\r\n"
SAVE = E.join([
    "SiiNunit", "{",
    "economy : _nameless.1 {", " bank: _nameless.2", " player: _nameless.3",
    " companies: 2", " companies[0]: company.volatile.gld_frm.great_falls", " companies[1]: company.volatile.sg_whs.or21",
    " garages: 2", " garages[0]: garage.helena", " garages[1]: garage.fresno",
    " visited_cities: 1", " visited_cities[0]: helena",
    " visited_cities_count: 1", " visited_cities_count[0]: 3",
    " unlocked_dealers: 0", " unlocked_recruitments: 0",
    " company_check_hash: 12345", "}",
    "bank : _nameless.2 {", " money_account: 1000", "}",
    "player : _nameless.3 {", " current_job: null", " trucks: 1", " trucks[0]: _nameless.4",
    " trailers: 0", " drivers: 1", " drivers[0]: driver.1", "}",
    "vehicle : _nameless.4 {", " accessories: 1", " accessories[0]: _nameless.5", " odometer: 1234",
    ' license_plate: "<color value=FF000000>AB123|montana"', "}",
    "vehicle_accessory : _nameless.5 {", ' data_path: "/def/vehicle/truck/mack.anthem/data.sii"', "}",
    "driver_player : driver.1 {", " profit_log: null", "}",
    "garage : garage.helena {", " status: 0", "}", "garage : garage.fresno {", " status: 6", "}",
    "}", ""])


class UnlockTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.game = Path(self.td.name) / "game.sii"
        self.game.write_bytes(SAVE.encode())

    def tearDown(self):
        self.td.cleanup()

    def test_preview_uses_only_cities_of_this_world(self):
        p = unlock_preview(self.game)
        self.assertEqual(p["visited_cities"]["new"], ["fresno", "great_falls", "or21"])
        self.assertEqual(p["unlocked_dealers"]["new"], ["fresno", "great_falls", "helena"])  # or21 has no dealer

    def test_write_keeps_counts_parallel_backs_up_and_drops_hash(self):
        r = write_unlocks(self.game, ("visited_cities", "unlocked_dealers"))
        self.assertEqual(r["after"], {"visited_cities": 4, "unlocked_dealers": 3})
        text = self.game.read_bytes().decode("utf-8")
        self.assertIn(" visited_cities_count: 4\r\n visited_cities_count[0]: 3\r\n", text)   # old count kept
        self.assertIn(" unlocked_dealers[1]: great_falls\r\n", text)
        self.assertNotIn("company_check_hash", text)
        self.assertTrue(Path(r["backup"]).is_file())
        self.assertEqual(unlock_preview(self.game)["visited_cities"]["new"], [])

    def test_refused_during_a_delivery(self):
        busy = SAVE.replace(" current_job: null", " current_job: _nameless.9").replace(
            "garage : garage.helena", "player_job : _nameless.9 {" + E + " cargo: cargo.x" + E + "}" + E + "garage : garage.helena")
        self.game.write_bytes(busy.encode())
        with self.assertRaises(SaveEditorError):
            write_unlocks(self.game, ("visited_cities",))


class FleetTests(unittest.TestCase):
    def test_reads_model_plate_odometer(self):
        with tempfile.TemporaryDirectory() as td:
            g = Path(td) / "game.sii"
            g.write_bytes(SAVE.encode())
            r = read_fleet(g)
            self.assertEqual(r["vehicles"], [{"role": "own truck", "id": "_nameless.4", "kind": "vehicle",
                                              "model": "mack.anthem", "plate": "AB123 (montana)", "odometer_km": 1234}])
            self.assertEqual((r["drivers"], r["garages_owned"]), ([], 1))


if __name__ == "__main__":
    unittest.main()
