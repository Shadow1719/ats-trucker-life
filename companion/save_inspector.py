"""Read-only Save Controls bridge for the companion dashboard.

Wires tools/scs-save-inspector's read-only SiiInspector into the companion
so a decoded save's current vehicle/accessories/trailer can be inspected
from the dashboard, without callers needing to set PYTHONPATH manually.

Only read-only inspection is wired in here. Safe field edits (Money/XP/
Game Time/Game Date) with backup + validation + explicit dry-run/apply, as
specced in the architecture issue, are NOT implemented yet: this bridges
inspection only, and never imports tools/scs-save-inspector's debug/
money-setter (which stays an explicitly-invoked, standalone CLI by
design -- see that package's README).
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SAVE_INSPECTOR_SRC = _REPO_ROOT / "tools" / "scs-save-inspector" / "src"
if str(_SAVE_INSPECTOR_SRC) not in sys.path:
    sys.path.insert(0, str(_SAVE_INSPECTOR_SRC))


def inspect_save_file(path: str) -> Dict[str, Any]:
    """Read-only inspection of a decoded/plaintext .sii save file.

    Raises FileNotFoundError/OSError/UnicodeError/ValueError on unreadable
    or malformed input -- callers (e.g. the dashboard HTTP handler) should
    turn those into an error response rather than crash.
    """
    from scs_save_inspector.inspector import SiiInspector

    return SiiInspector.from_file(path).inspect()
