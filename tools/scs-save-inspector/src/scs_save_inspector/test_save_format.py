import os
import tempfile
import unittest

from .inspector import SiiInspector
from .save_format import (
    BINARY,
    COMPRESSED,
    PLAINTEXT,
    UNKNOWN,
    UnsupportedSaveFormatError,
    classify_save_path,
    detect_format,
)


class DetectFormatTests(unittest.TestCase):
    def test_plaintext_magic(self) -> None:
        self.assertEqual(detect_format(b"SiiNunit\n{\n}\n"), PLAINTEXT)

    def test_binary_magic(self) -> None:
        self.assertEqual(detect_format(b"BSII" + b"\x00" * 16), BINARY)

    def test_compressed_magic(self) -> None:
        self.assertEqual(detect_format(b"ScsC" + b"\x00" * 16), COMPRESSED)

    def test_unknown_magic(self) -> None:
        self.assertEqual(detect_format(b"\x00\x01\x02\x03"), UNKNOWN)

    def test_empty_input_is_unknown(self) -> None:
        self.assertEqual(detect_format(b""), UNKNOWN)


class ClassifySavePathTests(unittest.TestCase):
    def test_profile_sii(self) -> None:
        result = classify_save_path(
            "/home/user/Documents/American Truck Simulator/profiles/1A2B3C4D/profile.sii"
        )
        self.assertEqual(result.kind, "profile")
        self.assertEqual(result.profile_id, "1A2B3C4D")
        self.assertIsNone(result.slot_id)

    def test_game_sii_under_save_slot(self) -> None:
        result = classify_save_path(
            "/home/user/Documents/American Truck Simulator/profiles/1A2B3C4D/save/autosave/game.sii"
        )
        self.assertEqual(result.kind, "save_slot")
        self.assertEqual(result.profile_id, "1A2B3C4D")
        self.assertEqual(result.slot_id, "autosave")

    def test_game_sii_without_recognized_layout(self) -> None:
        result = classify_save_path("/tmp/some_dir/game.sii")
        self.assertEqual(result.kind, "save_slot")
        self.assertIsNone(result.profile_id)
        self.assertEqual(result.slot_id, "some_dir")

    def test_unrecognized_filename(self) -> None:
        result = classify_save_path("/tmp/notes.txt")
        self.assertEqual(result.kind, "unknown")
        self.assertIsNone(result.profile_id)
        self.assertIsNone(result.slot_id)


class SiiInspectorFromFileFormatTests(unittest.TestCase):
    def _write(self, tmpdir: str, relative: str, data: bytes) -> str:
        path = os.path.join(tmpdir, relative)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(data)
        return path

    def test_plaintext_game_sii_parses_and_reports_container(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            path = self._write(
                tmpdir,
                os.path.join("profiles", "PID", "save", "autosave", "game.sii"),
                b'SiiNunit\n{\nplayer : p {\nassigned_vehicles: missing\n}\n}\n',
            )
            result = SiiInspector.from_file(path).inspect()
            self.assertEqual(result["container"]["detected_format"], PLAINTEXT)
            self.assertEqual(result["container"]["save_slot"]["kind"], "save_slot")
            self.assertEqual(result["container"]["save_slot"]["profile_id"], "PID")
            self.assertEqual(result["container"]["save_slot"]["slot_id"], "autosave")

    def test_profile_sii_gets_money_account_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            path = self._write(
                tmpdir,
                os.path.join("profiles", "PID", "profile.sii"),
                b"SiiNunit\n{\n}\n",
            )
            result = SiiInspector.from_file(path).inspect()
            self.assertEqual(result["container"]["save_slot"]["kind"], "profile")
            self.assertTrue(
                any("never profile.sii" in warning for warning in result["warnings"])
            )

    def test_binary_bsii_raises_unsupported_format_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            path = self._write(tmpdir, "game.sii", b"BSII" + b"\x00" * 32)
            with self.assertRaises(UnsupportedSaveFormatError) as ctx:
                SiiInspector.from_file(path)
            self.assertEqual(ctx.exception.detected_format, BINARY)

    def test_compressed_scsc_raises_unsupported_format_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            path = self._write(tmpdir, "game.sii", b"ScsC" + b"\x00" * 32)
            with self.assertRaises(UnsupportedSaveFormatError) as ctx:
                SiiInspector.from_file(path)
            self.assertEqual(ctx.exception.detected_format, COMPRESSED)

    def test_unsupported_format_error_is_a_value_error(self) -> None:
        # Existing callers (companion/save_inspector.py) only catch
        # (OSError, UnicodeError, ValueError) -- this must stay a ValueError
        # subclass so that error handling keeps working unchanged.
        with tempfile.TemporaryDirectory() as tmpdir:
            path = self._write(tmpdir, "game.sii", b"BSII" + b"\x00" * 32)
            with self.assertRaises(ValueError):
                SiiInspector.from_file(path)


if __name__ == "__main__":
    unittest.main()
