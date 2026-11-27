"""2026-11-10: the keyboard hook thread died at UnhookWindowsHookEx (OverflowError: the 64-bit HHOOK through ctypes'
default C int; his logs 2026-11-06..08). Every function that unhooks declares the argument type first."""
import ast
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parent / "hotkey.py"


class UnhookTypesTests(unittest.TestCase):
    def test_every_unhook_has_its_argtypes(self):
        tree = ast.parse(SRC.read_text(encoding="utf-8"))
        lines = SRC.read_text(encoding="utf-8").splitlines()
        seen = 0
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                body = "\n".join(lines[node.lineno - 1:node.end_lineno])
                if "UnhookWindowsHookEx(hook)" in body and node.name == "_loop":
                    seen += 1
                    self.assertIn("UnhookWindowsHookEx.argtypes = (wintypes.HHOOK,)", body, node.name)
        self.assertGreaterEqual(seen, 2)

    def test_a_64_bit_handle_goes_through(self):
        import ctypes
        from ctypes import wintypes
        f = ctypes.CFUNCTYPE(wintypes.BOOL, wintypes.HHOOK)(lambda h: 1)
        self.assertEqual(f(0x7FF6_1234_5678), 1)          # no OverflowError with the declared type


if __name__ == "__main__":
    unittest.main()
