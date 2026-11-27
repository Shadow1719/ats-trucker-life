"""Trucker Life - the support archives (the app's "Send to Trucker Life support") copied from our server to this PC.
the maintainer 2026-11-06: "save the diagnostics automatically on a source checkout, no Discord bot".

Outbound only: asks the licence server (Cloudflare Worker) for the list of uploads and downloads the new ones - nothing
listens on this PC. The secret is the user environment variable TL_DIAG_SYNC_TOKEN (set by "Set diagnostics sync.bat",
never written in a file here). Each archive is saved as data only: <code>_<version>.zip, at most 25 MB, never opened,
unpacked or run. Run every 10 minutes by the task "TruckerLife diag sync" (limited rights).
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

WORKER = "https://trucker-life-licences.trucker-life-app.workers.dev"
DEST = Path(os.environ.get("USERPROFILE", r"C:\Users\Administrator")) / "Desktop" / "logs" / "discord"
MAX_BYTES = 25 * 1024 * 1024
CODE = re.compile(r"TL-[23456789ABCDEFGHJKMNPQRSTUVWXYZ]{4}")
VER = re.compile(r"[0-9A-Za-z.+-]{1,30}")
STATE = DEST / ".synced.json"
LOG = DEST / "sync.log"


def log(msg: str) -> None:
    DEST.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S  ") + msg + "\n")


def get(path: str, token: str, timeout: float = 60):
    req = urllib.request.Request(WORKER + path, headers={"Authorization": f"Bearer {token}",
                                                        "User-Agent": "TruckerLife-diag-sync"})
    return urllib.request.urlopen(req, timeout=timeout)


def secret() -> str:
    """The user variable as this process got it, else straight from HKCU\\Environment (a task started before setx)."""
    t = os.environ.get("TL_DIAG_SYNC_TOKEN", "")
    if t:
        return t
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            return str(winreg.QueryValueEx(k, "TL_DIAG_SYNC_TOKEN")[0])
    except OSError:
        return ""


def main() -> int:
    token = secret()
    if len(token) < 32:
        log("no TL_DIAG_SYNC_TOKEN - run 'Set diagnostics sync.bat' once")
        return 2
    DEST.mkdir(parents=True, exist_ok=True)
    try:
        done = set(json.loads(STATE.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        done = set()
    try:
        with get("/v1/diag/list", token) as r:
            items = json.loads(r.read(2 * 1024 * 1024)).get("items") or []
    except (urllib.error.URLError, OSError, ValueError) as e:
        log(f"list failed: {type(e).__name__}: {e}")
        return 1
    new = 0
    for it in items:
        code = str(it.get("code") or "")
        if not CODE.fullmatch(code) or code in done:
            continue
        ver = str(it.get("v") or "unknown")
        ver = ver if VER.fullmatch(ver) else "unknown"
        size = it.get("size")
        if isinstance(size, int) and size > MAX_BYTES:
            log(f"{code}: {size} bytes - over 25 MB, skipped")
            done.add(code)
            continue
        out = DEST / f"{code}_{ver}.zip"
        part = out.with_suffix(".part")
        try:
            with get(f"/v1/diag/file/{code}", token, timeout=120) as r, part.open("wb") as f:
                got = 0
                while True:
                    chunk = r.read(65536)
                    if not chunk:
                        break
                    got += len(chunk)
                    if got > MAX_BYTES:
                        raise ValueError("over 25 MB")
                    f.write(chunk)
            part.replace(out)
            done.add(code)
            new += 1
            log(f"{code}: saved {out.name} ({got} bytes, version {ver})")
        except (urllib.error.URLError, OSError, ValueError) as e:
            part.unlink(missing_ok=True)
            log(f"{code}: not saved ({type(e).__name__}: {e})")
    STATE.write_text(json.dumps(sorted(done)), encoding="utf-8")
    if new:
        log(f"{new} new archive(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
