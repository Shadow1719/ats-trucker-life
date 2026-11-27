import contextlib
import io
import json
import os
import tempfile
import unittest

from .debug.save_editor import SaveEditError
from .debug import money_actuator
from .save_format import BINARY, COMPRESSED, PLAINTEXT, UnsupportedSaveFormatError


SAMPLE = (
    "SiiNunit\n"
    "{\n"
    " economy : eco.1 {\n"
    "  money_account: 1000\n"
    "  bank_asset: 0\n"
    " }\n"
    "}\n"
)


def _write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def _game_sii_path(tmp: str) -> str:
    # Mirrors the real profiles/<id>/save/<slot>/game.sii layout so
    # save_format.classify_save_path resolves it as a save_slot, not profile.
    return os.path.join(tmp, "profiles", "PID", "save", "autosave", "game.sii")


class ReadMoneyBalanceTests(unittest.TestCase):
    def test_reads_current_value_and_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _game_sii_path(tmp)
            _write(path, SAMPLE)

            balance = money_actuator.read_money_balance(path)

            self.assertEqual(balance.current_value, 1000)
            self.assertEqual(balance.unit_id, "eco.1")
            self.assertEqual(balance.detected_format, PLAINTEXT)
            self.assertEqual(balance.save_slot.kind, "save_slot")
            self.assertEqual(balance.save_slot.slot_id, "autosave")

    def test_refuses_profile_sii(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "profiles", "PID", "profile.sii")
            _write(path, SAMPLE)

            with self.assertRaises(SaveEditError) as ctx:
                money_actuator.read_money_balance(path)
            self.assertIn("profile.sii", str(ctx.exception))

    def test_refuses_binary_bsii(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _game_sii_path(tmp)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as handle:
                handle.write(b"BSII" + b"\x00" * 32)

            with self.assertRaises(UnsupportedSaveFormatError) as ctx:
                money_actuator.read_money_balance(path)
            self.assertEqual(ctx.exception.detected_format, BINARY)

    def test_refuses_compressed_scsc(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _game_sii_path(tmp)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as handle:
                handle.write(b"ScsC" + b"\x00" * 32)

            with self.assertRaises(UnsupportedSaveFormatError) as ctx:
                money_actuator.read_money_balance(path)
            self.assertEqual(ctx.exception.detected_format, COMPRESSED)

    def test_missing_attribute_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _game_sii_path(tmp)
            _write(path, "SiiNunit\n{\n economy : eco.1 {\n  bank_asset: 0\n }\n}\n")

            with self.assertRaises(SaveEditError):
                money_actuator.read_money_balance(path)


class PlanMoneyDeltaTests(unittest.TestCase):
    def test_positive_delta_plan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _game_sii_path(tmp)
            _write(path, SAMPLE)

            plan = money_actuator.plan_money_delta(path, 500)

            self.assertEqual(plan.balance.current_value, 1000)
            self.assertEqual(plan.target_value, 1500)
            self.assertIn("-  money_account: 1000", plan.diff)
            self.assertIn("+  money_account: 1500", plan.diff)
            # Dry planning must never touch disk.
            with open(path, "r", encoding="utf-8") as handle:
                self.assertEqual(handle.read(), SAMPLE)
            self.assertFalse(os.path.exists(path + ".bak"))

    def test_negative_delta_plan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _game_sii_path(tmp)
            _write(path, SAMPLE)

            plan = money_actuator.plan_money_delta(path, -400)

            self.assertEqual(plan.target_value, 600)

    def test_rejects_delta_that_would_go_negative(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _game_sii_path(tmp)
            _write(path, SAMPLE)

            with self.assertRaises(SaveEditError):
                money_actuator.plan_money_delta(path, -5000)


class ApplyMoneyDeltaTests(unittest.TestCase):
    def test_writes_backup_and_verifies_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _game_sii_path(tmp)
            output_path = os.path.join(tmp, "game.written.sii")
            _write(path, SAMPLE)

            result = money_actuator.apply_money_delta(path, 2500, output_path=output_path)

            self.assertEqual(result.verified_value, 3500)
            self.assertEqual(result.output_path, output_path)
            self.assertTrue(os.path.exists(result.backup_path))

            # Backup captures the pre-write state.
            with open(result.backup_path, "r", encoding="utf-8") as handle:
                self.assertEqual(handle.read(), SAMPLE)

            # Input itself is untouched (output != input).
            with open(path, "r", encoding="utf-8") as handle:
                self.assertEqual(handle.read(), SAMPLE)

            # Output holds the new value, independently re-readable.
            reread = money_actuator.read_money_balance(output_path)
            self.assertEqual(reread.current_value, 3500)

    def test_requires_explicit_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _game_sii_path(tmp)
            _write(path, SAMPLE)

            with self.assertRaises(SaveEditError):
                money_actuator.apply_money_delta(path, 100, output_path="")

    def test_refuses_in_place_overwrite_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _game_sii_path(tmp)
            _write(path, SAMPLE)

            with self.assertRaises(SaveEditError):
                money_actuator.apply_money_delta(path, 100, output_path=path)

            with open(path, "r", encoding="utf-8") as handle:
                self.assertEqual(handle.read(), SAMPLE)
            self.assertFalse(os.path.exists(path + ".bak"))

    def test_allows_in_place_overwrite_when_opted_in_and_still_backs_up(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _game_sii_path(tmp)
            _write(path, SAMPLE)

            result = money_actuator.apply_money_delta(
                path, -1000, output_path=path, allow_overwrite_input=True
            )

            self.assertEqual(result.verified_value, 0)
            with open(path, "r", encoding="utf-8") as handle:
                self.assertIn("money_account: 0", handle.read())
            with open(result.backup_path, "r", encoding="utf-8") as handle:
                self.assertIn("money_account: 1000", handle.read())

    def test_refuses_profile_sii_before_any_write(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "profiles", "PID", "profile.sii")
            output_path = os.path.join(tmp, "out.sii")
            _write(path, SAMPLE)

            with self.assertRaises(SaveEditError):
                money_actuator.apply_money_delta(path, 100, output_path=output_path)

            self.assertFalse(os.path.exists(output_path))
            self.assertFalse(os.path.exists(path + ".bak"))


class MoneyActuatorCliTests(unittest.TestCase):
    def test_dry_run_never_writes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _game_sii_path(tmp)
            _write(path, SAMPLE)

            exit_code = money_actuator.main(
                ["--input", path, "--delta", "500", "--dry-run"]
            )

            self.assertEqual(exit_code, 0)
            with open(path, "r", encoding="utf-8") as handle:
                self.assertEqual(handle.read(), SAMPLE)
            self.assertFalse(os.path.exists(path + ".bak"))

    def test_apply_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _game_sii_path(tmp)
            output_path = os.path.join(tmp, "game.written.sii")
            _write(path, SAMPLE)

            exit_code = money_actuator.main(
                ["--input", path, "--output", output_path, "--delta", "-250"]
            )

            self.assertEqual(exit_code, 0)
            with open(output_path, "r", encoding="utf-8") as handle:
                self.assertIn("money_account: 750", handle.read())

    def test_negative_result_reports_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _game_sii_path(tmp)
            output_path = os.path.join(tmp, "out.sii")
            _write(path, SAMPLE)

            exit_code = money_actuator.main(
                ["--input", path, "--output", output_path, "--delta", "-99999"]
            )

            self.assertEqual(exit_code, 2)
            self.assertFalse(os.path.exists(output_path))

    def test_missing_output_without_dry_run_reports_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _game_sii_path(tmp)
            _write(path, SAMPLE)

            exit_code = money_actuator.main(["--input", path, "--delta", "1"])

            self.assertEqual(exit_code, 2)


class PlanMoneySetTests(unittest.TestCase):
    def test_set_plan_computes_delta_from_current_value(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _game_sii_path(tmp)
            _write(path, SAMPLE)

            plan = money_actuator.plan_money_set(path, 500000)

            self.assertEqual(plan.operation, "set")
            self.assertEqual(plan.balance.current_value, 1000)
            self.assertEqual(plan.target_value, 500000)
            self.assertEqual(plan.delta, 499000)
            self.assertIn("+  money_account: 500000", plan.diff)

    def test_rejects_negative_amount(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _game_sii_path(tmp)
            _write(path, SAMPLE)

            with self.assertRaises(SaveEditError):
                money_actuator.plan_money_set(path, -1)


class ApplyMoneySetTests(unittest.TestCase):
    def test_writes_backup_and_verifies_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _game_sii_path(tmp)
            output_path = os.path.join(tmp, "game.written.sii")
            _write(path, SAMPLE)

            result = money_actuator.apply_money_set(path, 750000, output_path=output_path)

            self.assertEqual(result.plan.operation, "set")
            self.assertEqual(result.verified_value, 750000)
            self.assertTrue(os.path.exists(result.backup_path))
            with open(result.backup_path, "r", encoding="utf-8") as handle:
                self.assertEqual(handle.read(), SAMPLE)

    def test_atomic_write_leaves_no_temp_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _game_sii_path(tmp)
            _write(path, SAMPLE)

            # Overwrite in place so the backup and the output share the
            # same directory as the input, keeping the leftover-file check
            # below exact.
            money_actuator.apply_money_set(
                path, 42, output_path=path, allow_overwrite_input=True
            )

            leftover = [
                name
                for name in os.listdir(os.path.dirname(path))
                if name not in ("game.sii", "game.sii.bak")
            ]
            self.assertEqual(leftover, [])


class MoneyActuatorReadCliTests(unittest.TestCase):
    def test_read_only_never_writes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _game_sii_path(tmp)
            _write(path, SAMPLE)

            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                exit_code = money_actuator.main(["--input", path])

            self.assertEqual(exit_code, 0)
            self.assertIn("1000", stdout.getvalue())
            with open(path, "r", encoding="utf-8") as handle:
                self.assertEqual(handle.read(), SAMPLE)
            self.assertFalse(os.path.exists(path + ".bak"))

    def test_set_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _game_sii_path(tmp)
            output_path = os.path.join(tmp, "game.written.sii")
            _write(path, SAMPLE)

            exit_code = money_actuator.main(
                ["--input", path, "--output", output_path, "--set", "12345"]
            )

            self.assertEqual(exit_code, 0)
            with open(output_path, "r", encoding="utf-8") as handle:
                self.assertIn("money_account: 12345", handle.read())

    def test_delta_and_set_are_mutually_exclusive(self) -> None:
        with self.assertRaises(SystemExit):
            money_actuator.main(["--input", "in.sii", "--delta", "1", "--set", "2"])


class MoneyActuatorJsonCliTests(unittest.TestCase):
    def test_read_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _game_sii_path(tmp)
            _write(path, SAMPLE)

            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                exit_code = money_actuator.main(["--input", path, "--json"])

            self.assertEqual(exit_code, 0)
            payload = json.loads(stdout.getvalue())
            self.assertEqual(payload["ok"], True)
            self.assertEqual(payload["operation"], "read")
            self.assertEqual(payload["current_value"], 1000)

    def test_dry_run_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _game_sii_path(tmp)
            _write(path, SAMPLE)

            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                exit_code = money_actuator.main(
                    ["--input", path, "--delta", "500", "--dry-run", "--json"]
                )

            self.assertEqual(exit_code, 0)
            payload = json.loads(stdout.getvalue())
            self.assertEqual(payload["ok"], True)
            self.assertTrue(payload["dry_run"])
            self.assertEqual(payload["operation"], "delta")
            self.assertEqual(payload["target_value"], 1500)
            with open(path, "r", encoding="utf-8") as handle:
                self.assertEqual(handle.read(), SAMPLE)

    def test_apply_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _game_sii_path(tmp)
            output_path = os.path.join(tmp, "game.written.sii")
            _write(path, SAMPLE)

            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                exit_code = money_actuator.main(
                    ["--input", path, "--output", output_path, "--delta", "500", "--json"]
                )

            self.assertEqual(exit_code, 0)
            payload = json.loads(stdout.getvalue())
            self.assertEqual(payload["ok"], True)
            self.assertTrue(payload["verified"])
            self.assertEqual(payload["new_value"], 1500)
            self.assertEqual(payload["output_path"], output_path)
            self.assertTrue(os.path.exists(payload["backup_path"]))

    def test_error_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _game_sii_path(tmp)
            output_path = os.path.join(tmp, "out.sii")
            _write(path, SAMPLE)

            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                exit_code = money_actuator.main(
                    ["--input", path, "--output", output_path, "--delta", "-99999", "--json"]
                )

            self.assertEqual(exit_code, 2)
            payload = json.loads(stdout.getvalue())
            self.assertEqual(payload["ok"], False)
            self.assertIn("error", payload)


if __name__ == "__main__":
    unittest.main()
