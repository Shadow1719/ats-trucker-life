"""Keys / prefs / mod-order carry-over between profiles (profile_config)."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from companion import profile_config as pc

PROFILE_SII = (
    "SiiNunit\r\n{{\r\nuser_profile : _nameless.profile {{\r\n"
    ' profile_name: "{name}"\r\n'
    " active_mods: {n}\r\n{mods}"
    " some_other: 1\r\n}}\r\n}}\r\n")


def _mods_block(mods):
    return "".join(f' active_mods[{i}]: "{m}"\r\n' for i, m in enumerate(mods))


def _write_profile(root, hexname, pname, mods):
    prof = root / "profiles" / hexname
    prof.mkdir(parents=True)
    (prof / "profile.sii").write_text(
        PROFILE_SII.format(name=pname, n=len(mods), mods=_mods_block(mods)),
        encoding="utf-8", newline="")
    (prof / "controls.sii").write_text("SiiNunit\r\n{ keys }\r\n", encoding="utf-8", newline="")
    (prof / "gearbox_layout_eaton_18.sii").write_text("shift\r\n", encoding="utf-8", newline="")
    (prof / "config.cfg").write_text('uset g_hud "1"\r\n', encoding="utf-8", newline="")
    (prof / "config_local.cfg").write_text('uset r_interior "1"\r\n', encoding="utf-8", newline="")
    return prof


class ProfileConfig(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.src = _write_profile(self.root, "41", "Source", ["Mod_A|A", "Mod_B|B", "ünïcode|x"])
        self.dst = _write_profile(self.root, "42", "Fresh", [])
        self.tpl = self.root / "template"

    def tearDown(self):
        self._tmp.cleanup()

    def test_profiles_lists_name_and_mod_count(self):
        rows = {r["name"]: r for r in pc.profiles(self.root)}
        self.assertEqual(rows["Source"]["mods"], 3)
        self.assertEqual(rows["Fresh"]["mods"], 0)
        self.assertTrue(rows["Source"]["has_keys"])

    def test_save_template_captures_everything(self):
        info = pc.save_template(self.src, self.tpl)
        self.assertEqual(info["from"], "Source")
        self.assertEqual(info["mods"], 3)
        self.assertIn("controls.sii", info["keys"])
        self.assertIn("gearbox_layout_eaton_18.sii", info["keys"])
        self.assertEqual(sorted(info["cfg"]), ["config.cfg", "config_local.cfg"])
        self.assertEqual(pc.read_template(self.tpl)["from"], "Source")

    def test_apply_copies_keys_and_splices_mods(self):
        pc.save_template(self.src, self.tpl)
        # make the fresh profile's keys different so we can see them replaced
        (self.dst / "controls.sii").write_text("DEFAULT\r\n", encoding="utf-8", newline="")
        done = pc.apply_template(self.tpl, self.dst)
        self.assertEqual(done["mods"], 3)
        self.assertIn("controls.sii", done["keys"])
        self.assertEqual((self.dst / "controls.sii").read_bytes(),
                         b"SiiNunit\r\n{ keys }\r\n")
        self.assertEqual(pc._mods(pc._payload((self.dst / "profile.sii").read_bytes())),
                         ["Mod_A|A", "Mod_B|B", "ünïcode|x"])
        self.assertTrue(done["backups"])        # the overwritten controls.sii was backed up

    def test_apply_preserves_other_profile_fields(self):
        pc.save_template(self.src, self.tpl)
        pc.apply_template(self.tpl, self.dst)
        text = (self.dst / "profile.sii").read_text(encoding="utf-8")
        self.assertIn('profile_name: "Fresh"', text)   # name NOT overwritten
        self.assertIn("some_other: 1", text)

    def test_apply_without_template_fails(self):
        with self.assertRaises(pc.ProfileConfigError):
            pc.apply_template(self.tpl, self.dst)

    def test_encrypted_target_refused_for_mods(self):
        pc.save_template(self.src, self.tpl)
        (self.dst / "profile.sii").write_bytes(b"ScsC\x01\x02binarygibberish")
        with self.assertRaises(pc.ProfileConfigError):
            pc.apply_template(self.tpl, self.dst)
        # keys were not left half-applied: nothing copied because validation aborts first
        self.assertEqual((self.dst / "controls.sii").read_bytes(),
                         b"SiiNunit\r\n{ keys }\r\n")


if __name__ == "__main__":
    unittest.main()
