import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from companion.save_editor_v2 import actuator
from companion.save_editor_v2.actuator import charge_money
from companion.save_editor_functional.parser import Document, SaveEditorError


SAMPLE = """SiiNunit\r
{\r
 economy : economy.1 {\r
  bank: bank.1\r
  future_unknown_field: "must survive"\r
 }\r
 bank : bank.1 {\r
  money_account: 100\r
  unknown_attribute: 123\r
 }\r
 future_block : future.1 {\r
  arbitrary: "must survive"\r
 }\r
}\r
"""


def write_save(path: Path, text: str = SAMPLE) -> bytes:
    raw = text.encode("utf-8")
    path.write_bytes(raw)
    return raw


class ActuatorTests(unittest.TestCase):
    def test_charge_is_exact_byte_splice_and_preserves_crlf(self):
        with tempfile.TemporaryDirectory() as td:
            save = Path(td) / "game.sii"
            original = write_save(save)
            result = charge_money(save, 37, "fuel-001")
            output = save.read_bytes()

            self.assertEqual(result["old_money"], 100)
            self.assertEqual(result["new_money"], 63)
            self.assertEqual(output.count(b"money_account:"), 1)
            self.assertIn(b"future_unknown_field: " + b'"must survive"', output)
            self.assertIn(b"unknown_attribute: 123", output)
            self.assertIn(b"future_block : future.1 {", output)
            self.assertEqual(output.replace(b"money_account: 100", b"money_account: 63"), output)

            text = original.decode("utf-8")
            doc = Document.parse(text)
            _, field = doc.money_account()
            line = text.splitlines(keepends=True)[field.line]
            marker = "money_account:"
            start = sum(len(x.encode("utf-8")) for x in text.splitlines(keepends=True)[:field.line])
            start += line.encode("utf-8").index(marker.encode()) + len(marker)
            while original[start:start + 1] in (b" ", b"\t"):
                start += 1
            end = start
            while end < len(original) and original[end:end + 1] in b"+-0123456789":
                end += 1
            expected = original[:start] + b"63" + original[end:]
            self.assertEqual(output, expected)

    def test_duplicate_transaction_is_idempotent(self):
        with tempfile.TemporaryDirectory() as td:
            save = Path(td) / "game.sii"
            write_save(save)
            first = charge_money(save, 37, "same-event")
            second = charge_money(save, 37, "same-event")
            self.assertEqual(first["new_money"], 63)
            self.assertTrue(second["idempotent"])
            self.assertEqual(int(Document.parse(save.read_bytes().decode()).money_account()[1].value), 63)

    def test_reusing_transaction_id_with_different_amount_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            save = Path(td) / "game.sii"
            write_save(save)
            charge_money(save, 37, "same-event")
            before = save.read_bytes()
            with self.assertRaises(SaveEditorError):
                charge_money(save, 38, "same-event")
            self.assertEqual(save.read_bytes(), before)

    def test_pending_before_write_retries_only_from_matching_hash(self):
        with tempfile.TemporaryDirectory() as td:
            save = Path(td) / "game.sii"
            before = write_save(save)
            after = before.replace(b"money_account: 100", b"money_account: 63")
            ledger = Path(str(save) + ".ats-expenses-ledger.json")
            ledger.write_text(json.dumps({
                "version": 1,
                "transactions": {
                    "pending": {
                        "status": "pending",
                        "save_identity": str(save.resolve()).casefold(),
                        "amount": 37,
                        "before_money": 100,
                        "after_money": 63,
                        "before_hash": hashlib.sha256(before).hexdigest(),
                        "after_hash": hashlib.sha256(after).hexdigest(),
                    }
                },
            }), encoding="utf-8")
            result = charge_money(save, 37, "pending")
            self.assertEqual(result["new_money"], 63)
            self.assertFalse(result["idempotent"])

    def test_pending_after_write_is_committed_from_result_hash(self):
        with tempfile.TemporaryDirectory() as td:
            save = Path(td) / "game.sii"
            before = write_save(save)
            after = before.replace(b"money_account: 100", b"money_account: 63")
            save.write_bytes(after)
            ledger = Path(str(save) + ".ats-expenses-ledger.json")
            ledger.write_text(json.dumps({
                "version": 1,
                "transactions": {
                    "crashed": {
                        "status": "pending",
                        "save_identity": str(save.resolve()).casefold(),
                        "amount": 37,
                        "before_money": 100,
                        "after_money": 63,
                        "before_hash": hashlib.sha256(before).hexdigest(),
                        "after_hash": hashlib.sha256(after).hexdigest(),
                    }
                },
            }), encoding="utf-8")
            result = charge_money(save, 37, "crashed")
            self.assertTrue(result["idempotent"])
            data = json.loads(ledger.read_text(encoding="utf-8"))
            self.assertEqual(data["transactions"]["crashed"]["status"], "committed")

    def test_pending_with_neither_hash_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            save = Path(td) / "game.sii"
            before = write_save(save)
            altered = before.replace(b"money_account: 100", b"money_account: 62")
            save.write_bytes(altered)
            ledger = Path(str(save) + ".ats-expenses-ledger.json")
            ledger.write_text(json.dumps({
                "version": 1,
                "transactions": {
                    "broken": {
                        "status": "pending",
                        "save_identity": str(save.resolve()).casefold(),
                        "amount": 37,
                        "before_money": 100,
                        "after_money": 63,
                        "before_hash": hashlib.sha256(before).hexdigest(),
                        "after_hash": hashlib.sha256(before.replace(b"money_account: 100", b"money_account: 63")).hexdigest(),
                    }
                },
            }), encoding="utf-8")
            with self.assertRaises(SaveEditorError):
                charge_money(save, 37, "broken")
            self.assertEqual(save.read_bytes(), altered)

    def test_backup_is_create_exclusive_and_matches_before_hash(self):
        with tempfile.TemporaryDirectory() as td:
            save = Path(td) / "game.sii"
            original = write_save(save)
            charge_money(save, 37, "backup-event")
            backup = Path(str(save) + ".backup-event.bak")
            self.assertEqual(backup.read_bytes(), original)
            save.write_bytes(original)
            with self.assertRaises(SaveEditorError):
                charge_money(save, 37, "backup-event")

    def test_insufficient_money_does_not_modify_save(self):
        with tempfile.TemporaryDirectory() as td:
            save = Path(td) / "game.sii"
            original = write_save(save)
            with self.assertRaises(SaveEditorError):
                charge_money(save, 101, "too-much")
            self.assertEqual(save.read_bytes(), original)

    def test_zero_and_negative_amount_fail(self):
        with tempfile.TemporaryDirectory() as td:
            save = Path(td) / "game.sii"
            original = write_save(save)
            for amount in (0, -1):
                with self.assertRaises(SaveEditorError):
                    charge_money(save, amount, f"bad-{amount}")
                self.assertEqual(save.read_bytes(), original)

    def test_ambiguous_bank_fails_without_write(self):
        with tempfile.TemporaryDirectory() as td:
            save = Path(td) / "game.sii"
            raw = SAMPLE.replace(
                " bank : bank.1 {\r",
                " bank : bank.1 {\r  money_account: 99\r",
            ).encode()
            save.write_bytes(raw)
            with self.assertRaises(SaveEditorError):
                charge_money(save, 1, "ambiguous")
            self.assertEqual(save.read_bytes(), raw)

    def test_non_integer_money_fails_without_write(self):
        with tempfile.TemporaryDirectory() as td:
            save = Path(td) / "game.sii"
            raw = SAMPLE.replace("money_account: 100", "money_account: nope").encode()
            save.write_bytes(raw)
            with self.assertRaises(SaveEditorError):
                charge_money(save, 1, "bad-int")
            self.assertEqual(save.read_bytes(), raw)

    def test_duplicate_economy_fails_without_write(self):
        with tempfile.TemporaryDirectory() as td:
            save = Path(td) / "game.sii"
            raw = (SAMPLE + SAMPLE).encode()
            save.write_bytes(raw)
            with self.assertRaises(SaveEditorError):
                charge_money(save, 1, "duplicate-economy")
            self.assertEqual(save.read_bytes(), raw)

    def test_encoded_magic_is_refused(self):
        with tempfile.TemporaryDirectory() as td:
            save = Path(td) / "game.sii"
            for magic in (b"ScsC", b"BSII"):
                raw = magic + b"\x00\x01not-a-text-save"
                save.write_bytes(raw)
                with self.assertRaises(SaveEditorError):
                    charge_money(save, 1, "encoded-" + magic.decode())
                self.assertEqual(save.read_bytes(), raw)

    def test_staleness_hash_guard_aborts_before_replace(self):
        with tempfile.TemporaryDirectory() as td:
            save = Path(td) / "game.sii"
            original = write_save(save)
            changed = original.replace(b"future_unknown_field: " + b'"must survive"', b"future_unknown_field: " + b'"changed"')
            real_read = actuator._last_moment_staleness_check

            def stale(path, expected):
                path.write_bytes(changed)
                return real_read(path, expected)

            with mock.patch.object(actuator, "_last_moment_staleness_check", side_effect=stale):
                with self.assertRaises(SaveEditorError):
                    charge_money(save, 37, "stale")
            self.assertEqual(save.read_bytes(), changed)

    def test_locked_replace_keeps_save_and_pending(self):
        with tempfile.TemporaryDirectory() as td:
            save = Path(td) / "game.sii"
            original = write_save(save)
            real_replace = os.replace

            # Lock only the save itself. The pending journal entry must still be
            # written first; blocking every os.replace made the test fail before
            # reaching the save replacement it is meant to exercise.
            def locked_save(src, dst):
                if Path(dst) == save:
                    raise PermissionError("locked")
                return real_replace(src, dst)

            with mock.patch.object(actuator.os, "replace", side_effect=locked_save):
                with self.assertRaises(SaveEditorError) as ctx:
                    charge_money(save, 37, "locked")
            self.assertIn("transaction remains pending", str(ctx.exception))
            self.assertEqual(save.read_bytes(), original)
            ledger = json.loads(Path(str(save) + ".ats-expenses-ledger.json").read_text(encoding="utf-8"))
            self.assertEqual(ledger["transactions"]["locked"]["status"], "pending")

    def test_ledger_is_atomic(self):
        with tempfile.TemporaryDirectory() as td:
            save = Path(td) / "game.sii"
            write_save(save)
            original_atomic = actuator._atomic_json_write
            calls = []

            def wrapped(path, value):
                calls.append(path)
                return original_atomic(path, value)

            with mock.patch.object(actuator, "_atomic_json_write", side_effect=wrapped):
                charge_money(save, 37, "atomic")
            self.assertGreaterEqual(len(calls), 2)

    @unittest.skipUnless(os.name == "nt", "Windows-specific")
    def test_windows_replace_failure_keeps_save_and_pending(self):
        with tempfile.TemporaryDirectory() as td:
            save = Path(td) / "game.sii"
            original = write_save(save)
            with mock.patch.object(actuator.os, "replace", side_effect=PermissionError("locked")):
                with self.assertRaises(SaveEditorError):
                    charge_money(save, 37, "windows-replace-failure")
            self.assertEqual(save.read_bytes(), original)
            ledger = json.loads(
                Path(str(save) + ".ats-expenses-ledger.json").read_text(encoding="utf-8")
            )
            self.assertEqual(
                ledger["transactions"]["windows-replace-failure"]["status"], "pending"
            )


if __name__ == "__main__":
    unittest.main()
