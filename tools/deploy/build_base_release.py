"""0.74.26 (docs/ADDONS.md "Updates"): one Trucker Life Base release, signed, ready for GitHub (Shadow1719/ats-trucker-life).

    python tools/deploy/build_base_release.py --version 0.74.26.1 [--dist C:/ade/nuitka-base/base_launcher.dist]
                                              [--pack <name>.datapack.zip ...]

1. stamps the compiled folder: tl_version.txt (the version the app reports) and companion/assets/.tl_assets (the
   assets' hash - an update downloads them only when they changed);
2. writes C:/ade/base-release/<version>/: compiled.zip (the folder without its assets), assets-<hash>.zip,
   release.json (names + SHA-256) and release.sig (Ed25519, C:/ade/keys/tl_addon_ed25519.seed - never in git);
   the data packs (--pack) go next to them and into release.json's "packs" with their SHA-256 - the app installs
   no pack the signed manifest does not name (security audit SEC-02), and only into the content folders
   (companion/updater.py pack_path_ok: checked here too, so a pack the app would refuse never ships);
3. builds the installer from the stamped folder (tools/installer/build_base_installer.py) into the same folder.
4. 2026-11-05: --upload <test|public> puts the release on our own store (the licence server's R2, served by
   /v1/releases/<channel>): the files under releases/<channel>/<version>/ and the channel's index.json (newest first).
   "test" = the dev tier only; "public" = everybody - only at the launch (the maintainer sets the date).
The app (updater.latest + release_manifest.compiled_from) installs only a release that carries this signature."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from companion import addon_keys, ed25519  # noqa: E402
from companion import compiled_update as cu  # noqa: E402
from companion.updater import pack_path_ok  # noqa: E402

KEY = Path(r"C:\ade\keys\tl_addon_ed25519.seed")
REPO = "Shadow1719/ats-trucker-life"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build a signed Trucker Life Base release")
    ap.add_argument("--version", required=True)
    ap.add_argument("--dist", default=r"C:\ade\nuitka-base\base_launcher.dist")
    ap.add_argument("--out", default=r"C:\ade\base-release")
    ap.add_argument("--no-installer", action="store_true")
    ap.add_argument("--pack", nargs="*", default=[], help="data packs (<name>.datapack.zip) to sign into the release")
    ap.add_argument("--upload", choices=("test", "public"), help="put it on our store's channel (wrangler, logged in)")
    ap.add_argument("--notes", default="", help="the release notes the app shows (text or @file)")
    ap.add_argument("--upload-only", action="store_true", help="upload an already built <out>/<version> folder")
    a = ap.parse_args(argv)
    if a.upload_only:
        if not a.upload:
            raise SystemExit("--upload-only needs --upload <channel>")
        return upload(Path(a.out) / a.version.lstrip("v"), a.version.lstrip("v"), a.upload, a.notes)
    for pk in a.pack:
        check_pack(Path(pk))
    dist, version = Path(a.dist), a.version.lstrip("v")
    if not (dist / "TruckerLife.exe").is_file():
        raise SystemExit(f"not a compiled Base folder: {dist}")
    stale = dist / "TruckerLifeBase.exe"              # 2026-11-05: the EXE's old name - an older build left in the folder
    if stale.is_file():
        stale.unlink()
        print(f"removed the old EXE name: {stale}")
    seed = bytes.fromhex(KEY.read_text(encoding="ascii").strip())
    if ed25519.public_key(seed) != addon_keys.PUBLIC:
        raise SystemExit("the signing key does not match companion/addon_keys.PUBLIC")
    out = Path(a.out) / version
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    # 0. the core (closed, the maintainer 2026-11-03): its own release asset, named in the signed manifest - out of the folder
    # the installer and compiled.zip are made from (core_fetch.py downloads it at the first start)
    core_src = dist / "companion" / "core" / "TruckerLifeCore.dll"
    if not core_src.is_file():
        raise SystemExit(f"no core in {dist} (build_framework copies it in)")
    core_name = f"TruckerLifeCore-{version}.dll"
    shutil.copy2(core_src, out / core_name)
    parked = out.parent / f".core-parked-{version}"
    if parked.exists():
        shutil.rmtree(parked)
    shutil.move(str(dist / "companion" / "core"), str(parked))
    try:
        rc = _release(a, dist, version, seed, out, core_name)
    finally:
        shutil.move(str(parked), str(dist / "companion" / "core"))           # the folder as it was (local runs)
    if rc == 0 and a.upload:
        rc = upload(out, version, a.upload, a.notes)
    return rc


BUCKET = "trucker-life-addons"
WORKER_DIR = ROOT / "services" / "licence-worker"


def _wrangler(args: str) -> None:
    subprocess.run(f"npx wrangler@4 r2 object {args} --remote", shell=True, check=True, cwd=str(WORKER_DIR))


def index_with(index: list, version: str, files: list[str], notes: str, date: str) -> list:
    """The channel's index.json with this release first (a re-upload of the same version replaces it)."""
    from companion.updater import parse_version
    rest = [r for r in index if isinstance(r, dict) and str(r.get("version")) != version]
    rest.append({"version": version, "notes": notes, "date": date, "files": files})
    return sorted(rest, key=lambda r: parse_version(str(r.get("version"))), reverse=True)


def upload(out: Path, version: str, channel: str, notes: str = "") -> int:
    """The release's files (no installer - it is not an update) to R2, then the channel's index.json."""
    import tempfile
    import time
    if notes.startswith("@"):
        notes = Path(notes[1:]).read_text(encoding="utf-8")
    if not (out / "release.json").is_file() or not (out / "release.sig").is_file():
        raise SystemExit(f"not a built release: {out}")
    files = sorted(p.name for p in out.iterdir() if p.is_file() and not p.name.lower().endswith(".exe"))
    for n in files:
        print(f"  upload {channel}/{version}/{n}")
        _wrangler(f'put "{BUCKET}/releases/{channel}/{version}/{n}" --file "{out / n}"')
    with tempfile.TemporaryDirectory() as td:
        idx = Path(td) / "index.json"
        try:
            _wrangler(f'get "{BUCKET}/releases/{channel}/index.json" --file "{idx}"')
            index = json.loads(idx.read_text(encoding="utf-8"))
        except (subprocess.CalledProcessError, OSError, ValueError):
            index = []                                                 # the channel's first release
        new = index_with(index if isinstance(index, list) else [], version, files, notes,
                         time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        idx.write_text(json.dumps(new, indent=1), encoding="utf-8")
        _wrangler(f'put "{BUCKET}/releases/{channel}/index.json" --file "{idx}" --content-type application/json')
    print(f"Base {version} is on the '{channel}' channel ({len(files)} files).")
    return 0


def check_pack(pack: Path) -> None:
    """A data pack the app will install: <name>.datapack.zip, every file in a content folder (pack_path_ok)."""
    if not pack.name.endswith(".datapack.zip") or not pack.is_file():
        raise SystemExit(f"not a data pack: {pack}")
    with zipfile.ZipFile(pack) as z:
        bad = [n for n in z.namelist() if not n.endswith("/") and not pack_path_ok(n)]
    if bad:
        raise SystemExit(f"{pack.name}: files the app would refuse (outside the content folders, or code): {bad[:5]}")


def pack_entries(packs, out: Path) -> list[dict]:
    """The packs copied next to the release, as release.json lists them."""
    got = []
    for pk in packs:
        pk = Path(pk)
        shutil.copy2(pk, out / pk.name)
        got.append({"name": pk.name, "sha256": hashlib.sha256((out / pk.name).read_bytes()).hexdigest()})
    return got


def _release(a, dist: Path, version: str, seed: bytes, out: Path, core_name: str) -> int:
    # 1. the stamps
    (dist / cu.VERSION_FILE).write_text(version, encoding="utf-8")
    assets = dist / "companion" / "assets"
    ah = cu.assets_hash(assets)
    (assets / cu.ASSETS_MARK).write_text(ah, encoding="utf-8")
    # 2. the files
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(dist.rglob("*")):
            rel = f.relative_to(dist).as_posix()
            if f.is_file() and not rel.startswith("companion/assets/"):
                z.write(f, rel)
    (out / "compiled.zip").write_bytes(buf.getvalue())
    aname = f"assets-{ah[:16]}.zip"
    abuf = io.BytesIO()
    with zipfile.ZipFile(abuf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(assets.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(assets).as_posix())
    (out / aname).write_bytes(abuf.getvalue())
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()   # noqa: E731
    manifest = {"format": 1, "version": version,
                "compiled": {"zip": "compiled.zip", "sha256": sha(out / "compiled.zip"), "assets": ah,
                             "assets_zip": aname, "assets_sha256": sha(out / aname)},
                "core": {"dll": core_name, "sha256": sha(out / core_name)},
                "packs": pack_entries(getattr(a, "pack", []), out)}
    raw = json.dumps(manifest, indent=1).encode("utf-8")
    (out / "release.json").write_bytes(raw)
    (out / "release.sig").write_text(ed25519.sign(seed, raw).hex(), encoding="ascii")
    # 3. the installer, from the stamped folder
    if not a.no_installer:
        subprocess.run([sys.executable, str(ROOT / "tools" / "installer" / "build_base_installer.py"), "--dist", str(dist),
                        "--out", str(out), "--version", version], check=True)
    files = sorted(p.name for p in out.iterdir())
    print(f"Base {version}: {out}\n  " + "\n  ".join(f"{n}  {(out / n).stat().st_size / 1e6:.1f} MB" for n in files))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
