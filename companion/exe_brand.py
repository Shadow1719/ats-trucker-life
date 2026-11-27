"""0.74.9 (the maintainer: "in Task Manager it is called Python, and the app has no icon").

An installed copy runs on its own Python (runtime\\pythonw.exe), so Windows shows Python's name and icon: in Task
Manager, on the taskbar and in the window's corner (the webview window takes its icon from the running exe).
The fix: a copy of pythonw.exe next to it, runtime\\TruckerLife.exe, with OUR icon and version info (FileDescription
"ATS Trucker Life") written into its resources by Windows' own UpdateResource. The copy is still the same Python (it
finds its DLL and its ._pth next to it), only named and drawn as us. run.bat and the shortcuts start it when present.
Made by the installer build and, for copies installed before, once by the app itself at start.
"""
from __future__ import annotations

import ctypes
import shutil
import struct
import sys
from ctypes import wintypes
from pathlib import Path

NAME = "TruckerLife.exe"
DESCRIPTION = "ATS Trucker Life"
RT_ICON, RT_GROUP_ICON, RT_VERSION = 3, 14, 16
LANG = 0x0409


def _node(key: str, value: bytes = b"", vtype: int = 0, children: bytes = b"", value_len: int | None = None) -> bytes:
    """One VS_VERSIONINFO block: header, key, padding, value, padding, children (each already 32-bit padded)."""
    k = (key + "\0").encode("utf-16-le")
    body = k + b"\0" * ((4 - (6 + len(k)) % 4) % 4) + value
    if children:
        body += b"\0" * ((4 - (6 + len(body)) % 4) % 4) + children
    total = 6 + len(body)
    return struct.pack("<HHH", total, len(value) if value_len is None else value_len, vtype) + body


def _pad4(b: bytes) -> bytes:
    return b + b"\0" * ((4 - len(b) % 4) % 4)


def version_info(version: str, description: str = DESCRIPTION) -> bytes:
    nums = [int(x) for x in (version.split(".") + ["0"] * 4)[:4] if x.isdigit()] + [0] * 4
    ms, ls = (nums[0] << 16) | nums[1], (nums[2] << 16) | nums[3]
    fixed = struct.pack("<13I", 0xFEEF04BD, 0x00010000, ms, ls, ms, ls, 0x3F, 0, 0x00040004, 1, 0, 0, 0)

    def s(k, v):
        return _pad4(_node(k, (v + "\0").encode("utf-16-le"), 1, value_len=len(v) + 1))
    strings = b"".join(s(k, v) for k, v in (
        ("CompanyName", "ATS Trucker Life"), ("FileDescription", description), ("FileVersion", version),
        ("InternalName", "TruckerLife"), ("OriginalFilename", NAME), ("ProductName", description),
        ("ProductVersion", version)))
    table = _pad4(_node("040904B0", vtype=1, children=strings))
    sfi = _pad4(_node("StringFileInfo", vtype=1, children=table))
    vfi = _pad4(_node("VarFileInfo", vtype=1, children=_pad4(_node("Translation", struct.pack("<HH", LANG, 0x04B0)))))
    return _node("VS_VERSION_INFO", fixed, 0, children=sfi + vfi)


def icon_resources(ico: bytes) -> tuple[list[bytes], bytes]:
    """An .ico file -> (the RT_ICON images, the RT_GROUP_ICON directory pointing at ids 1..n)."""
    _r, typ, n = struct.unpack_from("<HHH", ico, 0)
    if typ != 1 or n < 1:
        raise ValueError("not an icon file")
    images, group = [], struct.pack("<HHH", 0, 1, n)
    for i in range(n):
        w, h, colors, res, planes, bits, size, off = struct.unpack_from("<BBBBHHII", ico, 6 + 16 * i)
        images.append(ico[off:off + size])
        group += struct.pack("<BBBBHHIH", w, h, colors, res, planes, bits, size, i + 1)
    return images, group


def _names(path: Path, rtype: int) -> list:
    """The (name, language) pairs of one resource type in an exe."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.LoadLibraryExW.restype = wintypes.HMODULE
    k32.LoadLibraryExW.argtypes = (wintypes.LPCWSTR, wintypes.HANDLE, wintypes.DWORD)
    k32.FreeLibrary.argtypes = (wintypes.HMODULE,)
    h = k32.LoadLibraryExW(str(path), None, 0x00000002)                 # LOAD_LIBRARY_AS_DATAFILE
    if not h:
        return []
    out: list = []
    LANGPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMODULE, ctypes.c_void_p, ctypes.c_void_p, wintypes.WORD, ctypes.c_void_p)
    NAMEPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMODULE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)

    def on_lang(_h, _t, name, lang, _p):
        out.append((name, lang))
        return True
    lp = LANGPROC(on_lang)

    def on_name(hm, t, name, _p):
        nm = name if name < 0x10000 else ctypes.wstring_at(name)
        if isinstance(nm, str):
            return True                                                   # named resources: python has none for these
        k32.EnumResourceLanguagesW(hm, t, ctypes.c_void_p(nm), lp, None)
        return True
    np_ = NAMEPROC(on_name)
    k32.EnumResourceNamesW.argtypes = (wintypes.HMODULE, ctypes.c_void_p, NAMEPROC, ctypes.c_void_p)
    k32.EnumResourceLanguagesW.argtypes = (wintypes.HMODULE, ctypes.c_void_p, ctypes.c_void_p, LANGPROC, ctypes.c_void_p)
    try:
        k32.EnumResourceNamesW(h, ctypes.c_void_p(rtype), np_, None)
    finally:
        k32.FreeLibrary(h)
    return [(n if isinstance(n, int) else n, lang) for n, lang in out]


def make(src: Path, dst: Path, ico: Path, version: str) -> Path:
    """Copy src (pythonw.exe) to dst with our icon and version info."""
    old = {t: _names(src, t) for t in (RT_ICON, RT_GROUP_ICON, RT_VERSION)}
    tmp = dst.with_suffix(".tmp.exe")
    shutil.copy2(src, tmp)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.BeginUpdateResourceW.restype = wintypes.HANDLE
    k32.BeginUpdateResourceW.argtypes = (wintypes.LPCWSTR, wintypes.BOOL)
    k32.UpdateResourceW.argtypes = (wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, wintypes.WORD, ctypes.c_void_p, wintypes.DWORD)
    k32.EndUpdateResourceW.argtypes = (wintypes.HANDLE, wintypes.BOOL)
    h = k32.BeginUpdateResourceW(str(tmp), False)
    if not h:
        raise OSError(ctypes.get_last_error(), "BeginUpdateResource")
    ok = True

    def put(rtype, name, lang, data: bytes | None):
        nonlocal ok
        buf = ctypes.create_string_buffer(data, len(data)) if data else None
        ok &= bool(k32.UpdateResourceW(h, ctypes.c_void_p(rtype), ctypes.c_void_p(name), lang, buf, len(data) if data else 0))
    for t, items in old.items():                                         # Python's own icons and version out
        for name, lang in items:
            put(t, name, lang, None)
    images, group = icon_resources(ico.read_bytes())
    for i, img in enumerate(images):
        put(RT_ICON, i + 1, LANG, img)
    put(RT_GROUP_ICON, 1, LANG, group)
    put(RT_VERSION, 1, LANG, version_info(version))
    if not k32.EndUpdateResourceW(h, not ok) or not ok:
        tmp.unlink(missing_ok=True)
        raise OSError(ctypes.get_last_error(), "UpdateResource")
    tmp.replace(dst)
    return dst


def retarget_shortcuts(src: Path, dst: Path) -> int:
    """The installer's shortcuts (desktop, Start menu) that start src -> start dst, with its icon. Returns how many."""
    import os
    import subprocess
    dirs = [Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs", Path.home() / "Desktop",
            Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Desktop"]
    links = [p for d in dirs if d.is_dir() for p in d.glob("ATS Trucker Life*.lnk")]
    if not links:
        return 0
    q = lambda v: "'" + str(v).replace("'", "''") + "'"                  # noqa: E731
    script = (f"$w=New-Object -ComObject WScript.Shell;$n=0;foreach($p in @({','.join(q(p) for p in links)}))"
              f"{{$s=$w.CreateShortcut($p);if($s.TargetPath -ieq {q(src)}){{$s.TargetPath={q(dst)};"
              f"$s.IconLocation={q(str(dst) + ',0')};$s.Save();$n++}}}};$n")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                           text=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return int((r.stdout or "0").strip().splitlines()[-1]) if r.returncode == 0 and r.stdout.strip() else 0
    except (OSError, subprocess.SubprocessError, ValueError):
        return 0


def ensure(version: str, log=None) -> Path | None:
    """At start, an installed copy (runtime\\pythonw.exe): make runtime\\TruckerLife.exe once (or after Python changed).
    Returns its path, or None (a source copy on the system Python, not Windows, or it could not be made)."""
    if sys.platform != "win32":
        return None
    exe = Path(sys.executable)
    rt = exe.parent
    src = rt / "pythonw.exe"
    if rt.name.lower() != "runtime" or not src.is_file():
        return None
    dst = rt / NAME
    ico = Path(__file__).resolve().parent / "assets" / "icon.ico"
    try:
        if dst.is_file() and dst.stat().st_mtime >= src.stat().st_mtime:
            return dst
        if exe.resolve() == dst.resolve():
            return dst                                                     # it is running from it already
        make(src, dst, ico, version)
        moved = retarget_shortcuts(src, dst)
        if log:
            log(f"Made {dst} (our name and icon in Task Manager); next start runs from it - {moved} shortcut(s) moved to it")
        return dst
    except (OSError, ValueError) as e:
        if log:
            log(f"Could not make {NAME}: {e}")
        return None
