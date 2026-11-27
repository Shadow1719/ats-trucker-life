"""2026-11-07 (the maintainer: "Vreau sa nu mai ajungem in situatia asta"): every addon has a card in docs/addons, the card
matches what the addon holds, and nothing leaves an addon without a written reason (tools/audit/addon_cards.py)."""
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("addon_cards", ROOT / "tools" / "audit" / "addon_cards.py")
cards = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cards)


class AddonCardsTests(unittest.TestCase):
    def test_every_card_is_there_and_current(self):
        self.assertEqual(cards.main(["--check"]), 0,
                         "run python tools/audit/addon_cards.py and write why for anything removed")

    def test_an_item_that_leaves_an_addon_needs_a_reason(self):
        with tempfile.TemporaryDirectory() as t:
            with mock.patch.object(cards, "CARDS", Path(t)):
                cards.main([])
                p = Path(t) / "law.md"
                s = p.read_text(encoding="utf-8")
                s = s.replace(cards.END, "- card: `ghost_feature` - gone\n" + cards.END)
                p.write_text(s, encoding="utf-8")
                cards.main([])                                    # the refresh notices it left
                s = p.read_text(encoding="utf-8")
                self.assertIn("card `ghost_feature` left this addon", s)
                self.assertIn(cards.NEED, s)
                self.assertEqual(cards.main(["--check"]), 1)      # no reason -> the suite / ship fails
                p.write_text(s.replace(cards.NEED, "the maintainer 2026-11-07: test"), encoding="utf-8")
                self.assertEqual(cards.main(["--check"]), 0)

    def test_an_item_moved_to_another_addon_says_where(self):
        with tempfile.TemporaryDirectory() as t:
            with mock.patch.object(cards, "CARDS", Path(t)):
                cards.main([])
                p = Path(t) / "law.md"
                s = p.read_text(encoding="utf-8")
                p.write_text(s.replace(cards.END, "- card: `tacho` - x\n" + cards.END), encoding="utf-8")
                cards.main([])
                self.assertIn("card `tacho` left this addon", p.read_text(encoding="utf-8"))
                self.assertIn("moved to `tacho`", p.read_text(encoding="utf-8"))
                self.assertEqual(cards.main(["--check"]), 0)


if __name__ == "__main__":
    unittest.main()
