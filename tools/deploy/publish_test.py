"""Publish a test build to the NAS test channel (no GitHub): a test PC's app picks it up at start when
Settings > Updates > channel = Test (NAS).

    python tools/deploy/publish_test.py [--notes "what to test"] [--probe <TruckerLifeCore.dll>] [--pack <x.datapack.zip> ...]
                                        [--dir \\\\192.0.2.1\\AI\\trucker-life\\updates]

* The version is <app VERSION>.<n>: 0.40.0.1, 0.40.0.2 ... (n counts up while VERSION stays the same).
  It is written into companion/ade.py inside the archive, so the installed build knows it is that test build.
* app.zip = the git files of the working tree as it is now (tracked + new, not ignored) that the app NEEDS TO RUN,
  under app/ (ship_filter below: no docs/, no ROADMAP / CHANGELOG / handoff, no probe sources, no tests, no build
  tooling - 2026-10-28, the bundle is also what the public installer ships, so it carried our whole research and
  plans). --list prints what would go in and publishes nothing. Before publishing, the build is unpacked and every
  companion module imported (smoke test), else nothing is published.
* Layout: <dir>/latest.json, <dir>/<version>/{app.zip, TruckerLifeCore.dll, notes.txt}, <dir>/packs/*.datapack.zip.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DIR = r"\\192.0.2.1\AI\trucker-life\updates"


def app_version() -> str:
    return re.search(r'^VERSION = "([^"]+)"', (ROOT / "companion" / "ade.py").read_text(encoding="utf-8"), re.M).group(1)


def next_version(updates: Path) -> str:
    base = app_version()
    try:
        last = json.loads((updates / "latest.json").read_text(encoding="utf-8")).get("version", "")
    except (OSError, ValueError):
        last = ""
    n = int(last.rsplit(".", 1)[1]) + 1 if last.startswith(base + ".") and last.count(".") == 3 else 1
    return f"{base}.{n}"


# What the installed app needs: the companion package (without its tests and fixtures), the phone map's tiles, the two
# tool folders the app imports at run time (economy_mod -> tools/scs-defs, save_inspector -> tools/scs-save-inspector/src),
# and the root files the player or the launcher uses. Everything else stays home.
SHIP_DIRS = ("companion/", "phone-map/", "tools/scs-defs/", "tools/scs-save-inspector/src/",
             "devtools/")              # 0.74.25.29: the Dev Tools window (test channel only; never in a Base build)
SHIP_ROOT = {"README.md", "THIRD_PARTY_NOTICES.md", "ade.bat", "run.bat", "start_outside_game.bat", "version_info.txt"}


def ship_filter(rel: str, edition: str = "dev") -> bool:
    """True when a repo file (posix path, relative to ROOT) belongs in app.zip. 0.74.25.29: a Base build never holds
    the Dev Tools (without devtools/ the app is the Base edition - companion/edition.py)."""
    rel = rel.replace("\\", "/")
    if edition == "base" and rel.startswith("devtools/"):
        return False
    if "/" not in rel:
        return rel in SHIP_ROOT
    parts = rel.split("/")
    if parts[-1].startswith("test_") or "fixtures" in parts[:-1]:
        return False                                            # tests and their fixtures, wherever they live
    return rel.startswith(SHIP_DIRS)


def ship_list(edition: str = "dev") -> list[str]:
    try:
        listed = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT,
                                capture_output=True)
    except FileNotFoundError:
        listed = None
    if listed is not None and listed.returncode == 0:
        files = listed.stdout.decode().split("\0")
    else:
        # Source release ZIPs have no .git. Use only their explicit public-source inventory;
        # scanning the checkout recursively could pick up local settings or credentials.
        inventory = ROOT / "SOURCE_FILES.txt"
        if not inventory.is_file():
            raise RuntimeError("Cannot list source files: Git is unavailable and SOURCE_FILES.txt is missing.")
        files = inventory.read_text(encoding="utf-8").splitlines()
        for rel in files:
            if not rel or "\\" in rel or ":" in rel or rel.startswith("/") or any(
                    part in {"", ".", ".."} for part in rel.split("/")):
                raise ValueError("Unsafe path in SOURCE_FILES.txt")
    return [rel for rel in files if rel and ship_filter(rel, edition)]


def build_zip(version: str, edition: str = "dev") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in ship_list(edition):
            f = ROOT / rel
            if not f.is_file():
                continue                                        # deleted in the working tree
            data = f.read_bytes()
            if edition == "base" and rel == "THIRD_PARTY_NOTICES.md":     # 0.74.26: the public Base's own credits
                data = (ROOT / "docs" / "BASE_THIRD_PARTY_NOTICES.md").read_bytes()
            if rel == "companion/ade.py":
                data = re.sub(rb'^VERSION = "[^"]+"', f'VERSION = "{version}"'.encode(), data, count=1, flags=re.M)
            z.writestr(f"app/{rel}", data)
    return buf.getvalue()


def smoke_test(data: bytes) -> None:
    """Unpack the build to a temp folder and import every companion module with the real Python."""
    import sys
    import tempfile
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            z.extractall(tmp)
        code = ("import importlib, pkgutil, companion; "
                "[importlib.import_module('companion.' + m.name) for m in pkgutil.iter_modules(companion.__path__) "
                "if not m.name.startswith('test_') and not m.name.endswith('_launcher') "
                "and m.name not in ('__main__', 'sniffer')]; print('smoke ok')")
        # *_launcher modules run something when imported: ade_launcher started the app, which exited with code 0 when
        # one was already running - so before 2026-10-12 this test stopped at the third module and still "passed".
        # sniffer is a developer tool that needs websockets.
        r = subprocess.run([sys.executable, "-c", code], cwd=Path(tmp) / "app", capture_output=True, text=True,
                           timeout=300)
        if r.returncode != 0 or "smoke ok" not in r.stdout:
            raise SystemExit("smoke test failed, nothing published:\n" + (r.stderr or r.stdout)[-2000:])
        # 0.68: also OPEN the app (0.66-0.67.1 crashed at start while every module still imported fine):
        # the window is built, Settings included, then closed. Own data folder, so the real settings are untouched.
        # 0.69.4.1: 25 s (a crash 20 s after the start got through 8 s), and an error dialog is a failure (printed to
        # stderr as a Traceback instead of waiting for OK)
        gui = ("import sys, tkinter as tk\n"
               "from tkinter import messagebox\n"
               "messagebox.showerror = lambda t, m, **k: print('Traceback (error dialog): ' + str(m), file=sys.stderr, flush=True)\n"
               "o = tk.Misc.mainloop\n"
               "def ml(self, n=0):\n"
               "    self.after(25000, self.destroy); print('gui ok', flush=True); o(self, n)\n"
               "tk.Misc.mainloop = ml\n"
               "from companion import ade, cli, desktop_ui\n"
               "data, rules, store = cli._paths(cli.build_parser().parse_args(['desktop']))\n"
               "cli._ensure_rules(rules)\n"
               "desktop_ui.run(rules_path=rules, store_path=store, sessions_dir=data / 'sessions',"
               " ats_dir=ade.default_ats_dir(), log_path=data / 'companion.log')\n")
        # own data AND own home (Documents/.../mod is under it): the test never touches the real mods (0.69.7)
        env = dict(os.environ, LOCALAPPDATA=str(Path(tmp) / "data"), USERPROFILE=str(Path(tmp) / "home"), ATS_NO_WINDOWS="1")
        r = subprocess.run([sys.executable, "-c", gui], cwd=Path(tmp) / "app", capture_output=True, text=True,
                           timeout=180, env=env)
        if r.returncode != 0 or "gui ok" not in r.stdout or "Traceback" in r.stderr:
            raise SystemExit("start-up test failed, nothing published:\n" + (r.stderr or r.stdout)[-2000:])


def publish_compiled(dist: Path, updates: Path, d: Path, version: str) -> dict:
    """0.74.25.49: the compiled (Nuitka) dist next to app.zip - compiled.zip (the dist without companion/assets, plus
    tl_version.txt) and, once per change, updates/assets/assets-<hash>.zip; <version>/compiled.json names them
    (companion/compiled_update.py installs them)."""
    import hashlib
    sys.path.insert(0, str(ROOT))
    from companion import compiled_update as cu
    dist = Path(dist)
    if not (dist / "ade_launcher.exe").is_file():
        raise SystemExit(f"--compiled: no ade_launcher.exe in {dist}")
    assets = dist / "companion" / "assets"
    ah = cu.assets_hash(assets) if assets.is_dir() else ""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(dist.rglob("*")):
            rel = f.relative_to(dist).as_posix()
            if f.is_file() and not rel.startswith("companion/assets/") and rel != cu.VERSION_FILE:
                z.write(f, rel)
        z.writestr(cu.VERSION_FILE, version)
    data = buf.getvalue()
    (d / "compiled.zip").write_bytes(data)
    info = {"zip": "compiled.zip", "sha256": hashlib.sha256(data).hexdigest(), "assets": ah}
    if ah:
        adir = updates / "assets"
        adir.mkdir(exist_ok=True)
        az = adir / f"assets-{ah}.zip"
        if not az.is_file():
            abuf = io.BytesIO()
            with zipfile.ZipFile(abuf, "w", zipfile.ZIP_DEFLATED) as z:
                for f in sorted(assets.rglob("*")):
                    if f.is_file() and f.name != cu.ASSETS_MARK:
                        z.write(f, f.relative_to(assets).as_posix())
                z.writestr(cu.ASSETS_MARK, ah)
            az.write_bytes(abuf.getvalue())
        info["assets_zip"] = f"../assets/{az.name}"
        info["assets_sha256"] = hashlib.sha256(az.read_bytes()).hexdigest()
    (d / "compiled.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    return info


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=DEFAULT_DIR)
    ap.add_argument("--notes", default="")
    ap.add_argument("--probe")
    ap.add_argument("--pack", nargs="*", default=[])
    ap.add_argument("--list", action="store_true", help="print what app.zip would hold and publish nothing")
    ap.add_argument("--compiled", help="0.74.25.49: also publish this Nuitka dist (ade_launcher.dist) as compiled.zip")
    ap.add_argument("--edition", choices=("dev", "base"), default="dev",
                    help="base = the free app: no Dev Tools, published to <dir>/base (never the test channel)")
    a = ap.parse_args()
    if a.edition == "base" and a.dir == DEFAULT_DIR:
        a.dir = str(Path(DEFAULT_DIR) / "base")
    if a.list:
        files = ship_list(a.edition)
        print("\n".join(files))
        print(f"{len(files)} files")
        return 0
    updates = Path(a.dir)
    updates.mkdir(parents=True, exist_ok=True)
    version = next_version(updates)
    d = updates / version
    data = build_zip(version, a.edition)
    smoke_test(data)                                   # never publish a build that cannot even start
    d.mkdir(parents=True, exist_ok=False)
    (d / "app.zip").write_bytes(data)
    if a.probe:
        shutil.copyfile(a.probe, d / "TruckerLifeCore.dll")
    (d / "notes.txt").write_text(a.notes or "", encoding="utf-8")
    if a.compiled:
        c = publish_compiled(Path(a.compiled), updates, d, version)
        print(f"compiled: {c['zip']} ({c['sha256'][:12]}), assets {c.get('assets') or '-'}")
    if a.pack:
        (updates / "packs").mkdir(exist_ok=True)
        for p in a.pack:
            dst = updates / "packs" / Path(p).name
            if not dst.is_file():
                shutil.copyfile(p, dst)
    info = {"version": version, "notes": a.notes, "zip": "app.zip", "probe": "TruckerLifeCore.dll" if a.probe else None,
            "published": time.strftime("%Y-%m-%d %H:%M")}
    tmp = updates / "latest.json.tmp"
    tmp.write_text(json.dumps(info, indent=1), encoding="utf-8")
    tmp.replace(updates / "latest.json")
    print(f"published {version} -> {d}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
