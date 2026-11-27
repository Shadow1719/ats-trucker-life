"""Build the Windows installer (0.74.2, the maintainer: "a real installer; the NAS for now, GitHub at release").

    python tools/installer/build_installer.py [--channel test|stable] [--nas \\\\192.0.2.1\\AI\\trucker-life\\updates]
                                              [--out C:\\ade\\installer-out] [--publish]

What gets installed is exactly what runs on the dev / a test PC - the app SOURCE + a Python of its own - so the
updater keeps working the same way (app.zip over the source) and development does not change:
* runtime\\  = the official Python embeddable zip (same version as the dev Python) + Tk (copied from the dev Python,
              the embeddable one has none) + the packages of requirements.txt installed from local wheels;
* app.zip    = the newest published build (the NAS test channel's latest.json; GitHub later) + its TruckerLifeCore.dll;
* the WebView2 bootstrapper (Microsoft's, ~2 MB) - run only if the runtime is missing.
The runtime is TESTED before the installer is made (it imports Tk, webview, pythonnet, numpy, Pillow, miniaudio and the
app's own modules with the assembled Python). The cache (downloads, wheels) is C:\\ade\\installer-cache.
Inno Setup 6 (ISCC.exe) compiles TruckerLife.iss into TruckerLife_Setup_<version>.exe.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CACHE = Path(r"C:\ade\installer-cache")
NAS = r"\\192.0.2.1\AI\trucker-life\updates"
PYVER = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
ISCC = [Path.home() / r"AppData\Local\Programs\Inno Setup 6\ISCC.exe", Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe")]


def runtime(stage: Path) -> Path:
    """The app's own Python: embeddable + Tk + packages, verified."""
    rt = stage / "runtime"
    emb = CACHE / f"python-{PYVER}-embed-amd64.zip"
    if not emb.is_file():
        raise SystemExit(f"missing {emb} (download it from python.org/ftp/python/{PYVER}/)")
    with zipfile.ZipFile(emb) as z:
        z.extractall(rt)
    base = Path(sys.base_prefix)
    for f in (base / "DLLs").iterdir():                          # Tk: the module, Tcl / Tk and their helpers
        if f.name == "_tkinter.pyd" or f.name.lower().startswith(("tcl", "tk", "zlib", "libtommath")):
            shutil.copy2(f, rt / f.name)
    shutil.copytree(base / "Lib" / "tkinter", rt / "Lib" / "tkinter", ignore=shutil.ignore_patterns("test", "__pycache__"))
    shutil.copytree(base / "tcl", rt / "tcl", ignore=shutil.ignore_patterns("*demos*"))
    pth = next(rt.glob("python*._pth"))
    zipname = next(rt.glob("python*.zip")).name
    # the app runs as "-m companion.ade" from ..\app; Lib holds tkinter, Lib\site-packages the packages
    pth.write_text(f"{zipname}\n.\nLib\nLib\\site-packages\n..\\app\nimport site\n", encoding="ascii")
    subprocess.run([sys.executable, "-m", "pip", "install", "--no-index", "--find-links", str(CACHE / "wheelhouse"),
                    "--target", str(rt / "Lib" / "site-packages"), "-r", str(HERE / "requirements.txt"), "--quiet",
                    "--disable-pip-version-check"], check=True)
    return rt


def verify(rt: Path, app: Path) -> None:
    code = ("import tkinter, webview, clr, numpy, PIL, miniaudio; r = tkinter.Tk(); r.destroy(); "
            "import sys; sys.path.insert(0, '.'); import importlib, pkgutil, companion; "
            "[importlib.import_module('companion.' + m.name) for m in pkgutil.iter_modules(companion.__path__) "
            "if not m.name.startswith('test_') and not m.name.endswith('_launcher') and m.name not in ('__main__', 'sniffer')]; "
            "print('runtime ok', tkinter.TkVersion)")
    r = subprocess.run([str(rt / "python.exe"), "-c", code], cwd=app, capture_output=True, text=True, timeout=300)
    if r.returncode != 0 or "runtime ok" not in r.stdout:
        raise SystemExit("the runtime does not work, no installer made:\n" + (r.stderr or r.stdout)[-3000:])
    print(r.stdout.strip())


def latest_build(nas: Path, stage: Path) -> dict:
    info = json.loads((nas / "latest.json").read_text(encoding="utf-8"))
    d = nas / info["version"]
    shutil.copyfile(d / info["zip"], stage / "app.zip")
    if info.get("probe"):
        shutil.copyfile(d / info["probe"], stage / "TruckerLifeCore.dll")
    return info


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--channel", choices=("test", "stable"), default="test")
    ap.add_argument("--nas", default=NAS)
    ap.add_argument("--out", default=r"C:\ade\installer-out")
    ap.add_argument("--publish", action="store_true", help="copy the setup to <nas>\\..\\installer")
    a = ap.parse_args()
    stage = Path(a.out) / "stage"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    info = latest_build(Path(a.nas), stage)
    with zipfile.ZipFile(stage / "app.zip") as z:                  # the build's own source, to verify the runtime with
        z.extractall(stage / "check")
    rt = runtime(stage)
    verify(rt, stage / "check" / "app")
    # 0.74.9: our name and icon in Task Manager / the taskbar (a branded copy of pythonw.exe, companion/exe_brand.py)
    sys.path.insert(0, str(stage / "check" / "app"))
    from companion import exe_brand
    exe_brand.make(rt / "pythonw.exe", rt / exe_brand.NAME, stage / "check" / "app" / "companion" / "assets" / "icon.ico",
                   info["version"])
    shutil.rmtree(stage / "check")
    shutil.copyfile(CACHE / "MicrosoftEdgeWebView2Setup.exe", stage / "MicrosoftEdgeWebView2Setup.exe")
    iscc = next((p for p in ISCC if p.is_file()), None)
    if iscc is None:
        raise SystemExit("Inno Setup 6 not found (winget install JRSoftware.InnoSetup)")
    ver = info["version"]
    r = subprocess.run([str(iscc), f"/DAppVersion={ver}", f"/DChannel={a.channel}", f"/DNas={a.nas}",
                        f"/DStage={stage}", f"/O{a.out}", f"/FTruckerLife_Setup_{ver}", str(HERE / "TruckerLife.iss")],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit("ISCC failed:\n" + (r.stdout + r.stderr)[-3000:])
    setup = Path(a.out) / f"TruckerLife_Setup_{ver}.exe"
    print(f"installer: {setup} ({setup.stat().st_size // 1_000_000} MB)")
    if a.publish:
        dst = Path(a.nas).parent / "installer"
        dst.mkdir(exist_ok=True)
        shutil.copyfile(setup, dst / setup.name)
        print(f"published: {dst / setup.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
