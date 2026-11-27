"""0.73.35: cab items from the save -> supply tags (accessories.py)."""
import unittest


class WorkshopCabModsTests(unittest.TestCase):
    """0.73.35: the maintainer's new Workshop cab mods (SMP, markypea's CB) are seen, also with an edited tag file."""

    def test_mod_items_get_their_tags(self):
        from companion.accessories import DEFAULT_TAGS, tags_for
        accs = ["toyhang/cbradio.sisl_tr", "cup_holder/cancola", "toytable/chips", "toystand/cupstarbucks",
                "toyseat/susisesi", "toyac/wunderbaum03", "toybed/ilkyardim", "toytable/midland"]
        self.assertEqual(tags_for(accs, DEFAULT_TAGS),
                         {"cb", "soda", "snacks", "coffee", "water", "air_freshener", "first_aid"})
        self.assertNotIn("soda", tags_for(["toytable/x22_candle"], DEFAULT_TAGS))

    def test_an_edited_file_gets_the_new_patterns_once_and_keeps_its_own(self):
        import json
        import tempfile
        from pathlib import Path
        from companion.accessories import load_tags, tags_for
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "accessory_tags.json"
            f.write_text(json.dumps({"coffee": ["my_mug"], "beer": ["efes*"]}))
            tags = load_tags(f)
            self.assertIn("my_mug", tags["coffee"])
            self.assertIn("efes*", tags["beer"])
            self.assertEqual(tags_for(["toyhang/cbradio.sisl_tr"], tags), {"cb"})
            once = f.read_text()
            load_tags(f)
            self.assertEqual(f.read_text(), once)


if __name__ == "__main__":
    unittest.main()
