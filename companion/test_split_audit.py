"""2026-11-07 (the maintainer: "what worked before the split into addons must work in it too"): tools/audit/split_audit.py
must stay clean - no switch Base holds off with every addon here, no card in no addon, no module the shipped code
asks for and no build ships, no file looked for where the build does not put it, the expense pipeline in the
Framework, nothing of the app before the split missing (except what the maintainer dropped on purpose, listed there)."""
import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class SplitAuditTests(unittest.TestCase):
    def test_the_split_audit_is_clean(self):
        sys.path.insert(0, str(ROOT / "tools" / "audit"))
        try:
            import split_audit
        finally:
            sys.path.remove(str(ROOT / "tools" / "audit"))
        from companion import modules
        old = modules.ACTIVE
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                code = split_audit.main([])
        finally:
            modules.ACTIVE = old
        self.assertEqual(code, 0, out.getvalue())


if __name__ == "__main__":
    unittest.main()
