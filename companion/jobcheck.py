"""0.40.1: never stay inside the game's Steam job.

When Trucker Life Core starts the app (autostart.txt), the app used to become part of the job object Steam keeps for
amtrucks.exe. After the player closed ATS the app kept that job alive, so Steam refused the next "Play"
("LaunchApp changed task to WaitingPrevProcess" / AppError_16).

Two layers:
* autostart.txt now names start_outside_game.bat, which asks Task Scheduler to run the app's on-demand task
  (autostart.TASK): the scheduler starts it in its own job, not Steam's.
* At start the app checks whether the GAME is in its own job (the job's process list holds amtrucks.exe). Only
  then it asks Task Scheduler to start it again and quits. "In some job" is not enough: on Windows almost every
  process is in one (Task Scheduler, WMI, terminals...). A stamp file allows one restart per minute, never a loop.
Tried and dropped: Explorer with an argument (runs the file as its own child, still in the job) and WMI
Win32_Process.Create (WmiPrvSE itself runs inside a job).
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

STAMP = "relaunch_outside_job.stamp"
GAME_EXES = {"amtrucks.exe"}


def job_process_names() -> list[str]:
    """Image names of every process in this process's job ([] when not in a job or on error)."""
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        n = 2048

        class PidList(ctypes.Structure):
            _fields_ = [("assigned", wintypes.DWORD), ("in_list", wintypes.DWORD), ("pids", ctypes.c_size_t * n)]

        k32.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                                  ctypes.POINTER(wintypes.DWORD)]
        k32.QueryInformationJobObject.restype = wintypes.BOOL
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                   ctypes.POINTER(wintypes.DWORD)]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        info = PidList()
        if not k32.QueryInformationJobObject(None, 3, ctypes.byref(info), ctypes.sizeof(info), None):
            return []                                    # 3 = JobObjectBasicProcessIdList; fails when not in a job
        names = []
        for pid in info.pids[:info.in_list]:
            h = k32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                continue
            buf = ctypes.create_unicode_buffer(1024)
            size = wintypes.DWORD(1024)
            if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                names.append(Path(buf.value).name.lower())
            k32.CloseHandle(h)
        return names
    except Exception:  # noqa: BLE001 - never let this check stop the app from starting
        return []


def in_game_job(names: list[str] | None = None) -> bool:
    """True when the game shares this process's job (the app was started by the game, through the probe)."""
    return bool(GAME_EXES & set(job_process_names() if names is None else names))


def escape(run_bat: Path, data_dir: Path, now: float | None = None, launch=None) -> bool:
    """Ask Task Scheduler to start the app and return True (the caller exits), unless it was tried in the last
    minute (then False: carry on rather than loop)."""
    now = time.time() if now is None else now
    stamp = Path(data_dir) / STAMP
    try:
        if now - float(stamp.read_text(encoding="utf-8")) < 60:
            return False
    except (OSError, ValueError):
        pass
    try:
        stamp.parent.mkdir(parents=True, exist_ok=True)
        stamp.write_text(str(now), encoding="utf-8")
    except OSError:
        return False
    (launch or start_outside_job)(run_bat)
    return True


def start_outside_job(run_bat: Path) -> None:
    """Ask Task Scheduler to run the app's on-demand task: it starts outside Steam's job."""
    from .autostart import TASK, ensure_task, task_exists
    if not task_exists() and not ensure_task(run_bat):
        raise RuntimeError("no scheduled task")
    subprocess.run(["schtasks", "/run", "/tn", TASK], capture_output=True, timeout=30, creationflags=0x08000000)
