import re
import tempfile
import unittest
import zipfile
from pathlib import Path

from companion import sky_mod

BAD = """SiiNunit
{
sun_profile : default.bad.01 {
 version: 7
 low_elevation: -30
 high_elevation: -30
 temperature: 3
 temperature[0]: 16
 temperature[1]: 17
 temperature[2]: 18
 skybox_texture: 3
 skybox_texture[0]: "/asset/skybox/n0.tobj"
 skybox_texture[1]: "/asset/skybox/n1.tobj"
 skybox_texture[2]: "/asset/skybox/n2.tobj"
 skycloud_mask_texture: 3
 skycloud_mask_texture[0]: "/m0.tobj"
 skycloud_mask_texture[1]: "/m1.tobj"
 skycloud_mask_texture[2]: "/m2.tobj"
 env: 3
 env[0]: 1
 env[1]: 1
 env[2]: 1
 env_static_mod: 3
 env_static_mod[0]: &39018469
 env_static_mod[1]: &39018469
 env_static_mod[2]: &39018470
 weight: 3
 weight[0]: 1
 weight[1]: 1
 weight[2]: 1
}

sun_profile : default.bad.17 {
 version: 7
 low_elevation: &4295fffd
 high_elevation: &4295fffd
 skybox_texture: 2
 skybox_texture[0]: "/asset/skybox/d0.tobj"
 skybox_texture[1]: "/asset/skybox/d1.tobj"
 skycloud_mask_texture: 2
 skycloud_mask_texture[0]: "/c0.tobj"
 skycloud_mask_texture[1]: "/c1.tobj"
 weight: 2
 weight[0]: 1
 weight[1]: &3f228f5c
}
}
"""


def arr(text, unit, attr):
    body = re.search(rf"sun_profile : {re.escape(unit)} \{{(.*?)\n\}}", text, re.S).group(1)
    count = int(re.search(rf"^ {attr}: (\d+)$", body, re.M).group(1))
    vals = re.findall(rf"^ {attr}\[\d+\]: (.*)$", body, re.M)
    return count, vals


class SkyModTests(unittest.TestCase):
    def test_fade_steps_lie_between_a_and_b(self):
        import numpy as np
        a = (sky_mod.ASSETS / "sky_storm_a.dds").read_bytes()
        b = (sky_mod.ASSETS / "sky_storm_b.dds").read_bytes()
        self.assertEqual(sky_mod.fade_dds(a, b, 0.0), a)
        self.assertEqual(sky_mod.fade_dds(a, b, 1.0), b)
        ta, tb = (np.frombuffer(x, np.uint32, offset=sky_mod.DDS_HEAD) for x in (a, b))
        tm = np.frombuffer(sky_mod.fade_dds(a, b, 0.5), np.uint32, offset=sky_mod.DDS_HEAD)
        d = ta != tb
        self.assertTrue(np.array_equal(tm[~d], ta[~d]))             # outside the funnel: A as it is
        ca, cb, cm = (sky_mod.rgb9e5_decode(t[d]) for t in (ta, tb, tm))
        self.assertLess(float(np.abs(cm - (ca + cb) / 2).max() / (np.abs(cb - ca).max() + 1e-9)), 0.01)


    def test_same_index_in_every_profile_weight_zero_day_only(self):
        text, rep = sky_mod.patch(BAD, tod=False)               # by day only (0.73.12: the times of day below)
        self.assertEqual((rep["index_a"], rep["pairs"], rep["profiles"], rep["day"]), (3, 7, 2, 1))
        n, sky = arr(text, "default.bad.17", "skybox_texture")
        self.assertEqual(n, 45)                             # 2 + 1 padding + 7 pairs + 7 x 4 fade steps (0.73.8)
        self.assertEqual(sky[3:5], [f'"{sky_mod.SKY_A}"', f'"{sky_mod.SKY_B}"'])
        self.assertEqual(sky[8], '"/asset/skybox/trucker_life/sky_storm3_b.tobj"')
        self.assertEqual(sky[16], '"/asset/skybox/trucker_life/sky_storm7_b.tobj"')
        self.assertEqual(sky[17:21], [f'"/asset/skybox/trucker_life/sky_storm_f{t}.tobj"' for t in (15, 30, 50, 75)])
        self.assertEqual(sky[44], '"/asset/skybox/trucker_life/sky_storm7_f75.tobj"')
        self.assertEqual((rep["index_fade"], rep["fade_steps"]), (17, 4))
        _, w = arr(text, "default.bad.17", "weight")
        self.assertEqual(w, ["1", "&3f228f5c"] + ["0"] * 43)
        _, mask = arr(text, "default.bad.17", "skycloud_mask_texture")
        self.assertEqual(mask[3:], ['"/asset/skybox/shared/m_over_sky.tobj"'] * 42)
        # night: the template's own sky, everything copied from the template (2), never picked
        _, sky = arr(text, "default.bad.01", "skybox_texture")
        self.assertEqual(sky[3:], ['"/asset/skybox/n2.tobj"'] * 42)
        self.assertEqual(arr(text, "default.bad.01", "temperature"), (45, ["16", "17"] + ["18"] * 43))
        self.assertEqual(arr(text, "default.bad.01", "env_static_mod")[1][3:], ["&39018470"] * 42)
        self.assertEqual(arr(text, "default.bad.01", "env"), (45, ["1"] * 45))      # env_static_mod left alone
        self.assertEqual(arr(text, "default.bad.01", "weight")[1][3:], ["0"] * 42)
        self.assertIn(" version: 7", text)

    def test_the_16k_sky_is_one_more_variation_after_everything(self):
        # 0.74.6: GPT's 16K storm sky (a data pack) - the pairs' indexes do not move; by day only
        text, rep = sky_mod.patch(BAD, tod=True, hd=True)
        self.assertEqual(rep["index_hd"], 45)                # 3 + 7 pairs x 2 + 7 x 4 steps
        n, sky = arr(text, "default.bad.17", "skybox_texture")
        self.assertEqual(n, 46)
        self.assertEqual(sky[45], f'"/asset/skybox/trucker_life/{sky_mod.HD_NAME}.tobj"')
        self.assertEqual(sky[3], f'"{sky_mod.SKY_A}"')       # the first pair where it was
        self.assertEqual(arr(text, "default.bad.17", "weight")[1][45], "0")   # never picked by the game
        _, night = arr(text, "default.bad.01", "skybox_texture")
        self.assertEqual(night[45], '"/asset/skybox/n2.tobj"')                # night: the template's own sky
        self.assertNotIn("index_hd", sky_mod.patch(BAD)[1])                   # no pack: nothing added

    def test_wanted(self):
        self.assertIsNone(sky_mod.wanted(True, True, False))         # dry: never (the index means a nice sky)
        self.assertEqual(sky_mod.wanted(True, True, True), "b")
        self.assertEqual(sky_mod.wanted(False, True, True), "a")
        self.assertIsNone(sky_mod.wanted(False, False, True))

    def test_apply_writes_once(self):
        with tempfile.TemporaryDirectory() as d:
            rep = sky_mod.apply(Path(d), base_text=BAD, steps=(50,), tod=False)
            self.assertTrue(rep["written"])
            with zipfile.ZipFile(Path(d) / sky_mod.OUT_NAME) as z:
                names = set(z.namelist())
            self.assertIn(sky_mod.BAD, names)
            for n in sky_mod.PAIRS:
                self.assertIn(f"asset/skybox/trucker_life/{n}_b.dds", names)
            again = sky_mod.apply(Path(d), base_text=BAD, last_sig=rep["sig"], steps=(50,), tod=False)
            self.assertFalse(again["written"])

    def test_times_of_day_each_band_its_version(self):
        text, rep = sky_mod.patch(BAD)
        base = rep["index_a"]
        _, day = arr(text, "default.bad.17", "skybox_texture")             # sun high
        _, night = arr(text, "default.bad.01", "skybox_texture")           # -40 deg
        self.assertEqual(day[base], f'"{sky_mod.SKY_A}"')
        self.assertEqual(night[base], '"/asset/skybox/trucker_life/sky_storm_a_n.tobj"')
        self.assertEqual(night[base + 1], '"/asset/skybox/trucker_life/sky_storm_b_n.tobj"')
        first = rep["index_fade"]                                           # steps: A below 50 %, B from 50 % at night
        self.assertEqual(night[first], '"/asset/skybox/trucker_life/sky_storm_a_n.tobj"')
        self.assertEqual(night[first + 3], '"/asset/skybox/trucker_life/sky_storm_b_n.tobj"')
        self.assertEqual([sky_mod.band(e) for e in (40, 10, 6, 0, -4, -7, -10, -40)],
                         ["", "g", "g", "g", "t", "t", "n", "n"])
        self.assertEqual(sky_mod.slot_texture("sky_storm4", "f", 30, "g"), "sky_storm4_f30_g")

    def test_relit_skies_keep_a_and_b_identical_outside_the_funnel(self):
        import numpy as np
        a = (sky_mod.ASSETS / "sky_storm_a.dds").read_bytes()
        b = (sky_mod.ASSETS / "sky_storm_b.dds").read_bytes()
        oa, ob = (np.frombuffer(x, np.uint32, offset=128) for x in (a, b))
        for bnd in ("g", "n"):
            la, lb = (np.frombuffer(sky_mod.relight_dds(x, bnd), np.uint32, offset=128) for x in (a, b))
            self.assertTrue(np.array_equal(la[oa == ob], lb[oa == ob]))
            self.assertLess(float(sky_mod.rgb9e5_decode(la[:4096]).mean()), float(sky_mod.rgb9e5_decode(oa[:4096]).mean()))

    def test_folder_replaces_only_complete_pairs(self):
        with tempfile.TemporaryDirectory() as d:
            sub = Path(d) / "asset" / "skybox" / "trucker_life"
            sub.mkdir(parents=True)
            for x in "ab":
                for e in ("dds", "tobj"):
                    (sub / f"sky_storm2_{x}.{e}").write_bytes(b"x")
            (sub / "sky_storm3_a.dds").write_bytes(b"x")          # half a pair: ignored
            src = sky_mod.files(d)
            self.assertEqual(src["sky_storm2_b.dds"], sub / "sky_storm2_b.dds")
            self.assertEqual(src["sky_storm3_a.dds"].parent, sky_mod.ASSETS)
            self.assertEqual(sky_mod.own_pairs(d), ["sky_storm2"])
            self.assertEqual(len(sky_mod.missing(d)), len(sky_mod.PAIRS) - 1)
            self.assertEqual(sky_mod.own_pairs(Path(d) / "nope"), [])



class OneBuildAtATimeTests(unittest.TestCase):
    """0.73.25: the automatic build and the Build button used the same .tmp (WinError 2 on the rename)."""

    def test_a_second_build_while_one_runs_is_refused(self):
        from companion import sky_mod
        assert sky_mod._BUILDING.acquire(blocking=False)
        try:
            with self.assertRaises(sky_mod.Busy):
                sky_mod.apply(base_text="")
        finally:
            sky_mod._BUILDING.release()

if __name__ == "__main__":
    unittest.main()


class OnlyTheFolderPairsTests(unittest.TestCase):
    """0.74.25.57 (the maintainer: "leave only these, for the test"): the mod holds only the textures folder's pairs."""

    def test_the_slots_and_the_report_follow_the_folder_pairs(self):
        try:
            sky_mod._ONLY = ("sky_storm2",)
            self.assertEqual({n for n, _x, _t in sky_mod.slot_names((50,))}, {"sky_storm2"})
            self.assertEqual(len(sky_mod.slot_names((50,))), 3)          # A, B and one step
        finally:
            sky_mod._ONLY = None
        self.assertEqual(len({n for n, _x, _t in sky_mod.slot_names((50,))}), len(sky_mod.PAIRS))
