"""0.74.24: the confirmed-only version - only what the maintainer saw working in game is public; the lab is hidden and off,
its old values kept."""
import unittest

from companion import release_scope as rs
from companion import settings_schema as ss


class Settings(dict):
    def set(self, k, v):
        self[k] = v


class Store:
    def __init__(self):
        self.v = {"cond.enabled": True, "duty.pretrip_enabled": True, "needs.enabled": True}

    def get(self, k):
        return self.v.get(k)

    def set(self, k, v, field=None):
        self.v[k] = v


class ScopeTests(unittest.TestCase):
    def test_the_confirmed_features_stay_and_the_lab_goes(self):
        by = ss.by_id()
        for fid in ("cb", "needs", "tacho", "econ_mod", "game_wx", "scenes", "updates", "keys"):
            self.assertTrue(rs.public(by[fid]), fid)
        for fid in ("phone", "skies", "pretrip", "light_mod", "engine_smoke",
                    "mods_menu", "mods_settings", "physics", "cab_kitchen"):
            self.assertFalse(rs.public(by[fid]), fid)
        s = Settings()
        self.assertFalse(rs.visible(s, by["skies"]))
        s["scope_lab"] = True
        self.assertTrue(rs.visible(s, by["skies"]))

    def test_the_lab_is_switched_off_once_and_its_values_kept(self):
        s, st = Settings({"sky_on": True, "inv_on": True, "cb_enabled": True, "kitchen_on": True}), Store()
        off = rs.apply(s, st)
        self.assertIn("sky_on", off)
        self.assertIs(s["sky_on"], False)
        self.assertIs(s["cb_enabled"], True)                       # public: untouched
        self.assertIs(st.v["cond.enabled"], False)
        self.assertIs(st.v["needs.enabled"], True)
        self.assertTrue(s["scope_saved"]["s.sky_on"])
        s["sky_on"] = True                                          # turned on again by hand to test it
        self.assertEqual(rs.apply(s, st), [])                       # once only
        self.assertIs(s["sky_on"], True)


    def test_a_feature_moved_to_public_comes_back_as_it_was(self):
        s = Settings({"scope_v1": True, "scope_saved": {"s.scenes_on": True}, "scenes_on": False})
        rs.apply(s, Store())
        self.assertIs(s["scenes_on"], True)
        s["scenes_on"] = False                                      # switched off by hand later: stays off
        rs.apply(s, Store())
        self.assertIs(s["scenes_on"], False)


if __name__ == "__main__":
    unittest.main()
