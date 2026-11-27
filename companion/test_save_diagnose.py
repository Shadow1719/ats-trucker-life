import tempfile
import unittest
from pathlib import Path
from unittest import mock

from companion import save_diagnose
from companion.save_diagnose import detect_format, diagnose, diagnose_info

GOOD = ("SiiNunit\r\n{\r\n economy : economy.1 {\r\n  bank: bank.1\r\n }\r\n"
        " bank : bank.1 {\r\n  money_account: 4242\r\n }\r\n}\r\n")
# bank present but the money lives elsewhere - the shape of the v0.6.2 failure.
NO_MONEY = ("SiiNunit\r\n{\r\n economy : economy.1 {\r\n  bank: bank.1\r\n }\r\n"
            " bank : bank.1 {\r\n  loans: 0\r\n }\r\n"
            " bank_account : acc.1 {\r\n  money_account: 99\r\n }\r\n}\r\n")


class DiagnoseTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.dir = Path(self._td.name)

    def tearDown(self):
        self._td.cleanup()

    def write(self, name, data):
        p = self.dir / name
        p.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
        return p

    def test_formats(self):
        self.assertEqual(detect_format(b"SiiNunit"), "plaintext_sii")
        self.assertEqual(detect_format(b"BSII...."), "binary_bsii")
        self.assertEqual(detect_format(b"ScsC...."), "encrypted_scsc")
        self.assertEqual(detect_format(b"\xef\xbb\xbfSiiNunit"), "plaintext_sii+bom")
        self.assertEqual(detect_format(b"????"), "unknown")

    def test_good_save(self):
        r = diagnose(self.write("game.sii", GOOD))
        self.assertEqual(r["verdict"], "ok")
        self.assertEqual(r["money_account"]["value"], "4242")
        self.assertEqual(r["line_endings"], "crlf")

    def test_missing_money_account_shows_where_money_lives(self):
        r = diagnose(self.write("game.sii", NO_MONEY))
        self.assertEqual(r["verdict"], "money_account_not_resolved")
        self.assertIn("found 0", r["resolution_error"])
        self.assertEqual(r["bank_fields"]["bank.1"], ["loans"])
        units = [h["unit"] for h in r["money_lines"]]
        self.assertIn("bank_account : acc.1", units)

    def test_encoded_without_decoder(self):
        path = self.write("game.sii", b"BSII\x00\x00\x00\x02binary")
        with mock.patch("companion.save_editor_functional.editor.decoder",
                        side_effect=Exception("scs_tool.exe was not found")):
            r = diagnose(path)
        self.assertEqual(r["verdict"], "cannot_read_encoded_save")
        self.assertIn("g_save_format", r["hint"])
        self.assertFalse(r["decode"]["ok"])

    def test_bom_is_flagged(self):
        r = diagnose(self.write("game.sii", b"\xef\xbb\xbf" + GOOD.encode()))
        self.assertTrue(any("BOM" in w for w in r["warnings"]))

    def test_info_money(self):
        p = self.write("info.sii", "SiiNunit\r\n{\r\n save_container : _nameless.1 {\r\n"
                                   "  info_money_account: 4242\r\n }\r\n}\r\n")
        self.assertEqual(diagnose_info(p)["info_money_account"], "4242")


if __name__ == "__main__":
    unittest.main()
