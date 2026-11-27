"""0.73.31: SPF 1.2.5 + MotionCab kept in the game's plugin folder by the app."""
import hashlib
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from companion import spf_components
from companion.spf_components import COMPONENTS, Components


def zbytes(files: dict) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, data in files.items():
            z.writestr(n, data)
    return b.getvalue()


SPF = zbytes({"spf-framework.dll": b"SPF125", "spfAssets\\localization\\en.json": b"{}"})
MC = zbytes({"plugins/spfPlugins/MotionCab/motioncab.dll": b"MC110",
             "plugins/spfPlugins/MotionCab/localization/en.json": b"{}", "../evil.txt": b"x"})


class ComponentsTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.plugins, self.data = Path(t.name) / "plugins", Path(t.name) / "data"
        (self.plugins / "spfPlugins" / "SPFProbe").mkdir(parents=True)
        (self.plugins / "spf-framework.dll").write_bytes(b"SPF123")
        (self.plugins / "spfPlugins" / "SPFProbe" / "SPFProbe.dll").write_bytes(b"...\x000.8.68\x00...1.2.5\x00...")
        files = {COMPONENTS["spf"]["url"]: SPF, COMPONENTS["motioncab"]["url"]: MC}
        p = mock.patch.dict(COMPONENTS, {k: dict(v, sha256=hashlib.sha256(files[v["url"]]).hexdigest())
                                         for k, v in COMPONENTS.items()})
        p.start()
        self.addCleanup(p.stop)
        self.backup = Path(t.name) / "backup"
        self.backup.mkdir()
        bp = mock.patch("companion.plugin_housekeeping.backup_dir", lambda: self.backup)
        bp.start()
        self.addCleanup(bp.stop)
        self.files, self.fetched, self.running = files, [], False

    def comp(self):
        def fetch(url):
            self.fetched.append(url)
            return self.files[url]
        return Components(self.plugins, self.data, lambda: self.running, fetch)

    def test_installs_both_keeps_the_old_framework_and_stays_inside(self):
        c = self.comp()
        self.assertEqual(c.todo(True), ["spf", "motioncab"])
        done = c.ensure(True)
        self.assertEqual(len(done), 2)
        self.assertEqual((self.plugins / "spf-framework.dll").read_bytes(), b"SPF125")
        self.assertFalse(list(self.plugins.glob("spf-framework.dll.bak-*")))   # not next to the DLL any more
        self.assertTrue(list(self.backup.glob("spf-framework.dll.bak-*")))      # kept outside the game folder
        self.assertTrue((self.plugins / "spfAssets" / "localization" / "en.json").is_file())
        self.assertEqual((self.plugins / "spfPlugins" / "MotionCab" / "motioncab.dll").read_bytes(), b"MC110")
        self.assertFalse((self.plugins.parent / "evil.txt").exists())
        self.assertEqual(c.todo(True), [])
        self.assertEqual(c.ensure(True), [])

    def test_waits_for_the_probe_built_on_the_new_framework(self):
        (self.plugins / "spfPlugins" / "SPFProbe" / "SPFProbe.dll").write_bytes(b"...1.0.0\x00...")
        self.assertEqual(self.comp().todo(True), [])
        self.assertEqual((self.plugins / "spf-framework.dll").read_bytes(), b"SPF123")

    def test_spf_adds_it_disabled_and_the_app_switches_it_on(self):
        import json
        c = self.comp()
        c.ensure(True)
        f = self.plugins / "spfAssets" / "config" / "framework_settings.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"settings": {"plugin_states": {"SPFProbe": {"enabled": True},
                                                               "MotionCab": {"enabled": False}}}, "ui": {"x": 1}}))
        self.assertEqual(c.todo(True), ["motioncab_enable"])
        c.ensure(True)
        d = json.loads(f.read_text())
        self.assertTrue(d["settings"]["plugin_states"]["MotionCab"]["enabled"])
        self.assertTrue(d["settings"]["plugin_states"]["SPFProbe"]["enabled"])
        self.assertEqual(d["ui"], {"x": 1})
        self.assertEqual(c.todo(True), [])

    def test_spf_127_waits_for_a_probe_that_uses_its_bank(self):
        # 0.74.20: an older probe (0.8.67) would still search the memory for the bank - the framework waits for 0.8.68
        (self.plugins / "spfPlugins" / "SPFProbe" / "SPFProbe.dll").write_bytes(b"...\x000.8.67\x00...1.2.5\x00...")
        c = Components(self.plugins, self.data, lambda: False)
        self.assertFalse(c.probe_ready())
        self.assertNotIn("spf", c.todo(True))

    def test_never_while_the_game_runs(self):
        self.running = True
        with self.assertRaises(RuntimeError):
            self.comp().ensure(True)
        self.assertEqual((self.plugins / "spf-framework.dll").read_bytes(), b"SPF123")

    def test_a_wrong_file_is_refused(self):
        self.files[COMPONENTS["spf"]["url"]] = b"not the release"
        with self.assertRaises(RuntimeError):
            self.comp().ensure(False)
        self.assertEqual((self.plugins / "spf-framework.dll").read_bytes(), b"SPF123")

    def test_off_parks_it_with_its_settings_and_on_brings_it_back(self):
        c = self.comp()
        c.ensure(True)
        cfg = self.plugins / "spfPlugins" / "MotionCab" / "config"
        cfg.mkdir()
        (cfg / "settings.json").write_text('{"mine": 1}')
        c.ensure(False)
        self.assertFalse((self.plugins / "spfPlugins" / "MotionCab").exists())
        n = len(self.fetched)
        c.ensure(True)
        self.assertEqual((cfg / "settings.json").read_text(), '{"mine": 1}')
        self.assertEqual(len(self.fetched), n)                 # from the cache, no new download


if __name__ == "__main__":
    unittest.main()


class MotionCabWalkTests(unittest.TestCase):
    def test_the_active_profile_gets_the_cabin_walk_too(self):
        """0.74.25.54: MotionCab reverts to its last profile on unload - switched on in settings.json alone, it was
        off again after every game (the maintainer: "I cannot get up from the seat")."""
        import json
        with tempfile.TemporaryDirectory() as td:
            mc = Path(td) / "MotionCab"
            (mc / "config").mkdir(parents=True)
            (mc / "data" / "profiles").mkdir(parents=True)
            (mc / "config" / "settings.json").write_text(json.dumps({
                "settings": {"manual": {"cabin_walk": {"enabled": False}}}, "ui": {"last_profile": "Default"}}))
            (mc / "data" / "profiles" / "Default.json").write_text(json.dumps({
                "settings": {"manual": {"cabin_walk": {"enabled": False, "require_parking_brake": True}}}}))
            (mc / "data" / "profiles" / "Other.json").write_text(json.dumps({
                "settings": {"manual": {"cabin_walk": {"enabled": False}}}}))
            self.assertTrue(spf_components.motioncab_cabin_walk(mc, True))
            live = json.loads((mc / "config" / "settings.json").read_text())
            prof = json.loads((mc / "data" / "profiles" / "Default.json").read_text())
            other = json.loads((mc / "data" / "profiles" / "Other.json").read_text())
            self.assertTrue(live["settings"]["manual"]["cabin_walk"]["enabled"])
            self.assertTrue(prof["settings"]["manual"]["cabin_walk"]["enabled"])
            self.assertTrue(prof["settings"]["manual"]["cabin_walk"]["require_parking_brake"])
            self.assertFalse(other["settings"]["manual"]["cabin_walk"]["enabled"])   # only the active profile
            self.assertFalse(spf_components.motioncab_cabin_walk(mc, True))          # nothing left to change

    def test_its_stand_up_key_moves_off_page_up(self):
        """2026-11-04 (the maintainer: "take that key away, NOT MotionCab"): PgUp -> F13, a wheel button bound there stays."""
        import json
        with tempfile.TemporaryDirectory() as td:
            mc = Path(td) / "MotionCab"
            (mc / "config").mkdir(parents=True)
            (mc / "config" / "settings.json").write_text(json.dumps({"keybinds": {"MotionCab.CabinWalk": {"stand_sit": {
                "bindings": [{"type": "keyboard", "key": "KEY_PAGEUP", "consume": "manual"},
                             {"type": "joystick", "key": "BUTTON_5"}]}}}, "settings": {"manual": {"x": 1}}}))
            self.assertTrue(spf_components.motioncab_seat_key(mc))
            cfg = json.loads((mc / "config" / "settings.json").read_text())
            binds = cfg["keybinds"]["MotionCab.CabinWalk"]["stand_sit"]["bindings"]
            self.assertEqual(binds[0], {"type": "keyboard", "key": "KEY_F13", "consume": "manual"})
            self.assertEqual(binds[1], {"type": "joystick", "key": "BUTTON_5"})
            self.assertEqual(cfg["settings"], {"manual": {"x": 1}})
            self.assertFalse(spf_components.motioncab_seat_key(mc))                  # already there
