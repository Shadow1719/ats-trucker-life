"""0.74.23.18: every mod's settings in one place (mods_settings.py) and the Mods menu (mods_menu.py)."""
import json
import tempfile
import unittest
from pathlib import Path

from companion import mods_menu as mm
from companion import mods_settings as ms

MG = """; MODGuard - settings, re-read while the game runs.

[control]
; the smoke: 1 = on, 0 = off
smoke = 1
; how strong the real smoke is
smoke_real_gain_pct = 250

smoke_model = real
"""
# a file with its notes after the values (; ...), as some plugins write them
NOTES_AFTER = """[keys]
toggle = 0x79                    ; F10: open its window
[needs]
enabled = 1                      ; 1 = on; 0 = off
pace = 0                         ; how fast it comes
"""
XML = """<?xml version="1.0"?>
<Root>
\t<Settings>
\t\t<!-- allow_pedal_audio: "yes" to allow. Example: <allow_pedal_audio Value="maybe" /> -->
\t\t<allow_pedal_audio Value="yes" />
\t\t<!-- This is an experimental feature that is still in development -->
\t\t<!-- dash_radio_volume: 100 = normal -->
\t\t<dash_radio_volume Value="100" />
\t</Settings>
\t<Hotkeys>
\t\t<toggle_CB Key="numpad_4" />
\t\t<change_truck_variant Key="control+shift+f12" />
\t</Hotkeys>
</Root>
"""
SNOWY = "taa=1\r\nTonemap_Temp=6500.000000\r\n"


def plugins_dir(d):
    p = Path(d) / "bin" / "win_x64" / "plugins"
    p.mkdir(parents=True)
    (p / "moddir.txt").write_text(MG, encoding="utf-8")
    (p / "ZeemodsAudioFramework.xml").write_text(XML, encoding="utf-8")
    (p.parent / "snowymoon.io_lighting_v1_0_0.cfg").write_bytes(SNOWY.encode())
    return p


class ParseTest(unittest.TestCase):
    def test_ini_notes_above_and_after(self):
        mg = {r["key"]: r for r in ms.parse_ini(MG)}
        self.assertEqual((mg["smoke"]["kind"], mg["smoke"]["sec"]), ("bool", "control"))
        self.assertIn("the smoke", mg["smoke"]["note"])
        self.assertEqual(mg["smoke_real_gain_pct"]["kind"], "num")
        self.assertEqual(mg["smoke_model"]["note"], "")                 # a blank line ends a note
        na = {r["key"]: r for r in ms.parse_ini(NOTES_AFTER)}
        self.assertEqual(na["enabled"]["kind"], "bool")
        self.assertEqual(na["pace"]["kind"], "num")                     # 0 without "0 =" in its note: a number
        self.assertIn("open its window", na["toggle"]["note"])

    def test_xml_skips_examples_in_comments(self):
        rows = ms.parse_xml(XML)
        names = [r["key"] for r in rows]
        self.assertEqual(names, ["allow_pedal_audio", "dash_radio_volume", "toggle_CB", "change_truck_variant"])
        self.assertEqual(rows[0]["value"], "yes")
        self.assertEqual(rows[0]["kind"], "yesno")
        self.assertIn("100 = normal", rows[1]["note"])
        self.assertEqual(rows[3]["kind"], "key")

    def test_set_keeps_everything_else(self):
        new, ch = ms.set_ini(NOTES_AFTER, "needs", "pace", "2")
        self.assertTrue(ch)
        self.assertEqual(new, NOTES_AFTER.replace("pace = 0  ", "pace = 2  "))
        self.assertEqual(ms.set_ini(NOTES_AFTER, "needs", "nope", "1"), (NOTES_AFTER, False))      # never added
        new, ch = ms.set_ini(SNOWY, "", "taa", "0")
        self.assertEqual(new, "taa=0\r\nTonemap_Temp=6500.000000\r\n")
        new, ch = ms.set_xml(XML, "Hotkeys", "toggle_CB", "numpad_9")
        self.assertIn('<toggle_CB Key="numpad_9" />', new)
        new, ch = ms.set_xml(XML, "Settings", "allow_pedal_audio", "no")
        self.assertIn('<allow_pedal_audio Value="no" />', new)
        self.assertIn('Value="maybe"', new)


class KeysTest(unittest.TestCase):
    def test_entries_and_the_key_table(self):
        zaf = dict(mm.zaf_entries(XML))
        self.assertEqual(zaf["zaf_change_truck_variant"], "ctrl+shift+0x7b")
        self.assertEqual(mm.key_text(zaf["zaf_change_truck_variant"]), "Ctrl+Shift+F12")
        with tempfile.TemporaryDirectory() as d:
            rows = ms.key_rows(ms.sources(plugins_dir(d)))
        self.assertEqual(sorted(r["action"] for r in rows), ["zaf_change_truck_variant", "zaf_toggle_CB"])
        self.assertFalse(any(r["clash"] for r in rows))                 # one mod: nothing to clash with

    def test_every_key_can_be_pressed(self):
        from companion.hotkey import key_to_vk
        for _, combo in mm.zaf_entries(XML):
            self.assertIsNotNone(key_to_vk(combo.split("+")[-1]), combo)


class Store(dict):
    def set(self, k, v):
        self[k] = v


class App(ms.ModsSettingsMixin, mm.ModsMenuMixin):
    def __init__(self, plugins):
        self.settings, self.plug, self.status, self.logs = Store(), plugins, {}, []

    def _mods_plugins(self):
        return self.plug

    def t(self, k, **kw):
        return k

    def feature_status(self, fid, text=None):
        self.status[fid] = text
        return text

    def _log(self, s):
        self.logs.append(s)


class MixinTest(unittest.TestCase):
    def test_page_lists_every_mod_and_edits_one_value(self):
        with tempfile.TemporaryDirectory() as d:
            plug = plugins_dir(d)
            app = App(plug)
            data = app.modcfg_rows()
            self.assertEqual([m["id"] for m in data["mods"]], ["zaf", "snowy", "mg"])
            app._ms_set(json.dumps(["mg", "control", "smoke_real_gain_pct", "300"]))
            self.assertIn("smoke_real_gain_pct = 300", (plug / "moddir.txt").read_text(encoding="utf-8"))
            self.assertTrue((plug / "moddir.txt.tl-backup").is_file())
            app._ms_set(json.dumps(["mg", "control", "made_up", "2"]))  # not in its file: nothing
            self.assertNotIn("made_up", (plug / "moddir.txt").read_text(encoding="utf-8"))
            app._ms_set(json.dumps(["snowy", "", "taa", "0"]))
            self.assertTrue((plug.parent / "snowymoon.io_lighting_v1_0_0.cfg").read_bytes().startswith(b"taa=0\r\n"))
            app._ms_restore("mg")
            self.assertEqual((plug / "moddir.txt").read_text(encoding="utf-8"), MG)

    def test_mods_menu_rows_press_their_keys(self):
        with tempfile.TemporaryDirectory() as d:
            app = App(plugins_dir(d))
            rows = app._mods_menu_rows()
            self.assertEqual([r[0] for r in rows], ["zaf_toggle_CB", "zaf_change_truck_variant", "mm_all_settings"])
            from unittest import mock
            with mock.patch("companion.hotkey.send_key", return_value=True) as sk:
                self.assertTrue(app._mods_menu_act("zaf_change_truck_variant"))
            sk.assert_called_once_with("ctrl+shift+0x7b")


if __name__ == "__main__":
    unittest.main()
