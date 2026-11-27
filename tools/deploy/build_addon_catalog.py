"""2026-11-04 (companion/addon_updates.py): the addon packages + the signed catalog, for the per-addon updates.

    python tools/deploy/build_addon_catalog.py --dist C:/ade/nuitka-base/base_launcher.dist --out <folder>
        [--only weather,radio] [--early weather=2026-12-01[:2026-11-20]] [--merge]

Each signed addon folder the Framework build made (<dist>/addons/<id>: addon.json + addon.sig + its files) becomes
<id>-<version>.tladdon - the same manifest and signature, the files under payload/ - and an entry in catalog.json:
{"version", "file", "sha256", "size", "early"?}. catalog.sig = Ed25519 over catalog.json with our addon key
(C:/ade/keys/tl_addon_ed25519.seed - never in git). --merge keeps the entries of the catalog already in --out for the
addons not built now. --early id=public[:follower]: before that public date the addon comes only from the licence
server, with a Patreon early token (its package goes to R2 early/<id>/package.tladdon: --upload-early).
Nothing is published by this tool except the R2 upload you ask for (the maintainer 2026-11-04: nothing public before the
launch date).

0.79.0 (the maintainer: "many addon updates are coming, sold or not") - addon updates without an app update:
    ... [--dist D] --out <folder> [--merge] [--min-app 0.79.0] [--paid-dir C:/ade/paid-addons --paid-version V
        [--paid needs,cb]] [--upload public|test]
- every entry says "min_app": the app (Framework) it was built with - an older app never takes it (default: VERSION of
  companion/ade.py, the app being released or, for an addon-only update, the one out there);
- the paid addons are listed with "licence": true, their version and SHA-256 only (no file here: the app gets the
  package from /v1/download with its licence, and checks it against this SHA-256);
- --upload <channel>: the packages, then catalog.json + catalog.sig, to R2 addons/<channel>/ (the Worker serves them at
  /v1/addons/<channel>/<name>); --dist may be left out to only add the paid entries / re-sign / upload."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import zipfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from companion import addon_keys, addons, ed25519  # noqa: E402
from companion.addon_updates import CATALOG, CATALOG_SIG  # noqa: E402

KEY = Path(r"C:\ade\keys\tl_addon_ed25519.seed")
BUCKET = "trucker-life-addons"
WORKER = ROOT / "services" / "licence-worker"


def pack(folder: Path, out_dir: Path) -> tuple[dict, Path]:
    """One signed addon folder -> <id>-<version>.tladdon (checked: the signature and every file, as the app will)."""
    raw = (folder / addons.MANIFEST).read_bytes()
    sig = (folder / addons.SIGNATURE).read_text(encoding="ascii").strip()
    m = addons.check(raw, sig)
    if not addons.files_ok(folder, m["files"]):
        raise SystemExit(f"{folder}: its files do not match its signed manifest")
    out_dir.mkdir(parents=True, exist_ok=True)
    pkg = out_dir / f"{m['id']}-{m['version']}.tladdon"
    with zipfile.ZipFile(pkg, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr(addons.MANIFEST, raw)
        z.writestr(addons.SIGNATURE, sig)
        for rel in m["files"]:
            z.write(folder / rel, addons.PAYLOAD + rel)
    return m, pkg


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_early(items) -> dict:
    out = {}
    for it in items or ():
        aid, _, when = it.partition("=")
        pub, _, fol = when.partition(":")
        date.fromisoformat(pub)
        if fol:
            date.fromisoformat(fol)
        out[aid.strip()] = {"public": pub, **({"follower": fol} if fol else {})}
    return out


def paid_entry(pkg: Path, min_app: str) -> tuple[str, dict]:
    """A paid addon's package (build_paid_addons.py) -> its catalog entry: no file, the app downloads it licensed."""
    with zipfile.ZipFile(pkg) as z:
        raw, sig = z.read(addons.MANIFEST), z.read(addons.SIGNATURE).decode("ascii").strip()
    m = addons.check(raw, sig)
    if not m.get("licence"):
        raise SystemExit(f"{pkg.name}: not a paid (licence) package")
    return m["id"], {"version": m["version"], "licence": True, "sha256": sha256(pkg), "size": pkg.stat().st_size,
                     "min_app": min_app}


def build(dist: Path | None, out: Path, seed: bytes, only=(), early: dict | None = None, merge: bool = False,
          min_app: str = "", paid: list | None = None) -> dict:
    if ed25519.public_key(seed) != addon_keys.PUBLIC:
        raise SystemExit("the signing key does not match companion/addon_keys.PUBLIC")
    if not min_app:
        from companion.ade import VERSION
        min_app = VERSION
    entries = {}
    if merge and (out / CATALOG).is_file():
        entries = json.loads((out / CATALOG).read_text(encoding="utf-8")).get("addons") or {}
    out.mkdir(parents=True, exist_ok=True)
    for folder in sorted(p for p in (dist / "addons").iterdir() if p.is_dir()) if dist else ():
        if only and folder.name not in only:
            continue
        m, pkg = pack(folder, out)
        e = {"version": m["version"], "file": pkg.name, "sha256": sha256(pkg), "size": pkg.stat().st_size,
             "min_app": min_app}
        if early and m["id"] in early:
            e["early"] = early[m["id"]]
        entries[m["id"]] = e
    for pkg in paid or ():
        aid, e = paid_entry(pkg, min_app)
        entries[aid] = e
    cat = {"format": 1, "created": date.today().isoformat(), "addons": dict(sorted(entries.items()))}
    raw = json.dumps(cat, indent=1, sort_keys=True).encode("utf-8")
    (out / CATALOG).write_bytes(raw)
    (out / CATALOG_SIG).write_text(ed25519.sign(seed, raw).hex(), encoding="ascii")
    return cat


def r2_put(key: str, path: Path) -> None:
    cmd = f'npx.cmd wrangler@4 r2 object put "{BUCKET}/{key}" --file "{path}" --remote'
    subprocess.run(cmd, shell=True, check=True, cwd=WORKER, capture_output=True)


def upload(out: Path, cat: dict, channel: str) -> None:
    """The free packages first, then the catalog and its signature (an app never sees a catalog before its files)."""
    if channel not in ("public", "test"):
        raise SystemExit(f"no such channel: {channel}")
    for aid, e in cat["addons"].items():
        if e.get("file"):
            r2_put(f"addons/{channel}/{e['file']}", out / e["file"])
            print(f"uploaded addons/{channel}/{e['file']}")
    r2_put(f"addons/{channel}/{CATALOG}", out / CATALOG)
    r2_put(f"addons/{channel}/{CATALOG_SIG}", out / CATALOG_SIG)
    print(f"CATALOG-UPLOADED {channel}: {len(cat['addons'])} addons")


def upload_early(out: Path, cat: dict) -> None:
    for aid, e in cat["addons"].items():
        if e.get("early"):
            cmd = f'npx.cmd wrangler@4 r2 object put "{BUCKET}/early/{aid}/package.tladdon" --file "{out / e["file"]}" --remote'
            subprocess.run(cmd, shell=True, check=True, cwd=WORKER)
            print("uploaded early package", aid, e["version"])
    early = {aid: e["early"] for aid, e in cat["addons"].items() if e.get("early")}
    print("EARLY for wrangler.toml:", json.dumps(early))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Addon packages + the signed catalog (per-addon updates)")
    ap.add_argument("--dist", type=Path, default=None)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--only", default="")
    ap.add_argument("--early", action="append", default=[])
    ap.add_argument("--merge", action="store_true")
    ap.add_argument("--upload-early", action="store_true")
    ap.add_argument("--min-app", default="")
    ap.add_argument("--paid-dir", type=Path, default=None)
    ap.add_argument("--paid-version", default="")
    ap.add_argument("--paid", default="", help="only these paid addons (comma list; default: every package of that version)")
    ap.add_argument("--upload", default="", help="public | test")
    a = ap.parse_args(argv)
    seed = bytes.fromhex(KEY.read_text(encoding="ascii").strip())
    only = {x.strip() for x in a.only.split(",") if x.strip()}
    paid = []
    if a.paid_dir:
        if not a.paid_version:
            raise SystemExit("--paid-dir needs --paid-version")
        want = {x.strip() for x in a.paid.split(",") if x.strip()}
        paid = sorted(p for p in a.paid_dir.glob(f"*-{a.paid_version}.tladdon")
                      if not want or p.name[: -len(f"-{a.paid_version}.tladdon")] in want)
        if not paid:
            raise SystemExit(f"no paid packages of {a.paid_version} in {a.paid_dir}")
    cat = build(a.dist, a.out, seed, only, parse_early(a.early), a.merge, a.min_app, paid)
    for aid, e in cat["addons"].items():
        print(f"{aid:14} {e['version']:14} {e['size'] / 1e6:6.1f} MB  app>={e.get('min_app', '-')}"
              f"{'  paid' if e.get('licence') else ''}{'  early ' + json.dumps(e['early']) if e.get('early') else ''}")
    if a.upload:
        upload(a.out, cat, a.upload)
    if a.upload_early:
        upload_early(a.out, cat)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
