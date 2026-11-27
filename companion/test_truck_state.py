import tempfile
import unittest
from pathlib import Path

from companion import truck_state as ts
from companion.save_editor_functional.parser import SaveEditorError

SAMPLE = (
    "SiiNunit\r\n{\r\n"
    " economy : economy.1 {\r\n"
    "  company_check_hash: 123456\r\n"
    " }\r\n"
    " player : player.1 {\r\n"
    "  assigned_truck: vehicle.truck1\r\n"
    "  current_job: null\r\n"
    "  current_bus_job: null\r\n"
    " }\r\n"
    " vehicle : vehicle.truck1 {\r\n"
    "  fuel_relative: 0.8737\r\n"
    "  engine_wear: 0.0123\r\n"
    "  transmission_wear: 0.02\r\n"
    "  cabin_wear: 0.0\r\n"
    "  chassis_wear: 0.0\r\n"
    "  wheels_wear: 6\r\n"
    "  wheels_wear[0]: 0.5\r\n"
    "  wheels_wear[1]: 0.4\r\n"
    "  engine_wear_unfixable: 0.1\r\n"
    " }\r\n"
    "}\r\n"
)


def _save(text=SAMPLE):
    d = Path(tempfile.mkdtemp())
    p = d / "game.sii"
    p.write_bytes(text.encode("utf-8"))
    return p


class DebugCardTests(unittest.TestCase):
    """0.74.1: Settings > Debug > TRUCK FUEL / WEAR runs truck_state on the newest save."""

    def test_read_fuel_repair_damage(self):
        from types import SimpleNamespace
        from unittest import mock

        from companion import probe_dashboard
        from companion.actions_debug import DebugActionsMixin as SettingsMixin   # 0.74.26: _dtruck moved there
        p = _save()
        app = SimpleNamespace(settings={"dtruck_fuel": 10, "dtruck_damage": 50}, logs=[],
                              api=SimpleNamespace(_saves=lambda: [{"save": str(p)}]))
        app.t = lambda k, **kw: f"{k} {kw}"
        app._log = app.logs.append
        with mock.patch.dict(probe_dashboard.state, {"connected": False}):
            run = lambda a: SettingsMixin._dtruck(app, a)
            self.assertIn("fuel 87 %", run("dtruck_read"))
            self.assertIn("dtruck_done", run("dtruck_fuel"))
            self.assertIn("fuel 10 %", run("dtruck_read"))
            run("dtruck_damage")
            self.assertIn("worst wear 50 %", run("dtruck_read"))
            run("dtruck_repair")
            self.assertIn("worst wear 0 %", run("dtruck_read"))


class ReadTests(unittest.TestCase):
    def test_reads_fuel_and_fixable_wear_only(self):
        v = ts.read_truck(_save())["values"]
        self.assertEqual(v["fuel_relative"], "0.8737")
        self.assertIn("engine_wear", v)
        self.assertIn("wheels_wear[0]", v)
        self.assertNotIn("wheels_wear", v)              # the array COUNT (int) is not a wear value
        self.assertNotIn("engine_wear_unfixable", v)    # unfixable is never touched


class WriteTests(unittest.TestCase):
    def test_fuel_low_and_full(self):
        p = _save()
        ts.set_fuel(p, ts.FUEL_LOW)
        self.assertEqual(ts.read_truck(p)["values"]["fuel_relative"], "0.08")
        ts.set_fuel(p, 1.0)
        self.assertEqual(ts.read_truck(p)["values"]["fuel_relative"], "1")

    def test_repair_zeros_fixable_wear_only(self):
        p = _save()
        res = ts.repair(p)
        v = ts.read_truck(p)["values"]
        self.assertTrue(all(v[k] == "0.0" for k in v if k != "fuel_relative"))
        self.assertEqual(v["fuel_relative"], "0.8737")  # fuel untouched
        self.assertTrue(Path(res["backup"]).is_file())
        # unfixable wear is still in the file, unchanged
        self.assertIn("engine_wear_unfixable: 0.1", p.read_text(encoding="utf-8"))

    def test_damage_sets_fixable_wear(self):
        p = _save()
        ts.damage(p, 0.6)
        v = ts.read_truck(p)["values"]
        self.assertEqual(v["engine_wear"], "0.6")
        self.assertEqual(v["wheels_wear[0]"], "0.6")
        self.assertIn("engine_wear_unfixable: 0.1", p.read_text(encoding="utf-8"))

    def test_company_check_hash_dropped_on_write(self):
        p = _save()
        ts.set_fuel(p, 0.5)
        self.assertNotIn("company_check_hash", p.read_text(encoding="utf-8"))

    def test_active_delivery_refused(self):
        p = _save(SAMPLE.replace("current_job: null", "current_job: delivery.5"))
        with self.assertRaises(SaveEditorError):
            ts.repair(p)

    def test_no_assigned_truck_refused(self):
        p = _save(SAMPLE.replace("assigned_truck: vehicle.truck1", "assigned_truck: null"))
        with self.assertRaises(SaveEditorError):
            ts.set_fuel(p, 0.5)


if __name__ == "__main__":
    unittest.main()
