import unittest

from companion import settings_schema as ss
from companion.i18n import STRINGS
from companion.settings_store import clean


class SchemaTests(unittest.TestCase):
    def test_every_text_exists(self):
        miss = set()
        for f in ss.features():
            keys = [f.title, f.hint, f.on_label] + [x.label for x in f.fields] + [a[1] for a in f.actions]
            keys += [c[1] for x in f.fields for c in x.choices]
            miss |= {k for k in keys if k and not k.startswith("@") and k not in STRINGS}   # "@..." = literal text
        self.assertEqual(miss, set())

    def test_ids_unique_pages_known_presets_mapped(self):
        ids = [f.id for f in ss.features()]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(f.page in ss.PAGES for f in ss.features()))
        from companion import presets
        self.assertTrue(all(v in presets.PAGES for v in ss.PAGE_PRESET.values()))

    def test_every_feature_has_its_category(self):
        """0.73.47: a new feature must name its Settings category - it cannot crowd another page."""
        own = {f.id for f in ss.features() if not f.id.endswith(ss.TESTS_SUFFIX)}   # a test twin uses its card's
        self.assertEqual(own - set(ss.CATEGORY), set())

    def test_test_buttons_live_only_in_dev_tools(self):
        """2026-11-05: no "Test: ..." button on a player's card - each has its debug twin with the same title."""
        allf = ss.all_features()
        ids = {f.id for f in allf}
        for f in allf:
            if f.debug:
                continue
            self.assertFalse([a for a, _ in f.actions if ss.is_test_action(a)], f.id)
        twins = [f for f in allf if f.id.endswith(ss.TESTS_SUFFIX)]
        self.assertTrue(twins)
        for t in twins:
            self.assertTrue(t.debug and t.actions)
            self.assertIn(t.id[:-len(ss.TESTS_SUFFIX)], ids)
        self.assertTrue(set(ss.CATEGORY.values()) <= set(ss.CATEGORIES))
        self.assertEqual({c for c in ss.CATEGORIES if not ss.cat_features(c, debug=True)}, set())
        self.assertTrue(set(ss.CAT_PRESET) <= set(ss.CATEGORIES) and set(ss.PAGE_CAT.values()) <= set(ss.CATEGORIES))
        self.assertEqual(set(ss.PAGE_CAT), set(ss.PAGES))
        for c in ss.CATEGORIES:
            self.assertIn("cat_" + c, STRINGS)

    def test_categories_are_alphabetical(self):
        """0.74.9 (the maintainer): the Settings list A-Z by its English label."""
        labels = [STRINGS["cat_" + c][0].lower() for c in ss.CATEGORIES]
        self.assertEqual(labels, sorted(labels))

    def test_preset_keys_are_in_the_schema(self):
        """Easy / Medium / Real only touch values the Settings can also show."""
        from companion import presets
        keys = ss.all_keys()
        for page in presets.PAGES.values():
            for level in page.values():
                for k in level:
                    if k.startswith(("s.", "needs.", "cond.", "park.")) and k != "s.economy_percent":
                        self.assertIn(k, keys)

    def test_clean_limits_and_choices(self):
        n = ss.N("s.x", "x", 0, 100)
        self.assertEqual(clean(n, "150"), 100)
        self.assertEqual(clean(n, "4,6"), 5)
        self.assertIsNone(clean(n, "abc"))
        f = ss.N("s.x", "x", 0.2, 1.0, 0.05)
        self.assertEqual(clean(f, 0.333), 0.33)
        c = ss.C("s.c", "c", ((0, "a"), (1, "b")))
        self.assertEqual(clean(c, "1"), 1)
        self.assertIsNone(clean(c, 7))
        self.assertIs(clean(ss.B("s.b", "b"), 1), True)

    def test_search_finds_fields_and_features(self):
        hits = ss.search("rain mod", lambda k, **kw: STRINGS.get(k, (k,))[0].format(**kw) if kw else STRINGS.get(k, (k,))[0])
        self.assertIn("rain_mod", {f.id for f, _x, _t in hits})

    def test_no_duplicate_i18n_keys(self):
        """STRINGS is one dict literal, so a repeated key silently wins - ast-scan for any."""
        import ast
        from collections import Counter
        from pathlib import Path
        src = (Path(__file__).resolve().parent / "i18n.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        dupes = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and any(
                    isinstance(t, ast.Name) and t.id == "STRINGS" for t in node.targets) \
                    and isinstance(node.value, ast.Dict):
                keys = [k.value for k in node.value.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)]
                dupes = {k: n for k, n in Counter(keys).items() if n > 1}
        self.assertEqual(dupes, {})


if __name__ == "__main__":
    unittest.main()


class SettingsGetCallsTests(unittest.TestCase):
    def test_settings_get_takes_only_the_key(self):
        """0.73.10: Settings.get(key) has no default argument - a second one crashed the radio every tick."""
        import re
        from pathlib import Path
        bad = []
        for f in Path(__file__).resolve().parent.glob("*.py"):
            for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                if re.search(r"self\.settings\.get\(\s*['\"][\w.]+['\"]\s*,", line):
                    bad.append(f"{f.name}:{n}")
        self.assertEqual(bad, [])
