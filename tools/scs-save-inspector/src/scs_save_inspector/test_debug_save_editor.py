import os
import tempfile
import unittest

from .debug import money_setter
from .debug.save_editor import (
    SaveEditError,
    atomic_write_text,
    edit_save_file,
    set_attribute,
    set_money,
)


SAMPLE = (
    "SiiNunit\n"
    "{\n"
    " economy : eco.1 {\n"
    "  money_account: 1000\n"
    "  bank_asset: 0\n"
    " }\n"
    "}\n"
)


class SetMoneyTests(unittest.TestCase):
    def test_replaces_existing_attribute(self) -> None:
        new_text, result = set_money(SAMPLE, 500000)
        self.assertIn("money_account: 500000", new_text)
        self.assertNotIn("money_account: 1000", new_text)
        self.assertIn("bank_asset: 0", new_text)  # sibling attribute untouched
        self.assertEqual(result.old_value, "1000")
        self.assertEqual(result.new_value, "500000")
        self.assertEqual(result.unit_id, "eco.1")

    def test_inserts_missing_attribute(self) -> None:
        new_text, result = set_attribute(
            SAMPLE, unit_type="economy", attribute="new_field", value="7"
        )
        self.assertIn("new_field: 7", new_text)
        self.assertIsNone(result.old_value)

    def test_rejects_negative_amount(self) -> None:
        with self.assertRaises(SaveEditError):
            set_money(SAMPLE, -1)

    def test_missing_unit_raises(self) -> None:
        with self.assertRaises(SaveEditError):
            set_money("SiiNunit\n{\n}\n", 100)

    def test_ambiguous_unit_requires_explicit_id(self) -> None:
        text = (
            "SiiNunit\n{\n"
            " economy : eco.1 {\n  money_account: 1\n }\n"
            " economy : eco.2 {\n  money_account: 2\n }\n"
            "}\n"
        )
        with self.assertRaises(SaveEditError):
            set_money(text, 5)
        new_text, result = set_money(text, 5, unit_id="eco.2")
        self.assertEqual(result.unit_id, "eco.2")
        self.assertIn("money_account: 5", new_text)
        self.assertIn("money_account: 1", new_text)  # eco.1 untouched


class EditSaveFileTests(unittest.TestCase):
    def test_requires_explicit_output(self) -> None:
        with self.assertRaises(SaveEditError):
            edit_save_file("in.sii", "", apply=lambda text: set_money(text, 1))

    def test_refuses_in_place_overwrite_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "save.sii")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(SAMPLE)
            with self.assertRaises(SaveEditError):
                edit_save_file(path, path, apply=lambda text: set_money(text, 1))
            with open(path, "r", encoding="utf-8") as handle:
                self.assertEqual(handle.read(), SAMPLE)  # untouched after refusal

    def test_allows_in_place_overwrite_when_opted_in(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "save.sii")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(SAMPLE)
            result = edit_save_file(
                path,
                path,
                apply=lambda text: set_money(text, 42),
                allow_overwrite_input=True,
            )
            self.assertEqual(result.output_path, path)
            with open(path, "r", encoding="utf-8") as handle:
                self.assertIn("money_account: 42", handle.read())

    def test_writes_output_and_backup_without_touching_input(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            input_path = os.path.join(tmp, "save.sii")
            output_path = os.path.join(tmp, "save.debug.sii")
            with open(input_path, "w", encoding="utf-8") as handle:
                handle.write(SAMPLE)

            result = edit_save_file(
                input_path,
                output_path,
                apply=lambda text: set_money(text, 250000),
                backup=True,
            )

            with open(input_path, "r", encoding="utf-8") as handle:
                self.assertEqual(handle.read(), SAMPLE)

            with open(output_path, "r", encoding="utf-8") as handle:
                self.assertIn("money_account: 250000", handle.read())

            self.assertTrue(result.backup_path)
            with open(result.backup_path, "r", encoding="utf-8") as handle:
                self.assertEqual(handle.read(), SAMPLE)

    def test_no_backup_file_when_not_requested(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            input_path = os.path.join(tmp, "save.sii")
            output_path = os.path.join(tmp, "save.debug.sii")
            with open(input_path, "w", encoding="utf-8") as handle:
                handle.write(SAMPLE)

            result = edit_save_file(
                input_path,
                output_path,
                apply=lambda text: set_money(text, 1),
            )
            self.assertIsNone(result.backup_path)
            self.assertFalse(os.path.exists(input_path + ".bak"))


class AtomicWriteTextTests(unittest.TestCase):
    def test_writes_content_and_leaves_no_temp_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "save.sii")
            atomic_write_text(path, SAMPLE)

            with open(path, "r", encoding="utf-8") as handle:
                self.assertEqual(handle.read(), SAMPLE)
            leftover = [name for name in os.listdir(tmp) if name != "save.sii"]
            self.assertEqual(leftover, [])

    def test_overwrites_existing_file_atomically(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "save.sii")
            atomic_write_text(path, SAMPLE)
            atomic_write_text(path, "SiiNunit\n{\n}\n")

            with open(path, "r", encoding="utf-8") as handle:
                self.assertEqual(handle.read(), "SiiNunit\n{\n}\n")
            leftover = [name for name in os.listdir(tmp) if name != "save.sii"]
            self.assertEqual(leftover, [])

    def test_no_temp_file_left_behind_on_write_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # os.replace onto an existing directory always fails -- this
            # forces the final rename to fail so the cleanup path runs.
            bad_path = os.path.join(tmp, "as_a_directory")
            os.mkdir(bad_path)

            with self.assertRaises(IsADirectoryError):
                atomic_write_text(bad_path, SAMPLE)
            self.assertEqual(os.listdir(tmp), ["as_a_directory"])


class MoneySetterCliTests(unittest.TestCase):
    def test_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            input_path = os.path.join(tmp, "save.sii")
            output_path = os.path.join(tmp, "out.sii")
            with open(input_path, "w", encoding="utf-8") as handle:
                handle.write(SAMPLE)

            exit_code = money_setter.main(
                ["--input", input_path, "--output", output_path, "--amount", "999"]
            )

            self.assertEqual(exit_code, 0)
            with open(output_path, "r", encoding="utf-8") as handle:
                self.assertIn("money_account: 999", handle.read())

    def test_reports_error_for_negative_amount(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            input_path = os.path.join(tmp, "save.sii")
            output_path = os.path.join(tmp, "out.sii")
            with open(input_path, "w", encoding="utf-8") as handle:
                handle.write(SAMPLE)

            exit_code = money_setter.main(
                ["--input", input_path, "--output", output_path, "--amount", "-5"]
            )
            self.assertEqual(exit_code, 2)

    def test_requires_output_argument(self) -> None:
        with self.assertRaises(SystemExit):
            money_setter.main(["--input", "in.sii", "--amount", "1"])


if __name__ == "__main__":
    unittest.main()
