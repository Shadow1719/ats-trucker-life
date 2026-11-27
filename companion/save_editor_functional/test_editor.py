import unittest

from .parser import Document, SaveEditorError


SAMPLE = """SiiNunit
{
 economy : economy.1 {
  bank: bank.1
 }
 bank : bank.1 {
  money_account: 123456
  bank_asset: 0
 }
 player : player.1 {
  name: "Test Driver"
 }
}
"""


class ParserTests(unittest.TestCase):
    def test_resolves_bank_reference(self):
        doc = Document.parse(SAMPLE)
        bank, field = doc.money_account()
        self.assertEqual(bank.unit_id, "bank.1")
        self.assertEqual(field.value, "123456")

    def test_changes_only_money_account(self):
        doc = Document.parse(SAMPLE)
        doc.set_money_account(987654)
        self.assertEqual(
            doc.text(True),
            SAMPLE.replace("money_account: 123456", "money_account: 987654"),
        )

    def test_missing_bank_fails(self):
        bad = SAMPLE.replace("bank: bank.1", "bank: null")
        with self.assertRaises(SaveEditorError):
            Document.parse(bad).money_account()

    def test_int64_bounds(self):
        doc = Document.parse(SAMPLE)
        with self.assertRaises(SaveEditorError):
            doc.set_money_account(-1)
        doc.set_money_account(2**63 - 1)
        with self.assertRaises(SaveEditorError):
            doc.set_money_account(2**63)


if __name__ == "__main__":
    unittest.main()
