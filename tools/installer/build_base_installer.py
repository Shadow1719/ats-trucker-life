"""Build the Trucker Life Base installer (0.74.26, docs/MODULAR_BASE.md).

    python tools/installer/build_base_installer.py [--dist C:/ade/nuitka-base/base_launcher.dist] [--out C:/ade/installer-out]

Takes the COMPILED Base folder (tools/deploy/build_base_nuitka.bat - no source inside, checked here again) and makes
TruckerLifeBase_Setup_<version>.exe with Inno Setup 6 (TruckerLifeBase.iss). The WebView2 bootstrapper comes from the
installer cache (the same one the dev installer uses)."""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from build_installer import CACHE, ISCC  # noqa: E402


def version() -> str:
    m = re.search(r'^VERSION\s*=\s*"([^"]+)"', (ROOT / "companion" / "ade.py").read_text(encoding="utf-8"), re.M)
    return m.group(1) if m else "0.0.0"


def check_dist(dist: Path, core_inside: bool = False) -> None:
    """The folder must be the compiled Base: its EXE and no .py source of ours. 0.74.26 (the maintainer 2026-11-03: "the core
    stays closed"): no core inside either - the app downloads it from the signed release (core_fetch.py)."""
    if not core_inside and (dist / "companion" / "core" / "TruckerLifeCore.dll").exists():
        raise SystemExit("the core is inside the folder - the installer ships without it (build_base_release.py)")
    for need in ("TruckerLife.exe", "THIRD_PARTY_NOTICES.md"):
        if not (dist / need).is_file():
            raise SystemExit(f"not a compiled Base folder: {need} missing in {dist}")
    src = [p for p in dist.rglob("*.py")]
    if src:
        raise SystemExit("source files in the compiled folder:\n  " + "\n  ".join(str(p) for p in src[:20]))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build the Trucker Life Base installer")
    ap.add_argument("--dist", default=r"C:\ade\nuitka-base\base_launcher.dist")
    ap.add_argument("--out", default=r"C:\ade\installer-out")
    ap.add_argument("--version", help="the release's version (build_base_release.py); default: the app's")
    ap.add_argument("--core-inside", action="store_true",
                    help="a TEST installer for the NAS with the core inside (no GitHub release to download it from yet); "
                         "never for a public release")
    a = ap.parse_args(argv)
    dist, out = Path(a.dist), Path(a.out)
    check_dist(dist, a.core_inside)
    if a.core_inside and a.version:
        (dist / "tl_version.txt").write_text(a.version, encoding="utf-8")   # what the test app reports
    iscc = next((p for p in ISCC if p.is_file()), None)
    if iscc is None:
        raise SystemExit("Inno Setup 6 (ISCC.exe) not found")
    wv2 = CACHE / "MicrosoftEdgeWebView2Setup.exe"
    if not wv2.is_file():
        raise SystemExit(f"missing {wv2}")
    out.mkdir(parents=True, exist_ok=True)
    v = a.version or version()
    subprocess.run([str(iscc), f"/DAppVersion={v}", f"/DDist={dist}", f"/DWebView2={wv2}", f"/O{out}",
                    str(HERE / "TruckerLifeBase.iss")], check=True)
    exe = out / f"TruckerLife_Setup_{v}.exe"
    print(f"installer: {exe} ({exe.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
