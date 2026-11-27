"""0.74.26 (docs/FRAMEWORK.md): Trucker Life compiled - the Framework EXE and each free addon as its own signed folder.

    python tools/deploy/build_framework.py [--out C:/ade/framework-build] [--dist C:/ade/nuitka-base] [--skip-host]

1. base_build.py: the Framework's sources (only what base_main reaches), each addon's own sources, externals.txt;
2. the Framework with Nuitka (standalone; it also holds every outside module an addon imports, so a compiled addon
   finds them - the addons are compiled without them);
3. each addon: every one of its modules compiled on its own (nuitka --module, companion.<name>), a manifest with each
   file's SHA-256, signed (C:/ade/keys/tl_addon_ed25519.seed - never in git), into <dist>/addons/<id>/ - the installer
   and the updates carry them, and feature_addons.py loads the ones that are on;
4. the Base core copied in (Nuitka leaves DLLs in data folders out).
Run from a shell with MSVC (build_base_nuitka.bat sets it up)."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))
import base_build  # noqa: E402
from companion import addon_keys, ed25519, modules  # noqa: E402

KEY = Path(r"C:\ade\keys\tl_addon_ed25519.seed")
DIST = "base_launcher.dist"


def host_cmd(app: Path, out: Path, externals: list[str]) -> list[str]:
    # pywebview / pip: never named (Nuitka's own pywebview plugin refuses it - memory nuitka-build); built-ins skipped
    inc = [f"--include-module={m}" for m in externals if m.split(".")[0] not in ("webview", "pip")
           and m not in sys.builtin_module_names]
    return [sys.executable, "-m", "nuitka", str(app / "companion" / "base_launcher.py"),
            "--standalone", "--msvc=latest", "--jobs=4", f"--output-dir={out}",
            "--output-filename=TruckerLife.exe", "--windows-console-mode=disable",
            f"--windows-icon-from-ico={app / 'companion' / 'assets' / 'icon.ico'}",
            "--enable-plugin=tk-inter", "--include-package=companion", "--include-module=hashfs",
            "--include-module=truststore", "--nofollow-import-to=pip",
            "--include-package=clr_loader", "--include-package-data=clr_loader",
            "--include-module=clr", "--include-module=miniaudio", *inc,
            f"--include-data-dir={app / 'companion' / 'assets'}=companion/assets",
            f"--include-data-dir={app / 'companion' / 'data'}=companion/data",
            f"--include-data-dir={app / 'companion' / 'web'}=companion/web",
            f"--include-data-files={app / 'README.md'}=README.md",
            # 0.80.0 (split audit C5): the expense rules' seed (base_main copies it to data/rules.json)
            f"--include-data-files={app / 'companion' / 'rules.example.json'}=companion/rules.example.json",
            f"--include-data-files={app / 'THIRD_PARTY_NOTICES.md'}=THIRD_PARTY_NOTICES.md",
            f"--report={out / 'report.xml'}"]


def compile_addon(src: Path, work: Path, log=print) -> list[Path]:
    """Every module of one addon (src/companion/*.py) -> work/companion/<name>.<abi>.pyd, named companion.<name>."""
    pkg = src / "companion"
    (pkg / "__init__.py").write_text("", encoding="utf-8")          # so Nuitka names them companion.<name>
    out = []
    for f in sorted(pkg.glob("*.py")):
        if f.name == "__init__.py":
            continue
        r = subprocess.run([sys.executable, "-m", "nuitka", "--module", str(f), "--nofollow-imports", "--msvc=latest",
                            f"--output-dir={work / 'build'}", "--remove-output"], cwd=str(src),
                           capture_output=True, text=True)
        if r.returncode:
            raise SystemExit(f"nuitka --module {f.name} failed:\n{r.stdout[-3000:]}\n{r.stderr[-3000:]}")
        got = sorted((work / "build").glob(f"{f.stem}.*.pyd"))
        if not got:
            raise SystemExit(f"nuitka made no .pyd for {f.name}")
        dst = work / "companion" / got[-1].name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(got[-1]), dst)
        out.append(dst)
        log(f"  {f.stem} -> {dst.name}")
    return out


def sign_folder(folder: Path, mod: modules.Module, version: str, seed: bytes) -> dict:
    files = {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in sorted(folder.rglob("*")) if p.is_file() and p.name not in ("addon.json", "addon.sig")}
    man = {"format": 1, "id": mod.id, "name": mod.name or mod.id, "version": version, "kind": "module",
           "description": f"Trucker Life free addon: {mod.name or mod.id}", "files": files}
    raw = json.dumps(man, indent=1, sort_keys=True).encode("utf-8")
    (folder / "addon.json").write_bytes(raw)
    (folder / "addon.sig").write_text(ed25519.sign(seed, raw).hex(), encoding="ascii")
    return man


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build Trucker Life (the Framework + its free addons), compiled")
    ap.add_argument("--out", default=r"C:\ade\base-build")
    ap.add_argument("--dist", default=r"C:\ade\nuitka-base")
    ap.add_argument("--skip-host", action="store_true", help="only the addons (the Framework already compiled)")
    # 2026-11-04 (addon_updates.py): each addon carries the release version, so a per-addon update is "newer" than
    # the one an older installer brought (default: the base version of companion/ade.py)
    ap.add_argument("--version", default="", help="the version the addons are signed with (e.g. 0.74.25.83)")
    ap.add_argument("--addons", default="", help="only these free addons in the build (comma list; default: all) - "
                                                  "a release of the Framework + 1-2 addons (the maintainer 2026-11-03)")
    a = ap.parse_args(argv)
    seed = bytes.fromhex(KEY.read_text(encoding="ascii").strip())
    if ed25519.public_key(seed) != addon_keys.PUBLIC:
        raise SystemExit("the signing key does not match companion/addon_keys.PUBLIC")
    out, dist_root = Path(a.out), Path(a.dist)
    info = base_build.build(out)
    print(f"sources: {info['modules']} Framework modules; addons {info['addons']}; externals {info['externals']}")
    externals = (out / "externals.txt").read_text(encoding="utf-8").split()
    dist = dist_root / DIST
    if not a.skip_host:
        r = subprocess.run(host_cmd(out / "app", dist_root, externals), cwd=str(out / "app"),
                           env={**__import__("os").environ, "PYTHONPATH": f"{out / 'app'};{out / 'app' / 'tools' / 'scs-defs'}"})
        if r.returncode:
            raise SystemExit("the Framework did not compile")
        core = out / "app" / "companion" / "core" / "TruckerLifeCore.dll"
        (dist / "companion" / "core").mkdir(parents=True, exist_ok=True)
        shutil.copy2(core, dist / "companion" / "core" / "TruckerLifeCore.dll")
    from companion.ade import VERSION
    VERSION = a.version or VERSION
    if (dist / "addons").exists():
        shutil.rmtree(dist / "addons")
    only = {x.strip() for x in a.addons.split(",") if x.strip()}
    for mod in modules.MODULES:
        if not mod.removable or mod.tier != "base" or (only and mod.id not in only):
            continue
        src = out / "addons" / mod.id
        if not (src / "companion").is_dir():
            continue
        print(f"addon {mod.id}:")
        work = out / "compiled" / mod.id
        if work.exists():
            shutil.rmtree(work)
        compile_addon(src, work)
        shutil.rmtree(work / "build", ignore_errors=True)
        if (src / "companion" / "assets").is_dir():         # its own files (the tacho voices) ship with it
            shutil.copytree(src / "companion" / "assets", work / "companion" / "assets")
        if (src / "companion" / "data").is_dir():           # 0.80.0 (split audit): its data too (gas stations ...)
            shutil.copytree(src / "companion" / "data", work / "companion" / "data")
        dst = dist / "addons" / mod.id
        shutil.copytree(work, dst)
        man = sign_folder(dst, mod, VERSION, seed)
        print(f"  signed: {len(man['files'])} files")
    print("FRAMEWORK-OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
