"""0.73.37: the mods' cab objects found by themselves; only new / changed mods are read again."""
import tempfile
import unittest
import zipfile
from pathlib import Path

from companion import mod_scan
from companion.accessories import tags_for, with_auto


def sii(cls, unit, name):
    return f'SiiNunit\n{{\n{cls} : {unit} {{\n name: "{name}"\n price: 10\n}}\n}}\n'


class ModScanTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.data = self.root / "data"
        self.mod = self.root / "cb_mod.zip"
        with zipfile.ZipFile(self.mod, "w") as z:
            base = "def/vehicle/truck/kenworth.w900/accessory"
            z.writestr(f"{base}/toyhang/cbradio.sisl_tr.sii", sii("accessory_addon_int_data", "cbradio.w900.toyhang", "CB Radio"))
            z.writestr(f"{base}/toystand/cupnescafe.sii", sii("accessory_addon_int_data", "cupnescafe.w900.toystand", "Mug - Nescafé"))
            z.writestr(f"{base}/toytable/set1.sii", sii("accessory_addon_int_data", "set1.w900.toytable", "Table"))
            z.writestr(f"{base}/cabdefl/aero.sii", sii("accessory_addon_data", "aero.w900.cabdefl", "@@aero@@"))

    def test_found_reported_once_then_only_what_changed(self):
        r = mod_scan.scan(self.data, {"cb_mod.zip": self.mod})
        self.assertTrue(r["first"])
        self.assertEqual(r["found"], {"cb_mod.zip": {"cb": 1, "coffee": 1}})
        self.assertEqual(r["unknown"], {"cb_mod.zip": ["toytable/set1 (Table)"]})     # not the deflector
        again = mod_scan.scan(self.data, {"cb_mod.zip": self.mod})
        self.assertEqual((again["new"], again["changed"], again["first"]), ([], [], False))
        gone = mod_scan.scan(self.data, {})
        self.assertEqual(gone["gone"], ["cb_mod.zip"])

    def test_the_cab_sees_the_scanned_items(self):
        mod_scan.scan(self.data, {"cb_mod.zip": self.mod})
        mapping = with_auto({"coffee": ["coffee_cup"]}, self.data)
        self.assertEqual(tags_for(["toyhang/cbradio.sisl_tr", "toystand/cupnescafe"], mapping), {"cb", "coffee"})
        self.assertIn("coffee_cup", mapping["coffee"])

    def test_the_road_pack_against_the_active_map_mods(self):
        import json as _json
        with zipfile.ZipFile(self.root / "c2c.scs", "w") as z:
            z.writestr("map/usa/sec+0000+0000.base", b"x")
        paths = {"cb_mod.zip": self.mod, "c2c.scs": self.root / "c2c.scs"}
        mod_scan.scan(self.data, paths)
        (self.data / "road_surface.json").write_text(_json.dumps({"cells": {}, "mods": ["c2c.scs"]}))
        self.assertIsNone(mod_scan.map_check(self.data, {"c2c", "cb_mod"}))
        self.assertEqual(mod_scan.map_check(self.data, {"cb_mod"}), {"missing": [], "extra": ["c2c.scs"]})
        (self.data / "road_surface.json").write_text(_json.dumps({"cells": {}, "mods": []}))
        self.assertEqual(mod_scan.map_check(self.data, {"c2c"}), {"missing": ["c2c.scs"], "extra": []})

    def test_words(self):
        self.assertEqual(mod_scan.tag_of("Samsung Galaxy SII", "galaxys2"), None)
        self.assertEqual(mod_scan.tag_of("Midland ALAN-80 Radio", "midland"), "cb")
        self.assertEqual(mod_scan.tag_of("Water Bottles", "su6"), "water")
        self.assertEqual(mod_scan.tag_of("@@scs_coffee_mug@@", "cup"), "coffee")
        self.assertEqual(mod_scan.tag_of("Catalog", "catalog"), None)


if __name__ == "__main__":
    unittest.main()
