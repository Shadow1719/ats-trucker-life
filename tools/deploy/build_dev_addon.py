"""0.74.26 (docs/ADDONS.md): the Dev addon for Trucker Life Base - the dev app as a signed .tladdon package.

    python tools/deploy/build_dev_addon.py [--version 0.74.25.59] [--nas <test channel>] [--out C:/ade/addons-out]

What goes in (the same as the dev installer, so the dev app keeps updating itself from the test channel):
* runtime/  = the app's own Python (tools/installer/build_installer.runtime - embeddable + Tk + the packages), tested
              with the app before anything is packed, plus the branded TruckerLife.exe;
* app/      = the PUBLISHED build of that version (its app.zip from the test channel), and its core - the full one -
              as app/companion/core/TruckerLifeCore.dll (core_swap.py uses it when no dev core was kept);
* addon.json lists every file with its SHA-256, addon.sig = Ed25519 over addon.json with our key
  (C:/ade/keys/tl_addon_ed25519.seed - never in git; the public half is companion/addon_keys.py).
Base installs it from the Addons tab ("Install an addon from a file"); with the addon on, Base starts this app instead
of itself (its data stays %LOCALAPPDATA%\\ATSDriverExpenses)."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "installer"))
from companion import addon_keys, ed25519  # noqa: E402

NAS = r"\\192.0.2.1\AI\trucker-life\updates"
KEY = Path(r"C:\ade\keys\tl_addon_ed25519.seed")
DESCRIPTION = ("The dev app of Trucker Life with every module, for testing what is new. While it is on, Base starts "
               "the dev app instead of itself; switch it off to test Base as players get it.")


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def stage_app(nas: Path, version: str, stage: Path) -> None:
    d = nas / version
    info = json.loads((d / "release.json").read_text(encoding="utf-8")) if (d / "release.json").is_file() else {}
    zname = info.get("zip") or "app.zip"
    with zipfile.ZipFile(d / zname) as z:
        z.extractall(stage)                                       # app/...
    core = d / (info.get("probe") or "TruckerLifeCore.dll")
    if not core.is_file():
        raise SystemExit(f"no core in the published build {d}")
    (stage / "app" / "companion" / "core").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(core, stage / "app" / "companion" / "core" / "TruckerLifeCore.dll")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build the Dev addon (.tladdon) from a published test build")
    ap.add_argument("--version", help="a published version (default: the test channel's latest)")
    ap.add_argument("--nas", default=NAS)
    ap.add_argument("--out", default=r"C:\ade\addons-out")
    ap.add_argument("--copy-to", default=r"\\192.0.2.1\AI\trucker-life\installers", help="'' = keep it local")
    a = ap.parse_args(argv)
    nas, out = Path(a.nas), Path(a.out)
    version = a.version or json.loads((nas / "latest.json").read_text(encoding="utf-8"))["version"]
    seed = bytes.fromhex(KEY.read_text(encoding="ascii").strip())
    if ed25519.public_key(seed) != addon_keys.PUBLIC:
        raise SystemExit("the signing key does not match companion/addon_keys.PUBLIC")
    stage = out / "stage-dev"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    stage_app(nas, version, stage)
    import build_installer as bi
    rt = bi.runtime(stage)                                        # runtime/ next to app/ (its ._pth names ..\app)
    bi.verify(rt, stage / "app")
    sys.path.insert(0, str(stage / "app"))
    from companion import exe_brand
    exe_brand.make(rt / "pythonw.exe", rt / exe_brand.NAME, stage / "app" / "companion" / "assets" / "icon.ico", version)
    # 2026-11-04 (the maintainer: the Dev addon stopped starting - Base's activity.log: "changed: runtime/Lib/site-packages/
    # __pycache__/bottle.cpython-314.pyc"): the runtime test above leaves Python's caches, which Python rewrites at the
    # next start - so they never go into the signed list (Python makes them again; Base skips __pycache__)
    for cache in [p for p in stage.rglob("__pycache__") if p.is_dir()]:
        shutil.rmtree(cache, ignore_errors=True)
    files = {p.relative_to(stage).as_posix(): sha256(p) for p in sorted(stage.rglob("*"))
             if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"}
    manifest = {"format": 1, "id": "dev", "name": "Dev (testing)", "version": version, "kind": "app",
                "description": DESCRIPTION,
                "run": {"exe": f"runtime/{exe_brand.NAME}", "args": ["-m", "companion.ade", "desktop"], "cwd": "app"},
                # security audit SEC-07: Base checks every file at each hand-over, except app/ - the dev app updates
                # that folder itself from its test channel; runtime/ (the program Base starts) stays pinned
                "mutable": ["app/"],
                "files": files}
    raw = json.dumps(manifest, indent=1).encode("utf-8")
    sig = ed25519.sign(seed, raw).hex()
    pkg = out / f"TruckerLife_Dev_{version}.tladdon"
    with zipfile.ZipFile(pkg, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr("addon.json", raw)
        z.writestr("addon.sig", sig)
        for rel in files:
            z.write(stage / rel, "payload/" + rel)
    shutil.rmtree(stage)
    print(f"Dev addon: {pkg} ({pkg.stat().st_size / 1e6:.0f} MB, {len(files)} files)")
    if a.copy_to:
        dst = Path(a.copy_to)
        dst.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(pkg, dst / pkg.name)
        print(f"copied to {dst / pkg.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
