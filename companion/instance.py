"""Single instance of the desktop app.

The named mutex ``Local\\ATSDriverExpensesCompanion`` is taken as the very first
step of ``ade desktop`` (before tkinter and the rules load), so both the SPF
probe's autostart and a second manual start see it at once. A second start
brings the running window to the front and exits.
"""
from __future__ import annotations

import sys

MUTEX_NAME = "Local\\ATSDriverExpensesCompanion"
WINDOW_TITLE = "ATS Trucker Life"
OLD_TITLES = ("ATS Driver Expenses",)   # an older version may be the one running
ERROR_ALREADY_EXISTS = 183
_handle = None


def acquire() -> bool:
    """True when this process is the only instance (it now owns the mutex)."""
    global _handle
    if sys.platform != "win32":
        return True
    import ctypes
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if handle and kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(ctypes.c_void_p(handle))
        return False
    _handle = handle          # kept open for the life of the process
    return True


def pick_window(windows: list[tuple]) -> int:
    """(hwnd, title, visible) of the top-level windows -> the one to bring forward, 0 = none. 0.73.88 (the maintainer: a second
    start opened v5): with the WebView2 window two windows carry the title - the visible WebView2 one (also when
    minimised) and the hidden Tk engine (the old v5 window). FindWindow could return the hidden one and SW_RESTORE
    showed it. The visible one wins; the hidden one only when it is the only one.
    0.74.21 (the maintainer: "a second start still opens v5 - and closing either closes both"): the Tk engine's window (class
    TkTopLevel) is never brought up while another one of ours exists, and a HIDDEN Tk window is never shown - it is the
    v5 window, and closing it ends the whole app. Entries: (hwnd, title, visible[, class name])."""
    ours = [(w[0], w[2], (w[3] if len(w) > 3 else "")) for w in windows if w[1] in (WINDOW_TITLE, *OLD_TITLES)]
    web = [(h, vis) for h, vis, cls in ours if not cls.startswith("Tk")]
    for h, vis in web:
        if vis:
            return h
    if web:
        return web[0][0]
    for h, vis, cls in ours:                          # only Tk windows: the v5 skin itself, if it is showing
        if vis:
            return h
    return 0


def focus_running() -> bool:
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    found: list[tuple[int, str, bool]] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _lparam):
        n = user32.GetWindowTextLengthW(hwnd)
        if n:
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            cls = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, cls, 64)
            found.append((hwnd, buf.value, bool(user32.IsWindowVisible(hwnd)), cls.value))
        return True

    user32.EnumWindows(each, 0)
    hwnd = pick_window(found)
    if not hwnd:
        return any(w[1] in (WINDOW_TITLE, *OLD_TITLES) for w in found)    # ours runs (hidden): never show v5
    # minimised: back to its place (SW_RESTORE); else as it is (SW_SHOW) - SW_RESTORE would un-maximise it
    user32.ShowWindow(hwnd, 9 if user32.IsIconic(hwnd) else 5)
    user32.SetForegroundWindow(hwnd)
    return True
