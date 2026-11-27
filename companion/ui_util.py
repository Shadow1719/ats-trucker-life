"""0.74.26 (docs/MODULAR_BASE.md): small helpers the shared modules need, kept out of desktop_ui.py so that importing
them does not pull in the whole dev app (ui_web / ui_state / settings_store reached all 200 modules through it)."""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any


def dollars(cents: int) -> str:
    return f"${cents / 100:,.2f}"


def on_a_monitor(x: int, y: int, w: int, h: int) -> bool:
    """True when the window's title-bar area lies on a connected monitor."""
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        user32.MonitorFromPoint.restype = wintypes.HANDLE
        pt = wintypes.POINT(x + min(100, max(1, w // 2)), y + 15)
        return bool(user32.MonitorFromPoint(pt, 0))        # MONITOR_DEFAULTTONULL
    except Exception:
        return True


def ats_in_front() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        n = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        return "American Truck Simulator" in buf.value
    except Exception:  # noqa: BLE001
        return False


def atomic_write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()
