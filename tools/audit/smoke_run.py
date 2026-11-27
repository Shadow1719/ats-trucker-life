"""2026-11-07 (the split audit's last step - "build only when you are absolutely sure"): start the COMPILED Base app
(the local dist, every free addon) with a throwaway data folder, let it run, stop it, and read what it wrote: the
addons it loaded, the switches it held off / put back, the rules, every error / traceback.

    python tools/audit/smoke_run.py [--dist C:/ade/nuitka-base/base_launcher.dist] [--seconds 75] [--settings f.json]

--settings: a settings.json to start from (e.g. a player's, from a diagnostics archive) - the one-time switch restore
is seen on it. Exit 1 when an error / traceback / missing file shows up. Nothing of the real data folder is touched."""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

BAD = re.compile(r"Traceback|Error\b|error:|Exception|not found|No such file|cannot|could not|failed|FAILED|missing",
                 re.I)
GOOD = re.compile(r"Addons on:|held off|put back on|Rules|rules|Addon|first start|Base:", re.I)
IGNORE = re.compile(r"no Trucker Life Core|core is not|ATS is not running|game not running|offline|"
                    r"not connected|no game|probe: waiting|Steam|update check", re.I)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dist", type=Path, default=Path(r"C:\ade\nuitka-base\base_launcher.dist"))
    ap.add_argument("--seconds", type=int, default=75)
    ap.add_argument("--settings", type=Path, default=None)
    a = ap.parse_args(argv)
    exe = a.dist / "TruckerLife.exe"
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    data = Path(tempfile.mkdtemp(prefix="tl-smoke-"))
    if a.settings:
        shutil.copy2(a.settings, data / "settings.json")
    p = subprocess.Popen([str(exe), "--data-dir", str(data), "--base-only"], cwd=str(a.dist))
    time.sleep(a.seconds)
    alive = p.poll() is None
    subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
    print(f"data: {data}  (the app was {'running' if alive else f'DEAD, exit {p.returncode}'} after {a.seconds} s)")
    bad = 0 if alive else 1
    for name in ("activity.log", "companion.log"):
        f = data / name
        if not f.is_file():
            print(f"== {name}: none")
            continue
        lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        print(f"== {name}: {len(lines)} lines")
        for l in lines:
            if BAD.search(l) and not IGNORE.search(l):
                print("  BAD  " + l[:230])
                bad += 1
            elif GOOD.search(l):
                print("  ok   " + l[:230])
    r = data / "rules.json"
    print(f"rules.json: {'there' if r.is_file() else 'MISSING'}")
    bad += not r.is_file()
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
