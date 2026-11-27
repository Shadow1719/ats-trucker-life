"""2026-11-06 (the maintainer: "What's new - all of it visible, with Coming soon"): every entry shows; a line about an addon the
app does not have is marked Coming soon; the dev tier (present=None) sees no marks."""
import unittest

from companion import modules
from companion import whats_new as w


class WhatsNewSoonTests(unittest.TestCase):
    def test_every_entry_shows_and_the_missing_addons_lines_are_soon(self):
        rows = w.entries(present={"weather", "radio"})
        self.assertEqual(len(rows), len(w.NOTES))                    # nothing hidden
        by = {r["version"]: r for r in rows}
        self.assertEqual(by["0.74.25.100"]["soon"], [True, True])    # Real Economy: not in the public app
        self.assertEqual(by["0.74.25.97"]["soon"], [True, False, False])   # walking soon; the map / radio lines here
        self.assertFalse(any(by[w.FIRST_PUBLIC]["soon"]))

    def test_the_dev_tier_sees_no_marks(self):
        self.assertFalse(any(any(r["soon"]) for r in w.entries()))

    def test_every_tag_names_a_real_line_and_addon(self):
        lines = {v: len(ls) for v, _d, ls in w.NOTES}
        for (v, i), aid in w.ADDON_OF.items():
            self.assertIn(v, lines)
            self.assertLess(i, lines[v], (v, i))
            self.assertIn(aid, modules.BY_ID, (v, i))


class SemVerTests(unittest.TestCase):
    """2026-11-06 (the maintainer: "semver.org - this is a mess"): docs/VERSIONING.md; the old 4-part numbers sort below."""
    def test_order(self):
        from companion import addons, updater
        self.assertTrue(updater.newer("0.75.0", "0.74.25.101"))
        self.assertTrue(updater.newer("0.75.1", "0.75.0"))
        self.assertTrue(updater.newer("0.76.0", "0.75.12"))
        self.assertFalse(updater.newer("0.75.0", "0.75.0"))
        self.assertGreater(addons.version_key("0.75.0"), addons.version_key("0.74.25.96"))

    def test_the_app_and_its_notes_are_semver(self):
        import re
        from companion import ade
        self.assertRegex(ade.VERSION, r"^\d+\.\d+\.\d+$")
        self.assertRegex(w.NOTES[0][0], r"^\d+\.\d+\.\d+$")


if __name__ == "__main__":
    unittest.main()
