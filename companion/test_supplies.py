import json
import tempfile
import unittest
from pathlib import Path

from companion.accessories import DEFAULT_TAGS, LEGACY_DEFAULT_TAGS, load_tags, tags_for
from companion.cabin_catalog import catalog
from companion.expense_rules import RuleSet
from companion.tachograph import Tachograph


class SuppliesTests(unittest.TestCase):
    def test_tags_from_real_accessory_names(self):
        self.assertEqual(tags_for(["set_cuphold/set_closed", "mirror/chrome"], DEFAULT_TAGS), {"coffee"})
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "accessory_tags.json"
            self.assertEqual(load_tags(p), DEFAULT_TAGS)
            p.write_text(json.dumps({"water": ["pack_h2o"]}))
            self.assertEqual(tags_for(["int_box/pack_h2o"], load_tags(p)), {"water"})

    def test_default_tags_use_names_that_exist_in_the_game(self):
        from fnmatch import fnmatchcase
        items = [f"{slot}/{n}" for slot, names in catalog().interior_items.items() for n in names]
        for tag, patterns in DEFAULT_TAGS.items():
            if tag == "cb":                        # no CB item in the base game: mod names only
                continue
            from companion.accessories import ADDED_0_73_35, ADDED_0_73_49
            for p in patterns:
                if p in ADDED_0_73_35.get(tag, ()) or p in ADDED_0_73_49.get(tag, ()):   # mod names (checked in the mods)
                    continue
                hit = any(fnmatchcase(i, p) or fnmatchcase(i.rsplit("/", 1)[1], p) for i in items)
                self.assertTrue(hit, f"{tag}: {p} is not an interior item in the game")

    def test_exact_names_no_substring_false_positives(self):
        self.assertEqual(tags_for(["toystand/x22_candle", "toysofa/cupid", "toybed/sleeping_bag"], DEFAULT_TAGS), set())
        self.assertEqual(tags_for(["cup_holder/coffee_cup", "toytable/can_sixpack", "toydash/chewing_gum_w900"],
                                  DEFAULT_TAGS), {"coffee", "soda", "snacks"})

    def test_untouched_legacy_file_is_upgraded_edited_file_is_kept(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "accessory_tags.json"
            p.write_text(json.dumps(LEGACY_DEFAULT_TAGS))
            self.assertEqual(load_tags(p), DEFAULT_TAGS)
            self.assertEqual(json.loads(p.read_text()), DEFAULT_TAGS)
            self.assertTrue((Path(td) / "accessory_tags.old.json").exists())
            mine = dict(LEGACY_DEFAULT_TAGS, water=["water", "flask"])
            p.write_text(json.dumps(mine))
            self.assertEqual(load_tags(p)["water"][:2], ["water", "flask"])     # kept; 0.73.35 adds mod names after

    def test_cb_tag_from_mod_names_and_0_15_file_is_upgraded(self):
        from companion.accessories import DEFAULTS_0_15
        self.assertEqual(tags_for(["toydash/cobra_cb_radio", "mirror/chrome_antenna"], DEFAULT_TAGS), {"cb"})
        self.assertNotIn("cb", tags_for([f"{s}/{n}" for s, ns in catalog().interior_items.items() for n in ns],
                                        DEFAULT_TAGS))       # no game item is taken for a CB
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "accessory_tags.json"
            p.write_text(json.dumps(DEFAULTS_0_15))
            self.assertIn("cb", load_tags(p))

    def test_supply_rules_need_the_accessory_and_the_interval(self):
        rules = RuleSet.from_mapping(json.loads(Path("companion/rules.example.json").read_text()))
        base = {"truck.cab": "small_sleeper", "meal.minutes_since": 0, "game.time": 5000}
        def fired(extra):
            out = rules.evaluate("refuel", rules.build_context(base, None, extra))
            return [o.rule_id for o in out if o.rule_id.startswith("supply-") and (o.transactions or o.as_dict().get("skipped"))]
        self.assertEqual(fired({}), [])                                       # no accessory, nothing
        self.assertEqual(fired({"acc.coffee": True, "since.supply-coffee": 100}), [])        # bought recently
        self.assertEqual(fired({"acc.coffee": True, "since.supply-coffee": 400}), ["supply-coffee"])

    def test_tachograph_ignores_time_zero_during_load(self):
        t = Tachograph(); t.update(1000, 0)
        for m in range(1001, 1061):
            t.update(m, 20)
        t.update(0, 0)                    # the game reports 0 while a save loads
        t.update(1061, 0)
        self.assertAlmostEqual(t.status()["day"], 60)


if __name__ == "__main__":
    unittest.main()
