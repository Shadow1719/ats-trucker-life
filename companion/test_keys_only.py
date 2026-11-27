"""0.74.23.29: only F, [ ], - =, I and the rings Z / X are the app's keys; the SPF bindings (ours, MotionCab's) none."""
import json
import tempfile
import unittest
from pathlib import Path

from companion import keys_only as ko


class S(dict):
    def set(self, k, v):
        self[k] = v


class KeysOnly(unittest.TestCase):
    def test_our_settings(self):
        s = S({"phone_key_toggle": "tab", "fleet_key": "g", "radial_key": "z", "inv_key": "i", "shop_key": True})
        ko.apply_settings(s)
        self.assertEqual((s["phone_key_toggle"], s["fleet_key"], s["radial_key"], s["inv_key"], s["kitchen_key"]),
                         ("tab", "", "z", "i", "f"))   # 0.74.23.30: Tab is the phone again
        self.assertIs(s["shop_key"], False)

    def test_spf_bindings_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "spfPlugins"
            for name, key in (("SPFProbe", "KEY_3"), ("MotionCab", "KEY_PAGEUP")):
                f = d / name / "config" / "settings.json"
                f.parent.mkdir(parents=True)
                f.write_text(json.dumps({"keybinds": {name + ".G": {"a": {"bindings": [{"type": "keyboard", "key": key}]}}}}))
            self.assertEqual(ko.apply_spf(d / "SPFProbe"), {"SPFProbe": 1})
            mc = json.loads((d / "MotionCab" / "config" / "settings.json").read_text())
            self.assertEqual(mc["keybinds"]["MotionCab.G"]["a"]["bindings"][0]["key"], "KEY_PAGEUP")   # SPF's menu only


if __name__ == "__main__":
    unittest.main()
