"""2026-11-10 (refactor, out of host.py): the diagnostics - the game's and Windows' crash lines, the support zip, and
sending it to the licence server. host.py re-exports these names (tests and other modules import them from there)."""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path


CRASH_EXES = ("amtrucks.exe", "eurotrucks2.exe", "TruckerLife.exe")
_CRASH_FIELD = None


def crash_lines(raw: str) -> list[str]:
    """The lines of windows_crashes() that may leave the PC: 7 fields, our exes only, each field plain (letters,
    digits, . _ - : and spaces, at most 40 characters) - no path (no \\ or /), no other program."""
    import re
    global _CRASH_FIELD
    if _CRASH_FIELD is None:
        _CRASH_FIELD = re.compile(r"[A-Za-z0-9 ._:-]{1,40}")
    out = []
    for line in (raw or "").splitlines():
        parts = [p.strip() for p in line.strip().split("|")]
        if len(parts) != 7 or parts[1] not in CRASH_EXES:
            continue
        if not all(_CRASH_FIELD.fullmatch(p) for p in parts):
            continue
        t, exe, ver, mod, mver, code, off = parts
        out.append(f"{t}  {exe} {ver}  module {mod} {mver}  code {code}  offset {off}")
    return out


def windows_crashes(hours: int = 48, run=None) -> str:
    """0.78.0: the crashes of ATS / ETS2 / Trucker Life in the Windows event log (Application Error, id 1000) - only
    the fields crash_lines() lets through. Hidden PowerShell, 20 s at most; "" off Windows."""
    if sys.platform != "win32" and run is None:
        return ""
    names = ",".join(f"'{x}'" for x in CRASH_EXES)
    ps = ("$ev = Get-WinEvent -FilterHashtable @{LogName='Application'; Id=1000; StartTime=(Get-Date).AddHours(-%d)} "
          "-ErrorAction SilentlyContinue | Where-Object { $_.Properties.Count -gt 7 -and @(%s) -contains "
          "$_.Properties[0].Value } | Select-Object -First 30; foreach ($e in $ev) { $p = $e.Properties; "
          "'{0:yyyy-MM-dd HH:mm:ss}|{1}|{2}|{3}|{4}|{5}|{6}' -f $e.TimeCreated, $p[0].Value, $p[1].Value, "
          "$p[3].Value, $p[4].Value, $p[6].Value, $p[7].Value }") % (int(hours), names)
    try:
        if run is None:
            import subprocess
            r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                               text=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            raw = r.stdout
        else:
            raw = run(ps)
    except Exception as e:  # noqa: BLE001 - the export goes on without it
        return f"not read: {type(e).__name__}\n"
    lines = crash_lines(raw)
    head = f"Crashes of {', '.join(CRASH_EXES)} in the Windows event log, last {int(hours)} h (only these fields):\n"
    return head + ("\n".join(lines) if lines else "none") + "\n"


def export_diagnostics(paths: dict, state: dict, dest_dir: Path) -> Path:
    """Zip everything needed to debug a session: logs, last sessions, rules, store, live state."""
    import platform
    import zipfile
    from . import ade
    dest_dir.mkdir(parents=True, exist_ok=True)
    out = dest_dir / f"TruckerLife-diagnostic-{datetime.now():%Y%m%d-%H%M%S}.zip"   # 2026-11-05: the app's name now
    data = state.get("data") or {}
    summary = {"app_version": ade.VERSION, "created": datetime.now().isoformat(timespec="seconds"),
               "platform": platform.platform(), "python": platform.python_version(),
               "paths": {k: str(v) for k, v in paths.items()}, "state": state}
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("summary.json", json.dumps(summary, indent=2, ensure_ascii=False, default=str))
        for key in ("log", "rules", "store", "trucks"):
            p = paths.get(key)
            if p and Path(p).is_file():
                z.write(p, Path(p).name)
        data_dir = paths.get("data")
        # 0.73.52: what a bug report needs besides the logs - the settings, the driver's needs / inventory, the mod scan
        for name in ("activity.log", "needs.json", "mod_scan.json", "game_weather.json", "devtools.log"):
            if data_dir and (Path(data_dir) / name).is_file():
                z.write(Path(data_dir) / name, name)
        if data_dir and (Path(data_dir) / "settings.json").is_file():
            try:                                              # without anything secret (tokens, keys, passwords)
                st = json.loads((Path(data_dir) / "settings.json").read_text(encoding="utf-8"))
                st = {k: ("<hidden>" if any(w in k.lower() for w in ("token", "key_api", "api_key", "password", "secret"))
                          else v) for k, v in st.items()}
                z.writestr("settings.json", json.dumps(st, indent=2, ensure_ascii=False, default=str))
            except (OSError, ValueError):
                pass
        try:
            import importlib                               # the cab-objects scan (Driver's needs) - by name
            mod_paths = importlib.import_module(".mod_scan", __package__).mod_paths
            mods = {k: (Path(p).stat().st_size if Path(p).is_file() else "folder") for k, p in mod_paths().items()}
        except Exception as e:  # noqa: BLE001 - a missing game folder must not stop the export
            mods = {"error": str(e)}
        z.writestr("mods.json", json.dumps(mods, indent=2, ensure_ascii=False))
        # 0.78.0 (the maintainer: "the script in the export" - "do not compromise players"): our exes' crash records only
        z.writestr("windows_crashes.txt", windows_crashes())
        # 0.50.1: the game's own log says which mods it loaded (economy / parking / traffic) and why one failed
        docs = Path(os.environ.get("USERPROFILE") or Path.home()) / "Documents" / "American Truck Simulator"
        for name in ("game.log.txt", "game.crash.txt"):
            if (docs / name).is_file():
                z.write(docs / name, name)
        probe_log = data.get("bank.log")
        if not (probe_log and Path(probe_log).is_file()):
            try:                                     # 0.74.21: the probe's folder itself (SPF 1.2.7 bank had no "log")
                from .autostart import find_probe_dir
                pdir = find_probe_dir()
                cands = [Path(pdir) / "logs" / n for n in ("TruckerLifeCore.log", "SPFProbe.log")] + [Path(pdir) / "SPFProbe.log"] if pdir else []
                probe_log = next((str(c) for c in cands if c.is_file()), None)
            except Exception:  # noqa: BLE001 - the export goes on without it
                probe_log = None
        # 0.74.23.15 (the maintainer: "I cannot use Enter and PgUp"): who holds which key - every SPF plugin's own settings
        # (keybinds: ours, MotionCab, ...) and the game's controls of the newest profile
        try:
            from .autostart import find_probe_dir
            pdir = find_probe_dir()
            if pdir:
                for f in Path(pdir).parent.glob("*/config/settings.json"):
                    z.write(f, f"keys/spf_{f.parent.parent.name}_settings.json")
        except Exception:  # noqa: BLE001 - the export goes on without them
            pass
        try:
            ctl = sorted(docs.glob("*profiles/*/controls.sii"), key=lambda f: f.stat().st_mtime)[-1:]
            for f in ctl:
                z.write(f, "keys/game_controls.sii")
        except Exception:  # noqa: BLE001
            pass
        try:                                     # 0.74.24: SPF's own log and every SPF plugin's (MotionCab ...)
            from .autostart import find_probe_dir
            pdir = find_probe_dir()
            if pdir:
                plugins = Path(pdir).parent.parent
                for f in [plugins / "spfAssets" / "logs" / "framework.log"] + sorted(plugins.glob("spfPlugins/*/logs/*.log")):
                    if f.is_file() and f.name not in ("SPFProbe.log", "TruckerLifeCore.log"):
                        z.write(f, f"spf_logs/{f.parent.parent.name}_{f.name}")
                for f in sorted(plugins.glob("*.log")):
                    z.write(f, f"plugin_logs/{f.name}")
                look = plugins / "spfPlugins" / "TruckerLifeLook"      # 2026-11-10: our graphics plugin keeps its own
                for n in ("TruckerLifeLook.log", "look.ini", "look_weather.txt"):     # files in its folder
                    if (look / n).is_file():
                        z.write(look / n, f"spf_logs/TruckerLifeLook_{n}")

        except Exception:  # noqa: BLE001 - the export goes on without them
            pass
        if probe_log and Path(probe_log).is_file():
            z.write(probe_log, Path(probe_log).name)
            # 0.74.22.2: the render inventory's captures (probe 0.8.77, Settings > Debug > Graphics research)
            caps = sorted(Path(probe_log).parent.glob("render_inventory_*.txt"), key=lambda f: f.stat().st_mtime)[-4:]
            for f in caps:
                z.write(f, f"render/{f.name}")
        sessions = paths.get("sessions")
        if sessions and Path(sessions).is_dir():
            # the last sessions that actually got data (the newest are often empty: the app started without the game)
            full = [d for d in Path(sessions).iterdir() if d.is_dir() and (d / "raw.ndjson").is_file()
                    and (d / "raw.ndjson").stat().st_size > 0]
            recent = sorted(full, key=lambda d: d.stat().st_mtime)[-2:]
            for folder in recent:
                for f in folder.iterdir():
                    if f.is_file():
                        z.write(f, f"sessions/{folder.name}/{f.name}")
    return out


def send_diagnostics(zip_path, version: str, base: str | None = None, timeout: float = 90, token: str | None = None) -> dict:
    """0.76.0: POST a diagnostics zip to the licence server's /v1/diag. The server keeps it privately for 30 days and
    posts it with a ticket code in the private support channel. -> {"ok": True, "code": "TL-XXXX"} or {"ok": False,
    "error": ...} (offline / rate_limited / too_big / ...). Only ever called after the player confirmed."""
    import urllib.error
    import urllib.request
    if base is None:
        from .licences import WORKER as base
    req = urllib.request.Request(base + "/v1/diag", Path(zip_path).read_bytes(),
                                 {"Content-Type": "application/zip", "User-Agent": "TruckerLife-app",
                                  "X-TL-Version": str(version)}, method="POST")
    if token:                                    # 2026-11-09: the dev tier's token = no upload limit on the server
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        raw = e.read()
    except (urllib.error.URLError, OSError):
        return {"ok": False, "error": "offline"}
    try:
        got = json.loads(raw or b"{}")
    except ValueError:
        return {"ok": False, "error": "bad_answer"}
    return got if isinstance(got, dict) else {"ok": False, "error": "bad_answer"}
