import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from companion import mod_bundle as mb


def make(path, files):
    with zipfile.ZipFile(path, "w") as z:
        for k, v in files.items():
            z.writestr(k, v)


class BundleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.mods = root / "mod"
        self.mods.mkdir()
        self.env = patch.dict(os.environ, {"LOCALAPPDATA": str(root / "data")})
        self.env.start()
        self.p1 = patch.object(mb, "MODS", self.mods)
        self.p1.start()
        self.p2 = patch.object(mb, "game_version", lambda ats=None: "1.61")
        self.p2.start()

    def tearDown(self):
        self.p2.stop(); self.p1.stop(); self.env.stop(); self.tmp.cleanup()

    def bundle(self):
        with zipfile.ZipFile(self.mods / mb.BUNDLE) as z:
            return {n: z.read(n).decode("utf-8", "replace") for n in z.namelist()}

    def test_parts_merge_into_one_mod_with_the_game_version(self):
        make(mb.part(self.mods, "zz_trucker_life_economy.scs"), {"manifest.sii": "x", "def/economy_data.sii": "eco"})
        out = mb.written(mb.part(self.mods, "zz_trucker_life_economy.scs"))
        self.assertEqual(out, self.mods / mb.BUNDLE)
        make(mb.part(self.mods, "zz_trucker_life_traffic.scs"), {"def/traffic_data.sii": "tr", "description.txt": "d"})
        mb.written(mb.part(self.mods, "zz_trucker_life_traffic.scs"))
        b = self.bundle()
        self.assertEqual((b["def/economy_data.sii"], b["def/traffic_data.sii"]), ("eco", "tr"))
        self.assertIn('"1.61.*"', b["manifest.sii"])
        self.assertIn("Economy", b["description.txt"])
        self.assertEqual(list(self.mods.glob("*.scs")), [self.mods / mb.BUNDLE])     # nothing else in the mod folder

    def test_removing_the_last_part_removes_the_bundle(self):
        make(mb.part(self.mods, "zz_trucker_life_lights.scs"), {"def/a.sii": "1"})
        mb.merge(self.mods)
        self.assertTrue(mb.removed(self.mods, "zz_trucker_life_lights.scs"))
        self.assertFalse((self.mods / mb.BUNDLE).exists())

    def test_old_single_mods_are_adopted(self):
        make(self.mods / "zz_trucker_life_seat.scs", {"def/seat.sii": "s"})
        self.assertEqual(mb.adopt(self.mods), ["zz_trucker_life_seat.scs"])
        mb.merge(self.mods)
        self.assertFalse((self.mods / "zz_trucker_life_seat.scs").exists())
        self.assertEqual(self.bundle()["def/seat.sii"], "s")

    def test_other_folders_keep_the_old_behaviour(self):
        other = Path(self.tmp.name) / "elsewhere"
        self.assertEqual(mb.part(other, "x.scs"), other / "x.scs")
        self.assertEqual(mb.written(other / "x.scs"), other / "x.scs")


class RegistryTests(unittest.TestCase):
    def test_every_part_the_settings_build_is_merged(self):
        # 0.74.23.26 (an audit): the engine smoke was built but never merged into the bundle
        from companion import our_mods as om
        merged = {f for f, _n in mb.ORDER}
        for pid, f, _key, _card in om.PARTS:
            if f:
                self.assertIn(f, merged, pid)


if __name__ == "__main__":
    unittest.main()
