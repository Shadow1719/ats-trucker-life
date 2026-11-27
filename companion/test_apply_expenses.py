import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from companion import apply_expenses
from companion.apply_expenses import ApplyError, apply_pending, batch_id_for
from companion.expense_engine import ExpenseCategory, ExpenseTransaction
from companion.expense_store import ExpenseStore, ExpenseStoreError
from companion.save_editor_v2 import actuator


def save_text(money: int, *, check_hash: bool = True, job: str = "null") -> bytes:
    """Shape of a real ATS 1.60 save: economy -> bank, company_check_hash, player.current_job."""
    hash_line = "  company_check_hash: 2012436914671832644\r\n" if check_hash else ""
    return ("SiiNunit\r\n{\r\n economy : economy.1 {\r\n  bank: bank.1\r\n" + hash_line + " }\r\n"
            f" bank : bank.1 {{\r\n  money_account: {money}\r\n  other: 1\r\n }}\r\n"
            f" player : player.1 {{\r\n  current_job: {job}\r\n  current_bus_job: null\r\n }}\r\n}}\r\n").encode("utf-8")


def tx(tx_id: str, cents: int, game_time: int = 100, cat=ExpenseCategory.MOTEL) -> ExpenseTransaction:
    return ExpenseTransaction(tx_id, cat, cents, game_time, "test")


class Fixture(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)
        slot = self.root / "profiles" / "abc" / "save" / "autosave"
        slot.mkdir(parents=True)
        self.save = slot / "game.sii"
        self.save.write_bytes(save_text(5000))
        self.store = ExpenseStore(self.root / "expenses.json")

    def tearDown(self):
        self._td.cleanup()

    def money(self) -> int:
        return apply_expenses.read_money(self.save)


class StoreTests(Fixture):
    def test_add_is_idempotent_and_persistent(self):
        self.assertTrue(self.store.add(tx("a", 100)))
        self.assertFalse(self.store.add(tx("a", 999)))
        again = ExpenseStore(self.store.path)
        self.assertEqual(again.transactions()["a"]["amount_cents"], 100)
        self.assertEqual([k for k, _ in again.pending()], ["a"])

    def test_pending_sorted_by_game_time(self):
        self.store.add(tx("late", 1, 300))
        self.store.add(tx("early", 1, 10))
        self.assertEqual([k for k, _ in self.store.pending()], ["early", "late"])

    def test_batch_lifecycle(self):
        self.store.add(tx("a", 100))
        self.store.begin_batch("b1", ["a"], 100, 1, str(self.save))
        self.assertEqual(self.store.pending(), [])
        self.assertEqual(self.store.open_batch()[0], "b1")
        with self.assertRaises(ExpenseStoreError):
            self.store.begin_batch("b2", [], 0, 0, str(self.save))
        self.store.commit_batch("b1", {"ok": True})
        self.assertIsNone(self.store.open_batch())
        self.assertEqual(self.store.transactions()["a"]["status"], "applied")

    def test_cannot_batch_unknown_or_applied(self):
        with self.assertRaises(ExpenseStoreError):
            self.store.begin_batch("b", ["missing"], 1, 1, str(self.save))

    def test_corrupt_store_is_refused(self):
        self.store.path.write_text("{not json", encoding="utf-8")
        with self.assertRaises(ExpenseStoreError):
            ExpenseStore(self.store.path)


class ApplyTests(Fixture):
    def test_nothing_pending(self):
        r = apply_pending(self.store, self.save, assume_game_closed=True)
        self.assertEqual(r.status, "nothing_pending")
        self.assertEqual(r.money_before, 5000)

    def test_dry_run_changes_nothing(self):
        self.store.add(tx("a", 8900))
        before_save = self.save.read_bytes()
        before_store = self.store.path.read_bytes()
        r = apply_pending(self.store, self.save, dry_run=True)
        self.assertEqual((r.status, r.amount_dollars, r.money_after), ("dry_run", 89, 4911))
        self.assertEqual(self.save.read_bytes(), before_save)
        self.assertEqual(self.store.path.read_bytes(), before_store)

    def test_charge_sums_rounds_and_marks_applied(self):
        self.store.add(tx("a", 8900, 100))
        self.store.add(tx("b", 1467, 200, ExpenseCategory.FOOD))
        r = apply_pending(self.store, self.save, assume_game_closed=True)
        self.assertEqual(r.status, "charged")
        self.assertEqual(r.amount_dollars, 104)  # 103.67 -> 104
        self.assertEqual(self.money(), 5000 - 104)
        self.assertEqual(r.batch_id, batch_id_for(["a", "b"]))
        self.assertTrue(all(v["status"] == "applied" for v in self.store.transactions().values()))
        journal = actuator._load_ledger(self.save)
        self.assertEqual(journal["transactions"][r.batch_id]["status"], "committed")
        # Plaintext, money changed, company_check_hash dropped, nothing else.
        self.assertEqual(self.save.read_bytes(), save_text(4896, check_hash=False))
        second = apply_pending(self.store, self.save, assume_game_closed=True)
        self.assertEqual(second.status, "nothing_pending")
        self.assertEqual(self.money(), 4896)

    def test_below_one_dollar_stays_pending(self):
        self.store.add(tx("tiny", 40))
        r = apply_pending(self.store, self.save, assume_game_closed=True)
        self.assertEqual(r.status, "below_one_dollar")
        self.assertEqual(len(self.store.pending()), 1)
        self.assertEqual(self.money(), 5000)

    def test_insufficient_money_keeps_batch_open_and_resumes(self):
        self.store.add(tx("big", 600000))
        with self.assertRaisesRegex(ApplyError, "stays open"):
            apply_pending(self.store, self.save, assume_game_closed=True)
        self.assertEqual(self.money(), 5000)
        batch_id, batch = self.store.open_batch()
        self.save.write_bytes(save_text(10000))  # player earned money meanwhile
        self.store.add(tx("later", 100))  # must NOT join the open batch
        r = apply_pending(self.store, self.save, assume_game_closed=True)
        self.assertEqual((r.status, r.batch_id, r.amount_dollars), ("charged", batch_id, 6000))
        self.assertEqual(self.money(), 4000)
        self.assertEqual([k for k, _ in self.store.pending()], ["later"])

    def test_crash_after_actuator_commit_is_recovered_from_journal(self):
        self.store.add(tx("a", 5000))
        bid = batch_id_for(["a"])
        self.store.begin_batch(bid, ["a"], 5000, 50, str(self.save))
        actuator.charge_money(self.save, 50, bid)  # simulated crash before commit_batch
        r = apply_pending(self.store, self.save, assume_game_closed=True)
        self.assertEqual(r.status, "confirmed_from_journal")
        self.assertEqual(self.money(), 4950)  # charged exactly once
        self.assertIsNone(self.store.open_batch())

    def test_open_batch_for_other_save_is_refused(self):
        other = self.root / "other" / "game.sii"
        other.parent.mkdir()
        other.write_bytes(save_text(1))
        self.store.add(tx("a", 100))
        self.store.begin_batch("x", ["a"], 100, 1, str(other))
        with self.assertRaisesRegex(ApplyError, "another save"):
            apply_pending(self.store, self.save, assume_game_closed=True)

    def test_refuses_wrong_file_and_encoded_save(self):
        info = self.save.with_name("info.sii")
        info.write_bytes(save_text(1))
        self.store.add(tx("a", 100))
        with self.assertRaisesRegex(ApplyError, "game.sii"):
            apply_pending(self.store, info, assume_game_closed=True)
        self.save.write_bytes(b"BSII\x00\x01binary")
        with self.assertRaisesRegex(ApplyError, "g_save_format"):
            apply_pending(self.store, self.save, assume_game_closed=True)

    def test_active_delivery_blocks_apply_and_dry_run(self):
        self.save.write_bytes(save_text(5000, job="_nameless.1a2.b3c4"))
        self.store.add(tx("a", 100))
        for dry in (True, False):
            with self.assertRaisesRegex(ApplyError, "active delivery"):
                apply_pending(self.store, self.save, dry_run=dry, assume_game_closed=True)
        self.assertEqual(self.save.read_bytes(), save_text(5000, job="_nameless.1a2.b3c4"))
        self.assertIsNone(self.store.open_batch())

    def test_running_game_blocks_apply(self):
        self.store.add(tx("a", 100))
        with mock.patch.object(apply_expenses, "running_game_processes", return_value=["amtrucks.exe"]):
            with self.assertRaisesRegex(ApplyError, "Close the game"):
                apply_pending(self.store, self.save)
        self.assertEqual(self.money(), 5000)
        self.assertIsNone(self.store.open_batch())

    def test_process_check_failure_blocks_apply(self):
        self.store.add(tx("a", 100))
        with mock.patch.object(apply_expenses, "running_game_processes", side_effect=ApplyError("no tasklist")):
            with self.assertRaises(ApplyError):
                apply_pending(self.store, self.save)
        self.assertEqual(self.money(), 5000)

    def test_tasklist_parsing(self):
        out = '"System","4","Services","0","24 K"\r\n"amtrucks.exe","1234","Console","1","4,000,000 K"\r\n'
        done = subprocess.CompletedProcess([], 0, stdout=out, stderr="")
        with mock.patch.object(apply_expenses.os, "name", "nt"), \
             mock.patch.object(apply_expenses.subprocess, "run", return_value=done):
            self.assertEqual(apply_expenses.running_game_processes(), ["amtrucks.exe"])


if __name__ == "__main__":
    unittest.main()
