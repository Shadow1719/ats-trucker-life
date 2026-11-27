"""System-wide hotkey (works while ATS has focus) via Win32 RegisterHotKey.

The listener runs its own message loop on a background thread and only puts
a token on a queue; the Tk thread polls the queue. Default key: ` (VK_OEM_3),
the key the "Simple Tachograph" used for "remaining time to drive".
"""
from __future__ import annotations

import queue
import sys
import threading

_NAMED = {"`": 0xC0, "~": 0xC0, "-": 0xBD, "=": 0xBB, "[": 0xDB, "]": 0xDD, "\\": 0xDC, ";": 0xBA,
          "'": 0xDE, ",": 0xBC, ".": 0xBE, "/": 0xBF, "space": 0x20, "pause": 0x13, "scrolllock": 0x91,
          "insert": 0x2D, "tab": 0x09, "del": 0x2E, "ins": 0x2D, "pgup": 0x21, "pgdn": 0x22, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "backspace": 0x08,
          "multiply": 0x6A, "add": 0x6B, "subtract": 0x6D, "decimal": 0x6E, "divide": 0x6F, "enter": 0x0D, "return": 0x0D}


def key_to_vk(key: str) -> int | None:
    k = (key or "").strip()
    if not k:
        return None
    low = k.lower()
    if low.startswith("0x"):                         # 0.73.67: a virtual-key code (another plugin's settings file)
        try:
            v = int(low, 16)
        except ValueError:
            return None
        return v if 0x08 <= v <= 0xFE else None
    if low in _NAMED:
        return _NAMED[low]
    if low.startswith("f") and low[1:].isdigit() and 1 <= int(low[1:]) <= 24:
        return 0x70 + int(low[1:]) - 1
    if len(k) == 1 and k.isalnum():
        return ord(k.upper())
    if low.startswith("numpad") and low[6:].isdigit() and 0 <= int(low[6:]) <= 9:
        return 0x60 + int(low[6:])
    return None



def _chord(user32, k) -> bool:
    """0.74.25.5: Alt (the key's own flag) or a Windows key held - the key belongs to Windows (Alt+Tab, Win+D...)."""
    if k.flags & 0x20:                                   # LLKHF_ALTDOWN
        return True
    try:
        return bool((user32.GetAsyncKeyState(0x5B) | user32.GetAsyncKeyState(0x5C)) & 0x8000)
    except Exception:  # noqa: BLE001
        return False

class HotkeyListener:
    WM_HOTKEY, WM_QUIT, MOD_NOREPEAT = 0x0312, 0x0012, 0x4000

    def __init__(self):
        self.pressed: queue.Queue = queue.Queue()
        self._thread_id = None
        self._thread = None
        self.error = ""

    def start(self, key: str) -> bool:
        self.stop()
        vk = key_to_vk(key)
        if vk is None:
            self.error = f"unknown key: {key!r}"
            return False
        if sys.platform != "win32":
            self.error = "Windows only"
            return False
        ready = threading.Event()
        self._thread = threading.Thread(target=self._loop, args=(vk, ready), daemon=True)
        self._thread.start()
        ready.wait(2)
        return not self.error

    def _loop(self, vk: int, ready: threading.Event):
        import ctypes
        from ctypes import wintypes
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        self._thread_id = kernel32.GetCurrentThreadId()
        if not user32.RegisterHotKey(None, 1, self.MOD_NOREPEAT, vk):
            self.error = "the key is already used by another program"
            ready.set()
            return
        self.error = ""
        ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == self.WM_HOTKEY:
                self.pressed.put(1)
        user32.UnregisterHotKey(None, 1)

    def stop(self):
        if self._thread_id and sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, self.WM_QUIT, 0, 0)
        self._thread_id = None

    def poll(self) -> bool:
        hit = False
        while True:
            try:
                self.pressed.get_nowait()
                hit = True
            except queue.Empty:
                return hit


class KeyBlocker:
    """0.73.2: a key the game must NOT get (the app's radio R over the game's radio). A low-level keyboard hook
    (WH_KEYBOARD_LL) swallows it before raw input / DirectInput see it - only while the foreground window is ATS, so the
    key still types everywhere else. poll() -> True if it was pressed since the last call."""
    WH_KEYBOARD_LL, WM_QUIT, WM_KEYDOWN, WM_SYSKEYDOWN, LLKHF_INJECTED = 13, 0x0012, 0x0100, 0x0104, 0x10

    def __init__(self, window_title: str = "American Truck Simulator"):
        self.title = window_title
        self.pressed: queue.Queue = queue.Queue()
        self._thread_id = None
        self._proc = None                      # keep the ctypes callback alive
        self.key = ""
        self.error = ""

    def start(self, key: str) -> bool:
        self.stop()
        vk = key_to_vk(key)
        if vk is None or sys.platform != "win32":
            self.error = f"unknown key: {key!r}" if vk is None else "Windows only"
            return False
        self.key = key
        ready = threading.Event()
        threading.Thread(target=self._loop, args=(vk, ready), daemon=True).start()
        ready.wait(2)
        return not self.error

    def _loop(self, vk: int, ready: threading.Event):
        import ctypes
        from ctypes import wintypes
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32

        class KBD(ctypes.Structure):
            _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

        LRESULT = ctypes.c_ssize_t
        HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        user32.CallNextHookEx.argtypes = (wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        user32.CallNextHookEx.restype = LRESULT
        user32.SetWindowsHookExW.argtypes = (ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD)
        user32.SetWindowsHookExW.restype = wintypes.HHOOK
        # 2026-11-10 (his logs: "OverflowError: int too long to convert" at the unhook): the 64-bit HHOOK must not
        # go through ctypes' default C int - the thread died there and the dead hook stayed in Windows
        user32.UnhookWindowsHookEx.argtypes = (wintypes.HHOOK,)
        user32.UnhookWindowsHookEx.restype = wintypes.BOOL
        buf = ctypes.create_unicode_buffer(256)

        def game_in_front() -> bool:
            user32.GetWindowTextW(user32.GetForegroundWindow(), buf, 256)
            return self.title in buf.value

        def proc(code, wparam, lparam):
            if code == 0:
                k = ctypes.cast(lparam, ctypes.POINTER(KBD)).contents
                if k.vkCode == vk and not (k.flags & self.LLKHF_INJECTED) and game_in_front() and not _chord(user32, k):
                    if wparam in (self.WM_KEYDOWN, self.WM_SYSKEYDOWN):
                        self.pressed.put(1)
                    return 1                   # swallowed: down and up, so the game never sees it
            return user32.CallNextHookEx(None, code, wparam, lparam)

        self._proc = HOOKPROC(proc)
        self._thread_id = kernel32.GetCurrentThreadId()
        hook = user32.SetWindowsHookExW(self.WH_KEYBOARD_LL, self._proc, None, 0)
        if not hook:
            self.error = "could not hook the keyboard"
            ready.set()
            return
        self.error = ""
        ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass
        user32.UnhookWindowsHookEx(hook)

    def stop(self):
        if self._thread_id and sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, self.WM_QUIT, 0, 0)
        self._thread_id = None

    def poll(self) -> bool:
        hit = False
        while True:
            try:
                self.pressed.get_nowait()
                hit = True
            except queue.Empty:
                return hit


def send_key(key: str, hold_s: float = 0.06) -> bool:
    """0.73.59: press a key for the game (another mod's action, e.g. MotionCab's stand up / sit down): down, a short
    hold, up - as a real press (virtual key + scan code). Windows only; the app's own hook ignores injected keys."""
    parts = [x for x in (key or "").lower().split("+") if x]
    mods = [{"shift": 0x10, "ctrl": 0x11, "alt": 0x12}[m] for m in parts[:-1] if m in ("shift", "ctrl", "alt")]
    vk = key_to_vk(parts[-1]) if parts else None      # 0.73.67: "shift+r" = Shift held round R
    if sys.platform != "win32" or not vk:
        return False
    import ctypes
    import threading
    import time
    from ctypes import wintypes
    user32 = ctypes.windll.user32

    class KI(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class INP(ctypes.Structure):
        class _U(ctypes.Union):
            _fields_ = [("ki", KI), ("pad", ctypes.c_byte * 32)]
        _anonymous_ = ("u",)
        _fields_ = [("type", wintypes.DWORD), ("u", _U)]

    scan = user32.MapVirtualKeyW(vk, 0)
    ext = 0x0001 if vk in (0x21, 0x22, 0x23, 0x24, 0x2D, 0x2E, 0x6F) else 0   # KEYEVENTF_EXTENDEDKEY

    def one(up: bool, code=None):
        # 0.73.72: as a scan code (KEYEVENTF_SCANCODE 0x0008, vk 0) - games and plugins that read DirectInput /
        # raw input see only those; the virtual-key press reached Windows but not the plugin
        c = vk if code is None else code
        sc = user32.MapVirtualKeyW(c, 0) if code is not None else scan
        e = ext if code is None else 0
        i = INP(type=1)
        i.ki = KI(0 if sc else c, sc, (0x0008 if sc else 0) | e | (0x0002 if up else 0), 0, 0)
        user32.SendInput(1, ctypes.byref(i), ctypes.sizeof(INP))

    def press():
        for m in mods:
            one(False, m)
        one(False)
        time.sleep(hold_s)
        one(True)
        for m in reversed(mods):
            one(True, m)
    threading.Thread(target=press, daemon=True).start()
    return True


class KeyPad:
    """0.73.33: several app keys at once, for the radio (the maintainer: R short = next station, R held = radio on / off,
    - / = = volume, held = keeps going). A low-level keyboard hook (like KeyBlocker), only while ATS is in front.
    Events: (name, "short") on release of a short press, (name, "long") once when held past hold_s, (name, "repeat")
    for each key repeat of a held key. swallow[name] = the game does not get it (decided per key, live)."""
    WH_KEYBOARD_LL, WM_QUIT, WM_KEYDOWN, WM_SYSKEYDOWN, LLKHF_INJECTED = 13, 0x0012, 0x0100, 0x0104, 0x10

    def __init__(self, window_title: str = "American Truck Simulator"):
        self.title = window_title
        self.events: queue.Queue = queue.Queue()
        self.swallow: dict[str, bool] = {}
        self.hold_s = 0.8
        self.updown: set = set()           # 0.73.53: these also send (name, "down") / (name, "up") - a key held (radial)
        self.keys: dict[str, int] = {}
        self._thread_id = None
        self._proc = None
        self.error = ""

    def start(self, keys: dict[str, str]) -> bool:
        """keys: {name: key text} (e.g. {"next": "r", "down": "-", "up": "="})."""
        self.stop()
        vks = {name: key_to_vk(k) for name, k in keys.items()}
        if sys.platform != "win32" or not any(vks.values()):
            self.error = "Windows only" if sys.platform != "win32" else "no usable key"
            return False
        self.keys = dict(keys)
        ready = threading.Event()
        threading.Thread(target=self._loop, args=({v: n for n, v in vks.items() if v}, ready), daemon=True).start()
        ready.wait(2)
        return not self.error

    def feed(self, name: str, down: bool, now: float, state: dict):
        """The press logic, apart from Windows (tested): state = {name: [down_since, long_sent]}."""
        st = state.get(name)
        if down:
            if st is None:
                state[name] = [now, False]
                if name in self.updown:
                    self.events.put((name, "down"))
            else:
                if not st[1] and now - st[0] >= self.hold_s:
                    st[1] = True
                    self.events.put((name, "long"))
                elif not st[1]:
                    self.events.put((name, "repeat"))
        elif st is not None:
            if not st[1]:
                self.events.put((name, "short"))
            if name in self.updown:
                self.events.put((name, "up"))
            state.pop(name, None)

    def _loop(self, vk_names: dict[int, str], ready: threading.Event):
        import ctypes
        import time
        from ctypes import wintypes
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32

        class KBD(ctypes.Structure):
            _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

        LRESULT = ctypes.c_ssize_t
        HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        user32.CallNextHookEx.argtypes = (wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        user32.CallNextHookEx.restype = LRESULT
        user32.SetWindowsHookExW.argtypes = (ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD)
        user32.SetWindowsHookExW.restype = wintypes.HHOOK
        # 2026-11-10 (his logs: "OverflowError: int too long to convert" at the unhook): the 64-bit HHOOK must not
        # go through ctypes' default C int - the thread died there and the dead hook stayed in Windows
        user32.UnhookWindowsHookEx.argtypes = (wintypes.HHOOK,)
        user32.UnhookWindowsHookEx.restype = wintypes.BOOL
        buf = ctypes.create_unicode_buffer(256)
        state: dict = {}
        latch: dict = {}

        def game_in_front() -> bool:
            user32.GetWindowTextW(user32.GetForegroundWindow(), buf, 256)
            return self.title in buf.value

        def proc(code, wparam, lparam):
            if code == 0:
                k = ctypes.cast(lparam, ctypes.POINTER(KBD)).contents
                name = vk_names.get(k.vkCode)
                if name and not (k.flags & self.LLKHF_INJECTED) and game_in_front():
                    down = wparam in (self.WM_KEYDOWN, self.WM_SYSKEYDOWN)
                    if down and name not in state and _chord(user32, k):
                        # 0.74.25.5: Alt+Tab, Win+... - Windows' own (the Tab of the phone took Alt+Tab)
                        return user32.CallNextHookEx(None, code, wparam, lparam)
                    if down and name not in state:
                        latch[name] = bool(self.swallow.get(name))   # 0.73.38: the whole press goes one way -
                    take = latch.get(name, bool(self.swallow.get(name)))  # R held switched the radio off mid-press
                    self.feed(name, down, time.monotonic(), state)      # and its key-up reached the game's radio
                    if not down:
                        latch.pop(name, None)
                    if take:
                        return 1                       # the game never sees it
            return user32.CallNextHookEx(None, code, wparam, lparam)

        self._proc = HOOKPROC(proc)
        self._thread_id = kernel32.GetCurrentThreadId()
        hook = user32.SetWindowsHookExW(self.WH_KEYBOARD_LL, self._proc, None, 0)
        if not hook:
            self.error = "could not hook the keyboard"
            ready.set()
            return
        self.error = ""
        ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass
        user32.UnhookWindowsHookEx(hook)

    def stop(self):
        if self._thread_id and sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, self.WM_QUIT, 0, 0)
        self._thread_id = None
        self.keys = {}

    def poll(self) -> list:
        out = []
        while True:
            try:
                out.append(self.events.get_nowait())
            except queue.Empty:
                return out


class KeyWatcher:
    """0.71: notices a key WITHOUT taking it from the game (RegisterHotKey does take it) - for a key that keeps its game
    use first, like Enter (the game's activate). A thread polls GetAsyncKeyState every 20 ms; poll() -> the press
    times (time.time()) since the last call."""

    def __init__(self):
        self._presses: queue.Queue = queue.Queue()
        self._stop = threading.Event()
        self._thread = None
        self.key = ""

    def start(self, key: str) -> bool:
        self.stop()
        vk = key_to_vk(key) if key.lower() != "enter" else 0x0D
        if vk is None or sys.platform != "win32":
            return False
        self.key = key
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, args=(vk, self._stop), daemon=True)
        self._thread.start()
        return True

    def _loop(self, vk: int, stop: threading.Event):
        import ctypes
        import time
        get = ctypes.windll.user32.GetAsyncKeyState
        down = False
        while not stop.wait(0.02):
            now = bool(get(vk) & 0x8000)
            if now and not down:
                self._presses.put(time.time())
            down = now

    def stop(self):
        self._stop.set()
        self._thread = None

    def poll(self) -> list:
        out = []
        while True:
            try:
                out.append(self._presses.get_nowait())
            except queue.Empty:
                return out
