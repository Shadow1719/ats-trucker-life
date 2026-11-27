"""Build a deploy package for a test PC: only the files that changed since a baseline, plus the probe DLL.

    python tools/deploy/make_deploy.py <baseline.zip|folder> <version> [--probe <TruckerLifeCore.dll>] [--out <dir>]

The baseline is what a test PC has now (e.g. the handoff zip's app/ folder). Output:
<out>/TruckerLife_deploy_<version>.zip with files/<relative path>, TruckerLifeCore.dll (optional), deploy.ps1, CHANGED.txt.
"""
from __future__ import annotations

import argparse
import hashlib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKIP_DIRS = {"build", "dist", "__pycache__", ".git", ".pytest_cache"}
SKIP_SUFFIX = {".pyc", ".log"}


def baseline_hashes(base: str) -> dict[str, str]:
    p = Path(base)
    out = {}
    if p.suffix.lower() == ".zip":
        with zipfile.ZipFile(p) as z:
            for n in z.namelist():
                if n.startswith("app/") and not n.endswith("/"):
                    out[n[4:]] = hashlib.sha256(z.read(n)).hexdigest()
    else:
        for f in p.rglob("*"):
            if f.is_file():
                out[f.relative_to(p).as_posix()] = hashlib.sha256(f.read_bytes()).hexdigest()
    return out


def current_files():
    for f in ROOT.rglob("*"):
        rel = f.relative_to(ROOT)
        if f.is_file() and not (set(rel.parts) & SKIP_DIRS) and f.suffix.lower() not in SKIP_SUFFIX:
            yield rel.as_posix(), f


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("baseline")
    ap.add_argument("version")
    ap.add_argument("--probe")
    ap.add_argument("--out", default=str(Path.home() / "Desktop"))
    a = ap.parse_args()
    base = baseline_hashes(a.baseline)
    changed = [(rel, f) for rel, f in current_files() if base.get(rel) != hashlib.sha256(f.read_bytes()).hexdigest()]
    out = Path(a.out) / f"TruckerLife_deploy_{a.version}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for rel, f in sorted(changed):
            z.write(f, "files/" + rel)
        if a.probe:
            z.write(a.probe, "TruckerLifeCore.dll")
        z.write(Path(__file__).with_name("deploy.ps1"), "deploy.ps1")
        z.writestr("CHANGED.txt", "\n".join(("new  " if rel not in base else "chg  ") + rel for rel, _ in sorted(changed)) + "\n")
    print(out, len(changed), "files")
    for rel, _ in sorted(changed):
        print(("new  " if rel not in base else "chg  ") + rel)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
