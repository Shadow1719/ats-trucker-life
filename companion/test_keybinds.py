"""0.54: probe keys read from / written to SPF's settings.json, labels, conflicts, keysym mapping."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from companion import keybinds as kb
from companion.keys_ui import spf_key


class KeybindTests(unittest.TestCase):
    def test_read_write_keeps_the_rest(self):
        p = Path(tempfile.mkdtemp()) / "config" / "settings.json"
        p.parent.mkdir()
        p.write_text(json.dumps({"logging": {"level": "info"}, "keybinds": {"SPFProbe.CB": {"report_police": {
            "bindings": [{"type": "keyboard", "key": "KEY_4", "consume": "always"}, {"type": "gamepad", "key": "BTN_A"}]}}}}))
        keys = kb.read(p)
        self.assertEqual(keys[("CB", "report_police")], "KEY_4")
        self.assertEqual(keys[("Scale", "weigh")], "KEY_BACKSLASH")              # not in the file: the default (0.73.34)
        keys[("CB", "report_police")] = "KEY_F5"
        kb.write(p, keys)
        d = json.loads(p.read_text())
        self.assertEqual(d["logging"], {"level": "info"})
        binds = d["keybinds"]["TruckerLifeCore.CB"]["report_police"]["bindings"]   # 0.74.24: the old group renamed
        self.assertEqual((binds[0]["key"], binds[0]["consume"], binds[1]["key"]), ("KEY_F5", "manual", "BTN_A"))
        self.assertEqual(kb.read(p)[("Phone", "next")], "KEY_PERIOD")      # 0.63.5 default
        self.assertIn("TruckerLifeCore.Phone", d["keybinds"])
        self.assertNotIn("SPFProbe.CB", d["keybinds"])

    def test_a_deleted_key_stays_deleted(self):
        # 0.74.20 (the maintainer: a delete button - no key for that function, it is used from the ring)
        p = Path(tempfile.mkdtemp()) / "settings.json"
        keys = kb.read(p)
        keys[("CB", "report_police")] = ""
        keys[("CB", "report_accident")] = ""
        kb.write(p, keys)
        again = kb.read(p)
        self.assertEqual(again[("CB", "report_police")], "")              # not back to the default
        self.assertEqual(kb.conflicts(again), set())                         # two empty keys are no clash
        self.assertEqual(kb.label(""), "-")

    def test_labels_conflicts_keysyms(self):
        self.assertEqual([kb.label(k) for k in ("KEY_HYPHEN", "KEY_EQUAL", "KEY_NUMPAD4", "KEY_F5", "KEY_7")],
                         ["-", "=", "Num 4", "F5", "7"])
        self.assertEqual(kb.conflicts({1: "KEY_4", 2: "KEY_4", 3: "KEY_5"}), {"KEY_4"})
        ev = lambda s: SimpleNamespace(keysym=s)   # noqa: E731
        self.assertEqual([spf_key(ev(s)) for s in ("3", "q", "minus", "equal", "KP_4", "F12", "Shift_L")],
                         ["KEY_3", "KEY_Q", "KEY_HYPHEN", "KEY_EQUAL", "KEY_NUMPAD4", "KEY_F12", None])


if __name__ == "__main__":
    unittest.main()
