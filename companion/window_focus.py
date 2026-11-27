"""Raise an explicitly requested Edge app window above its Tk owner on Windows."""
from __future__ import annotations

import sys


def raise_map_window(pid: int, owner_widget: int = 0) -> bool:
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    u = ctypes.WinDLL("user32", use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    u.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u.IsWindowVisible.argtypes = [wintypes.HWND]
    u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    u.GetAncestor.restype = wintypes.HWND
    u.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    u.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    u.BringWindowToTop.argtypes = [wintypes.HWND]
    u.SetForegroundWindow.argtypes = [wintypes.HWND]
    found, reused = [], []

    @callback_type
    def visit(hwnd, _):
        window_pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(window_pid))
        if u.IsWindowVisible(hwnd):
            title = ctypes.create_unicode_buffer(256)
            u.GetWindowTextW(hwnd, title, len(title))
            # Older map pages may have a legacy-encoded separator in their title.
            if title.value.startswith("Trucker Life ") and title.value.endswith(" Radar map"):
                if window_pid.value == pid:
                    found.append(hwnd)
                else:
                    window_class = ctypes.create_unicode_buffer(256)
                    u.GetClassNameW(hwnd, window_class, len(window_class))
                    if window_class.value == "Chrome_WidgetWin_1":
                        reused.append(hwnd)
        return True

    u.EnumWindows(visit, 0)
    # Edge may hand the request to its already-running browser and exit the launcher.
    # Only accept an unambiguous, exact-title Edge app window in that case.
    if not found and len(reused) == 1:
        found = reused
    if not found:
        return False
    hwnd = found[0]
    if owner_widget:
        owner = u.GetAncestor(owner_widget, 2)  # GA_ROOT: Tk's native wrapper, not its client widget.
        if owner and owner != hwnd:
            ctypes.set_last_error(0)
            u.SetWindowLongPtrW(hwnd, -8, owner)  # GWLP_HWNDPARENT: owned top-level window.
            if ctypes.get_last_error():
                return False
    u.ShowWindow(hwnd, 9)  # SW_RESTORE also restores an already-open minimized map.
    u.BringWindowToTop(hwnd)
    u.SetForegroundWindow(hwnd)
    return True
