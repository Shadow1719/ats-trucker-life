import tempfile
import unittest
from pathlib import Path

from companion.save_editor_functional.parser import SaveEditorError
from companion.save_fields import read_fields, write_fields
from companion.scs_container import derive_iv, encode
from companion.cab_detect import log_truck, resolve_truck
from companion.save_editor_functional.parser import Document


def save(job="null"):
    return ("SiiNunit\r\n{\r\n economy : economy.1 {\r\n  bank: bank.1\r\n  company_check_hash: 77\r\n"
            "  experience_points: 14720\r\n  adr: 0\r\n  long_dist: 1\r\n  heavy: 0\r\n  fragile: 0\r\n  urgent: 0\r\n  mechanical: 0\r\n }\r\n"
            " bank : bank.1 {\r\n  money_account: 2868\r\n }\r\n"
            f" player : player.1 {{\r\n  current_job: {job}\r\n }}\r\n}}\r\n").encode()


class SaveFieldsTests(unittest.TestCase):
    def test_read_and_write_encrypted_save(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "game.sii"
            p.write_bytes(encode(save(), hmac=bytes(32), iv=derive_iv("x")))
            r = read_fields(p)
            self.assertEqual(r["values"]["experience_points"], 14720)
            self.assertEqual(r["format"], "encrypted")
            out = write_fields(p, {"money_account": 50000, "experience_points": 20000, "adr": 63, "heavy": 6})
            self.assertEqual(out["before"]["money_account"], 2868)
            v = read_fields(p)["values"]
            self.assertEqual((v["money_account"], v["experience_points"], v["adr"], v["heavy"]), (50000, 20000, 63, 6))
            text = p.read_bytes().decode()
            self.assertTrue(text.startswith("SiiNunit") and "company_check_hash" not in text and "\r\n" in text)
            self.assertTrue(Path(out["backup"]).is_file())

    def test_refusals(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "game.sii"
            p.write_bytes(save(job="_nameless.1"))
            with self.assertRaisesRegex(SaveEditorError, "active delivery"):
                write_fields(p, {"money_account": 1})
            p.write_bytes(save())
            for bad in ({"adr": 64}, {"heavy": 7}, {"money_account": -1}, {"nope": 1}):
                with self.assertRaises(SaveEditorError):
                    write_fields(p, bad)
            self.assertEqual(p.read_bytes(), save())


class TruckLogTests(unittest.TestCase):
    def test_components_and_csv_dedup(self):
        doc = Document.parse("SiiNunit\r\n{\r\n player : p.1 {\r\n  my_truck: v.1\r\n }\r\n vehicle : v.1 {\r\n  accessories: 4\r\n"
                             "  accessories[0]: a.0\r\n  accessories[1]: a.1\r\n  accessories[2]: a.2\r\n  accessories[3]: a.3\r\n }\r\n"
                             ' vehicle_accessory : a.0 {\r\n  data_path: "/def/vehicle/truck/volvo.vnl/data.sii"\r\n }\r\n'
                             ' vehicle_accessory : a.1 {\r\n  data_path: "/def/vehicle/truck/volvo.vnl/cabin/730.sii"\r\n }\r\n'
                             ' vehicle_accessory : a.2 {\r\n  data_path: "/def/vehicle/truck/volvo.vnl/engine/d13_435.sii"\r\n }\r\n'
                             ' vehicle_accessory : a.3 {\r\n  data_path: "/def/vehicle/truck/volvo.vnl/transmission/ultrashift.sii"\r\n }\r\n}\r\n')
        r = resolve_truck(doc)
        self.assertEqual((r["model"], r["key"], r["cab"]), ("volvo.vnl", "volvo.vnl:730", "small_sleeper"))
        self.assertEqual(r["parts"]["engine"], "d13_435")
        self.assertEqual(r["accessories"], [])
        with tempfile.TemporaryDirectory() as td:
            csv_path = Path(td) / "trucks_seen.csv"
            self.assertTrue(log_truck(csv_path, r, "vehicle.volvo.vnl"))
            self.assertFalse(log_truck(csv_path, r, "vehicle.volvo.vnl"))
            self.assertEqual(len(csv_path.read_text().strip().splitlines()), 2)


if __name__ == "__main__":
    unittest.main()
