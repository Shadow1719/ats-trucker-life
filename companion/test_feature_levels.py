"""0.74.23.24: every gameplay card on Easy / Medium / Real / Custom (the maintainer: "too cluttered - you set each one or
everything to REAL and that's it; Custom shows what's there now, with a button back to the last preset")."""
import unittest

from companion import feature_levels as fl
from companion import presets as pr
from companion import settings_schema as ss
from companion.app_settings import DEFAULTS


class Settings(dict):
    def set(self, k, v):
        self[k] = v


class Store:
    """The values of every card: today's defaults (the 0.47 tables' "medium" where they have one)."""

    def __init__(self):
        self.defaults = {}
        medium = {}
        for page in pr.PAGES.values():
            medium.update(page["medium"])
        for f in ss.features():
            for x in f.fields:
                store, _, name = x.key.partition(".")
                if x.key in medium:
                    d = medium[x.key]
                elif store == "s" and DEFAULTS.get(name) is not None:
                    d = DEFAULTS[name]
                elif x.kind == "bool":
                    d = False
                elif x.kind in ("int", "num"):
                    d = x.lo if x.lo is not None else 0
                elif x.kind == "choice":
                    d = x.choices[0][0]
                else:
                    d = ""
                self.defaults[x.key] = d
        self.values = dict(self.defaults)
        self.sets = 0

    def get(self, k):
        return self.values.get(k)

    def default(self, k):
        return self.defaults.get(k)

    def set(self, k, v, field=None):
        self.values[k] = v
        self.sets += 1


def card(fid):
    return ss.by_id()[fid]


class Base(unittest.TestCase):
    def setUp(self):
        self.s, self.st = Settings(), Store()


class WhatALevelSets(Base):
    def test_keys_paths_sounds_and_preferences_are_never_a_level(self):
        for f in ss.features():
            for x in fl.tunables(f):
                self.assertNotIn(x.kind, ("key", "spfkey", "text", "order"), x.key)
                self.assertFalse(x.key.startswith(("sys.", "kb.", "cab.", "vol.")), x.key)
                self.assertNotIn("sound", x.key)
                self.assertNotIn("volume", x.key)
        for f in ss.features():
            if f.mod or f.debug or ss.category(f) in ("general", "keys", "phone", "radio", "map", "menus", "mods"):
                self.assertFalse(fl.has_levels(f), f.id)       # the update channel, the skin, generated mods ...

    def test_the_gameplay_cards_have_levels(self):
        for fid in ("needs", "cb", "traffic", "pretrip", "game_wx", "parking", "tacho"):
            self.assertTrue(fl.has_levels(card(fid)), fid)
        self.assertTrue(fl.free(next(y for y in card("cb").fields if y.key == "s.cb_driver_name")))   # a name: shown

    def test_the_old_tables_still_count(self):
        x = next(y for y in card("needs").fields if y.key == "needs.thirst_full")
        self.assertEqual(fl.value_for(self.st, x, "real"), pr.PAGES["st_needs"]["real"]["needs.thirst_full"])
        self.assertEqual(fl.value_for(self.st, x, "medium"), self.st.default("needs.thirst_full"))
        y = next(z for z in card("pretrip").fields if not fl.free(z))
        self.assertEqual(fl.value_for(self.st, y, "easy"), self.st.default(y.key))     # no table yet: today's


class TheTables(Base):
    def test_a_table_value_is_checked_like_a_typed_one(self):
        from unittest import mock
        x = next(y for y in card("cb").fields if y.key == "s.cb_remark_chance")
        with mock.patch.dict(fl.LEVEL_VALUES, {"easy": {"s.cb_remark_chance": 7}, "medium": {}, "real": {}}):
            self.assertEqual(fl.value_for(self.st, x, "easy"), 7)
        with mock.patch.dict(fl.LEVEL_VALUES, {"easy": {"s.cb_remark_chance": "lots"}, "medium": {}, "real": {}}):
            self.assertEqual(fl.value_for(self.st, x, "easy"), pr.PAGES["st_cb"]["easy"]["s.cb_remark_chance"])
        self.assertTrue(fl.DATA.is_file())


class Levels(Base):
    def test_a_fresh_install_shows_what_the_values_are(self):
        self.assertEqual(fl.level_of(self.s, self.st, card("needs")), "custom")    # the old "medium": not Default
        self.assertEqual(fl.level_of(self.s, self.st, card("pretrip")), "real")     # no table: Default = today's
        self.assertIsNone(fl.level_of(self.s, self.st, card("phone")))              # no levels
        fl.first_run(self.s, self.st)                                               # the move puts it on Default
        self.assertEqual(fl.level_of(self.s, self.st, card("needs")), "real")

    def test_only_default_and_custom(self):
        """2026-11-05 (the maintainer: "Default is Real, + Custom")."""
        self.assertEqual(fl.LEVELS, ("real",))
        self.assertEqual(fl.ALL, ("real", "custom"))
        self.assertFalse(fl.set_level(self.s, self.st, card("cb"), "easy"))

    def test_the_move_keeps_own_values_custom_and_puts_the_rest_on_default(self):
        f = card("cb")
        self.st.values["s.cb_remark_chance"] = 3                 # values of its own: no old level has them
        self.s.set("fp_levels", {"needs": "medium"})
        self.s.set("fp_last", {"needs": "easy"})
        fl.first_run(self.s, self.st)
        self.assertEqual(fl.level_of(self.s, self.st, f), "custom")
        self.assertEqual(self.st.get("s.cb_remark_chance"), 3)              # untouched
        self.assertEqual(fl.level_of(self.s, self.st, card("needs")), "real")
        self.assertEqual(self.st.get("needs.thirst_full"), pr.PAGES["st_needs"]["real"]["needs.thirst_full"])
        self.assertEqual(self.s["fp_last"]["needs"], "real")
        self.assertTrue(self.s["fp_v2"])
        before = dict(self.st.values)
        fl.first_run(self.s, self.st)                                       # once
        self.assertEqual(self.st.values, before)

    def test_a_value_changed_elsewhere_makes_the_card_custom(self):
        fl.set_level(self.s, self.st, card("cb"), "real")
        self.assertEqual(fl.level_of(self.s, self.st, card("cb")), "real")
        self.st.values["s.cb_remark_chance"] = 3
        self.assertEqual(fl.level_of(self.s, self.st, card("cb")), "custom")

    def test_custom_keeps_its_own_values_and_goes_back_to_the_last_level(self):
        f = card("cb")
        fl.set_level(self.s, self.st, f, "custom")
        self.st.values["s.cb_remark_chance"] = 3                                   # the player's own value
        fl.set_level(self.s, self.st, f, "real")
        self.assertEqual(self.st.get("s.cb_remark_chance"), pr.PAGES["st_cb"]["real"]["s.cb_remark_chance"])
        self.assertEqual(fl.last_of(self.s, f), "real")
        fl.set_level(self.s, self.st, f, "custom")                                  # its own values back
        self.assertEqual(self.st.get("s.cb_remark_chance"), 3)
        self.assertEqual(fl.level_of(self.s, self.st, f), "custom")
        fl.set_level(self.s, self.st, f, fl.last_of(self.s, f))                     # "Back to Real"
        self.assertEqual(fl.level_of(self.s, self.st, f), "real")

    def test_every_card_at_once_never_loses_a_custom_card(self):
        fl.set_level(self.s, self.st, card("needs"), "custom")
        self.st.values["needs.thirst_full"] = 999
        changed = fl.set_all(self.s, self.st, "real")
        self.assertIn("needs", [f.id for f in changed])
        self.assertEqual(fl.global_level(self.s, self.st), "real")
        self.assertEqual(self.s["fp_custom"]["needs"]["needs.thirst_full"], 999)
        fl.set_level(self.s, self.st, card("needs"), "custom")
        self.assertEqual(self.st.get("needs.thirst_full"), 999)
        self.assertIsNone(fl.global_level(self.s, self.st))                        # mixed now

    def test_the_update_keeps_own_values_and_moves_the_rest_to_default(self):
        """2026-11-05: the move changes only what was on an old level (to the old Real); own values stay."""
        self.st.values["s.cb_remark_chance"] = 3
        fl.first_run(self.s, self.st)
        self.assertEqual(self.st.get("s.cb_remark_chance"), 3)
        self.assertEqual(self.s["fp_levels"]["cb"], "custom")
        self.assertEqual(self.s["fp_levels"]["pretrip"], "real")
        self.assertEqual(self.s["fp_levels"]["needs"], "real")                     # was Medium: now Default
        self.s["fp_levels"] = {}
        fl.first_run(self.s, self.st)                                               # once
        self.assertEqual(self.s["fp_levels"], {})


if __name__ == "__main__":
    unittest.main()
