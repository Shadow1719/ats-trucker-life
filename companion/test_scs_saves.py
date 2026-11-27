import tempfile
import unittest
from pathlib import Path
from unittest import mock

from companion import scs_container as sc
from companion.apply_expenses import apply_pending, read_money
from companion.expense_engine import ExpenseCategory, ExpenseTransaction
from companion.expense_store import ExpenseStore
from companion.save_editor_functional.parser import SaveEditorError
from companion.save_editor_v2 import actuator
from companion.save_slot_tools import make_test_slots, read_info, update_info

HMAC = bytes(range(32))


def game_plain(money, check_hash=True):
    h = "  company_check_hash: 2012436914671832644\r\n" if check_hash else ""
    return ("SiiNunit\r\n{\r\n economy : economy.1 {\r\n  bank: bank.1\r\n" + h + " }\r\n"
            f" bank : bank.1 {{\r\n  money_account: {money}\r\n  loans: 0\r\n }}\r\n"
            " player : player.1 {\r\n  current_job: null\r\n  current_bus_job: null\r\n }\r\n}\r\n").encode()


def info_plain(name, money):
    return ("SiiNunit\r\n{\r\nsave_container : _nameless.1 {\r\n"
            f' name: "{name}"\r\n time: 8238\r\n info_money_account: {money}\r\n}}\r\n}}\r\n').encode()


def scsc(payload):
    return sc.encode(payload, hmac=HMAC, iv=sc.derive_iv("fixture"))


class Base(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)
        self.saves = self.root / "profiles" / "p" / "save"
        self.slot = self.saves / "7"
        self.slot.mkdir(parents=True)
        (self.slot / "game.sii").write_bytes(scsc(game_plain(2868)))
        (self.slot / "info.sii").write_bytes(scsc(info_plain("ADE test 2", 2868)))
        (self.slot / "preview.tobj").write_bytes(b"x")

    def tearDown(self):
        self._td.cleanup()


class ActuatorScsTests(Base):
    def test_charge_keeps_container_and_hmac(self):
        save = self.slot / "game.sii"
        before = save.read_bytes()
        r = actuator.charge_money(save, 100, "t1")
        self.assertEqual((r["old_money"], r["new_money"], r["output_format"]), (2868, 2768, "scsc_plaintext_sii"))
        out = save.read_bytes()
        self.assertTrue(sc.is_scsc(out))
        self.assertEqual(out[4:36], HMAC)
        self.assertEqual(sc.decode(out)[0], game_plain(2768))
        self.assertEqual(Path(r["backup"]).read_bytes(), before)
        self.assertEqual(actuator.charge_money(save, 100, "t1")["status"], "already_committed")
        self.assertEqual(read_money(save), 2768)

    def test_plaintext_only_on_request(self):
        save = self.slot / "game.sii"
        r = actuator.charge_money(save, 100, "t1", write_format="plaintext")
        self.assertEqual(r["output_format"], "plaintext_sii")
        self.assertEqual(save.read_bytes(), game_plain(2768))

    def test_retry_after_failed_replace_is_byte_identical(self):
        save = self.slot / "game.sii"
        real_replace = actuator.os.replace

        def locked(src, dst):
            if Path(dst) == save:
                raise PermissionError("locked")
            return real_replace(src, dst)

        with mock.patch.object(actuator.os, "replace", side_effect=locked):
            with self.assertRaises(SaveEditorError):
                actuator.charge_money(save, 100, "t1")
        pending = actuator._load_ledger(save)["transactions"]["t1"]
        self.assertEqual(pending["status"], "pending")
        r = actuator.charge_money(save, 100, "t1")   # deterministic IV -> same after_hash
        self.assertEqual(r["status"], "charged")
        self.assertEqual(actuator._sha256(save.read_bytes()), pending["after_hash"])

    def test_binary_payload_is_refused(self):
        save = self.slot / "game.sii"
        save.write_bytes(scsc(b"BSII\x00\x00\x00\x03binary"))
        with self.assertRaisesRegex(SaveEditorError, "binary_bsii"):
            actuator.charge_money(save, 1, "t")

    def test_bad_write_format(self):
        with self.assertRaises(SaveEditorError):
            actuator.charge_money(self.slot / "game.sii", 1, "t", write_format="bsii")


class InfoAndSlotTests(Base):
    def test_update_info_both_formats(self):
        info = self.slot / "info.sii"
        self.assertEqual(read_info(info), {"time": 8238, "format": "scsc_plaintext_sii", "name": "ADE test 2", "info_money_account": 2868})
        r = update_info(info, money=2768, name="Renamed")
        self.assertEqual((r["format"], r["name"], r["info_money_account"]), ("scsc_plaintext_sii", "Renamed", 2768))
        self.assertIn(b"time: 8238", sc.decode(info.read_bytes())[0])
        r = update_info(info, money=1, write_format="plaintext")
        self.assertEqual(r["format"], "plaintext_sii")
        with self.assertRaises(SaveEditorError):
            update_info(info, name='bad"name')

    def test_make_test_slots(self):
        src_game = (self.slot / "game.sii").read_bytes()
        src_info = (self.slot / "info.sii").read_bytes()
        (self.saves / "12").mkdir()
        res = make_test_slots(self.slot / "game.sii", amount=100, artifacts_root=self.root / "data")
        self.assertEqual((self.slot / "game.sii").read_bytes(), src_game)   # source never written
        self.assertEqual((self.slot / "info.sii").read_bytes(), src_info)
        enc, txt = res["slots"]
        self.assertEqual((Path(enc["slot"]).name, Path(txt["slot"]).name), ("13", "14"))
        self.assertTrue(sc.is_scsc((Path(enc["slot"]) / "game.sii").read_bytes()))
        self.assertTrue((Path(txt["slot"]) / "game.sii").read_bytes().startswith(b"SiiNunit"))
        for s, name in ((enc, "ADE test ENC"), (txt, "ADE test TXT")):
            slot = Path(s["slot"])
            self.assertEqual(read_money(slot / "game.sii"), 2768)
            self.assertEqual(read_info(slot / "info.sii")["name"], name)
            self.assertEqual(sorted(p.name for p in slot.iterdir()), ["game.sii", "info.sii", "preview.tobj"])
            self.assertEqual(len(s["moved_out_of_slot"]), 2)


class ApplyScsTests(Base):
    def test_apply_on_encrypted_save_writes_loadable_plaintext(self):
        store = ExpenseStore(self.root / "expenses.json")
        store.add(ExpenseTransaction("food:1:-:r", ExpenseCategory.FOOD, 1859, 1, "Meal"))
        store.add(ExpenseTransaction("commodities:2:-:r", ExpenseCategory.COMMODITIES, 1526, 2, "Snacks"))
        r = apply_pending(store, self.slot / "game.sii", assume_game_closed=True)
        self.assertEqual((r.status, r.amount_dollars, r.money_after), ("charged", 34, 2834))
        # ATS 1.60 accepts this combination (verified in game): plaintext, hash dropped.
        self.assertEqual((self.slot / "game.sii").read_bytes(), game_plain(2834, check_hash=False))
        self.assertIs(r.actuator["dropped_company_check_hash"], True)
        self.assertEqual(r.actuator["info_sii"]["info_money_account"], 2834)
        self.assertEqual(read_info(self.slot / "info.sii")["format"], "plaintext_sii")


if __name__ == "__main__":
    unittest.main()
