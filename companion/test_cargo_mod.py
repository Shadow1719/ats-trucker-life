import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from companion import cargo_mod as cm
from companion.economy_mod import Source

ROW = {"id": "tl31_test", "name": "Test Goods", "family": "pantry", "family_name": "Pantry", "fragility": 0.1,
       "volume": 3.9, "mass": 450, "reward": 0.9, "load_time": 120, "weight": 0.01, "valuable": False,
       "groups": ["containers"], "adr_class": None, "min_km": 0, "max_km": None, "bodies": ["dryvan"],
       "out": ["farm", "gone_co"], "in": ["shop"], "icon": None}


class CargoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        game = Path(self.tmp.name) / "def.scs"
        with zipfile.ZipFile(game, "w") as z:
            for i in range(6):                                   # the farm already sends 6 cargoes
                z.writestr(f"def/company/farm/out/c{i}.sii", "x")
            z.writestr("def/company/shop/in/c0.sii", "x")
            z.writestr("def/cargo/c0.sui", "x")
        self.src = Source(game)
        icon = next((cm.ASSETS / "icons").glob("*.dds")).stem
        self.rows = [dict(ROW, icon=icon), dict(ROW, id="tl31_nosend", out=["gone_co"], icon=icon),
                     dict(ROW, id="tl31_other", family="frozen", family_name="Frozen", icon=icon)]

    def tearDown(self):
        self.src.close()
        self.tmp.cleanup()

    def build(self, **kw):
        with patch.object(cm, "catalog", lambda: self.rows):
            return cm.build([self.src], **kw)

    def test_only_companies_of_this_game_and_the_share_sets_the_weight(self):
        files, rep = self.build(share=30, revenue=False)
        self.assertEqual(rep["cargo"], 2)                                # tl31_nosend has no sender here
        self.assertEqual(rep["skipped"]["no_company"], 1)
        self.assertIn("def/company/farm/out/tl31_test.sii", files)
        self.assertNotIn("def/company/gone_co/out/tl31_test.sii", files)
        text = files["def/cargo/tl31_test.sui"].decode()
        # 2 new cargoes at a company with 6: 30 % share -> 0.3/0.7 * 6 / 2 = 1.2857 each
        self.assertIn("prob_coef: 1.2857", text)
        self.assertIn("unit_reward_per_km: 0.9", text)                   # no economy mod: the seed pay
        self.assertTrue(files["material/ui/cargo_icons/tl31_test.dds"])

    def test_pay_follows_the_economy_mod_and_families_can_be_off(self):
        from companion.economy_mod import rescale_reward
        files, rep = self.build(share=30, revenue=True, only_families=["pantry"], rescale=rescale_reward)
        self.assertEqual(rep["cargo"], 1)
        pay = float(files["def/cargo/tl31_test.sui"].decode().split("unit_reward_per_km: ")[1].split()[0])
        self.assertLess(pay, 0.9)                                        # rescaled like every vanilla cargo


if __name__ == "__main__":
    unittest.main()
