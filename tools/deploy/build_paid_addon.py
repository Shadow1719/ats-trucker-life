"""2026-11-03 (services/licence-worker, companion/licences.py): a paid addon as a signed .tladdon whose manifest says
"licence": true (the Framework loads it only with a licence on that PC), uploaded to the Worker's private store as
<addon>/package.tladdon - where licences.activate downloads it from.

    python tools/deploy/build_paid_addon.py --id test_addon --name "Licence test addon" --version 1.0 \
        --file companion/tl_test_addon.py [--upload]

Signed with our addon key (C:/ade/keys/tl_addon_ed25519.seed - never in git). --upload runs wrangler (logged in)."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from companion import addon_keys, addons, ed25519  # noqa: E402

KEY = Path(r"C:\ade\keys\tl_addon_ed25519.seed")
BUCKET = "trucker-life-addons"
WORKER = ROOT / "services" / "licence-worker"


def build(addon: str, name: str, version: str, root: Path, files: list[Path], out: Path, description: str = "") -> Path:
    seed = bytes.fromhex(KEY.read_text(encoding="ascii").strip())
    if ed25519.public_key(seed) != addon_keys.PUBLIC:
        raise SystemExit("the addon key does not match companion/addon_keys.py")
    payload = {}
    for f in files:
        rel = Path(f).as_posix()                              # companion/<module>.py / .pyd
        if not rel.startswith("companion/") or ".." in Path(rel).parts:
            raise SystemExit(f"{rel}: an addon's files are companion/<module>")
        payload[rel] = (root / f).read_bytes()
    man = {"format": addons.FORMAT, "id": addon, "name": name, "version": version, "kind": "module",
           "licence": True, "description": description,
           "files": {rel: hashlib.sha256(raw).hexdigest() for rel, raw in payload.items()}}
    raw = json.dumps(man, indent=1).encode()
    out.mkdir(parents=True, exist_ok=True)
    pkg = out / f"{addon}-{version}.tladdon"
    with zipfile.ZipFile(pkg, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(addons.MANIFEST, raw)
        z.writestr(addons.SIGNATURE, ed25519.sign(seed, raw).hex())
        for rel, data in payload.items():
            z.writestr(addons.PAYLOAD + rel, data)
    addons.check(raw, ed25519.sign(seed, raw).hex())            # our own check passes
    return pkg


def upload(pkg: Path, addon: str) -> None:
    cmd = f'npx wrangler@4 r2 object put "{BUCKET}/{addon}/package.tladdon" --file "{pkg}" --remote'
    subprocess.run(cmd, shell=True, check=True, cwd=WORKER)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--version", required=True)
    ap.add_argument("--description", default="")
    ap.add_argument("--root", required=True, type=Path)
    ap.add_argument("--file", action="append", required=True, type=Path)
    ap.add_argument("--out", type=Path, default=Path(r"C:\ade\paid-addons"))
    ap.add_argument("--upload", action="store_true")
    a = ap.parse_args()
    pkg = build(a.id, a.name, a.version, a.root, a.file, a.out, a.description)
    print("built", pkg)
    if a.upload:
        upload(pkg, a.id)
        print("uploaded", f"{BUCKET}/{a.id}/package.tladdon")


if __name__ == "__main__":
    main()
