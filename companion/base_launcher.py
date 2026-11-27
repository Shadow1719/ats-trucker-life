"""0.74.26: the compiled Trucker Life Base starts here (Nuitka entry, tools/deploy/build_base_nuitka.bat)."""
import sys

if "__compiled__" in globals():     # the Nuitka build behaves like a frozen EXE (updates, autostart, paths)
    sys.frozen = True
    # 0.74.26: Nuitka's sys.executable names a python.exe next to the EXE that does not exist - autostart.txt,
    # the relaunch, app_root() and the update swap all need the EXE itself
    import os
    try:                            # the running EXE's own path (argv[0] may be relative)
        import ctypes
        _buf = ctypes.create_unicode_buffer(32768)
        ctypes.windll.kernel32.GetModuleFileNameW(None, _buf, 32768)
        sys.executable = _buf.value or os.path.abspath(sys.argv[0])
    except (AttributeError, OSError):
        sys.executable = os.path.abspath(sys.argv[0])

from companion.base_main import main  # noqa: E402

raise SystemExit(main())
