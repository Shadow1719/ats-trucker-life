"""0.79.0 (the maintainer: "many addon updates are coming, sold or not"): ship addons WITHOUT an app update.

    python tools/deploy/ship_addons.py --addons walk,needs [--channels test|public|test,public] [--check] [--allow F]

1. the tree is clean and pushed; the suite is green;
2. the guard: every file changed since the app release out there (the commit that set VERSION in companion/ade.py)
   belongs to the addons shipped - their own modules, assets, data - or is a test / doc / tool. A Framework file, the
   core or another addon changed = an APP update is needed, refused (--allow names a file checked by hand, e.g. an
   i18n line of the addon's own texts);
3. the version: <app VERSION>.<n> (n = 1 + the highest already shipped on that app), so it is newer than what the
   players have and older than the next app release;
4. free addons: build_base_nuitka.bat --skip-host (only the addons, the Framework stays as built) -> their packages;
   paid addons: build_paid_addons.bat --upload (the licence server's store);
5. each channel's catalog (C:/ade/addon-catalog/<channel>, made by the last app release) merged, re-signed and
   uploaded (build_addon_catalog.py): "min_app" = the app out there, so every player on it gets the update;
6. CHANGELOG, ROADMAP, docs/STATE.md, docs/DECISIONS.md, docs/journal to the NAS (docs_to_nas.py).
--check stops after 1-3 (nothing built or uploaded)."""
from __future__ import annotations

import argparse
import fnmatch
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
from companion import modules  # noqa: E402

CATALOGS = Path(r"C:\ade\addon-catalog")
DIST = Path(r"C:\ade\nuitka-base\base_launcher.dist")
PAID_DIR = Path(r"C:\ade\paid-addons")
NAS = Path(r"\\192.0.2.1\AI\trucker-life")
CORE = ("tools/spf-probe/", "tools/scs-defs/")
FREE_OK = ("companion/test_", "docs/", "tools/", "services/", "README", "CHANGELOG.md", "ROADMAP.md", ".github/")


def git(*args) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def app_version() -> str:
    from companion.ade import VERSION
    return VERSION


def release_commit(version: str) -> str:
    c = git("log", "-1", "--format=%H", f"-SVERSION = \"{version}\"", "--", "companion/ade.py")
    if not c:
        raise SystemExit(f"no commit sets VERSION = {version}")
    return c


def owners() -> dict:
    """{dotted module: addon id} for every free and paid addon's own modules."""
    own = {}
    for aid, mods in {**base_build.addon_modules(), **base_build.paid_modules()}.items():
        for m in mods:
            own[m] = aid
    return own


def file_owner(path: str, own: dict, mods_by_id: dict) -> str | None:
    """The addon a changed file belongs to; "" = free to change (tests, docs, tools); None = the Framework / core."""
    if path.startswith(CORE):
        return None                                    # the core ships with the app
    if path.startswith(FREE_OK) or path.endswith(".md") and "/" not in path:
        return ""
    if not path.startswith("companion/"):
        return None
    for kind in ("assets", "data"):
        pre = f"companion/{kind}/"
        if path.startswith(pre):
            rel = path[len(pre):]
            for aid, mod in mods_by_id.items():
                for pat in getattr(mod, kind):
                    if fnmatch.fnmatch(rel, pat) or rel.startswith(pat.rstrip("*/") + "/") or rel == pat:
                        return aid
            return None
    if not path.endswith(".py"):
        return None
    dotted = path[:-3].replace("/", ".")
    if dotted.endswith(".__init__"):
        dotted = dotted[: -len(".__init__")]
    return own.get(dotted)


def guard(addon_ids: set, base: str, allow=()) -> list:
    """[(file, why)] that need an app update."""
    own, by_id = owners(), {m.id: m for m in modules.MODULES}
    bad = []
    for f in git("diff", "--name-only", base, "HEAD").splitlines():
        if f in allow:
            continue
        o = file_owner(f, own, by_id)
        if o == "" or o in addon_ids:
            continue
        bad.append((f, "the Framework / core" if o is None else f"addon {o} (not shipped now)"))
    return bad


def next_version(app: str, addon_ids, channels) -> str:
    n = 0
    for ch in channels:
        p = CATALOGS / ch / "catalog.json"
        if not p.is_file():
            continue
        for aid, e in (json.loads(p.read_text(encoding="utf-8")).get("addons") or {}).items():
            v = str(e.get("version") or "")
            if v.startswith(app + ".") and v[len(app) + 1:].isdigit():
                n = max(n, int(v[len(app) + 1:]))
    return f"{app}.{n + 1}"


def run(cmd: list, log: Path) -> None:
    with log.open("w", encoding="utf-8") as f:
        r = subprocess.run(cmd, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT)
    if r.returncode:
        print(log.read_text(encoding="utf-8", errors="replace")[-3000:])
        raise SystemExit(f"FAILED: {' '.join(cmd)} (log {log})")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Ship addons without an app update")
    ap.add_argument("--addons", required=True)
    ap.add_argument("--channels", default="test")
    ap.add_argument("--allow", action="append", default=[])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--logs", type=Path, default=Path(r"C:\ade\addon-ship-logs"))
    a = ap.parse_args(argv)
    ids = {x.strip() for x in a.addons.split(",") if x.strip()}
    chans = [c.strip() for c in a.channels.split(",") if c.strip()]
    by_id = {m.id: m for m in modules.MODULES}
    unknown = ids - set(by_id)
    if unknown or any(c not in ("public", "test") for c in chans):
        raise SystemExit(f"unknown addon / channel: {sorted(unknown)} {chans}")
    free = sorted(i for i in ids if by_id[i].tier == "base" and by_id[i].removable)
    paid = sorted(i for i in ids if by_id[i].tier == "paid")
    if set(free) | set(paid) != ids:
        raise SystemExit(f"not shippable on its own: {sorted(ids - set(free) - set(paid))}")
    if git("status", "--porcelain"):
        raise SystemExit("the tree has uncommitted changes - commit first")
    if git("rev-list", "@{u}..HEAD"):
        raise SystemExit("commits not pushed - push first")
    app = app_version()
    base = release_commit(app)
    bad = guard(ids, base, set(a.allow))
    if bad:
        for f, why in bad:
            print(f"  {f}: {why}")
        raise SystemExit(f"REFUSED: changed since app {app} outside {sorted(ids)} - this needs an app update")
    for ch in chans:
        if not (CATALOGS / ch / "catalog.json").is_file():
            raise SystemExit(f"no {ch} catalog from an app release in {CATALOGS / ch} - ship the app first")
    ver = next_version(app, ids, chans)
    print(f"app {app} (commit {base[:8]}); addons {sorted(ids)} -> {ver}; channels {chans}")
    if a.check:
        print("CHECK-OK")
        return 0
    a.logs.mkdir(parents=True, exist_ok=True)
    mods = [f"companion.{p.stem}" for p in sorted((ROOT / "companion").glob("test_*.py"))]
    run([sys.executable, "-m", "unittest", *mods], a.logs / f"suite_{ver}.log")
    print("suite green")
    if free:
        run(["cmd", "/c", r"tools\deploy\build_base_nuitka.bat", "--skip-host", "--version", ver,
             "--addons", ",".join(free)], a.logs / f"free_{ver}.log")
        print(f"built {free}")
    if paid:
        run(["cmd", "/c", r"tools\deploy\build_paid_addons.bat", "--addon", ",".join(paid), "--version", ver,
             "--upload"], a.logs / f"paid_{ver}.log")
        print(f"built + uploaded {paid}")
    for ch in chans:
        cmd = [sys.executable, str(HERE / "build_addon_catalog.py"), "--out", str(CATALOGS / ch), "--merge",
               "--min-app", app, "--upload", ch]
        if free:
            cmd += ["--dist", str(DIST), "--only", ",".join(free)]
        if paid:
            cmd += ["--paid-dir", str(PAID_DIR), "--paid-version", ver, "--paid", ",".join(paid)]
        run(cmd, a.logs / f"catalog_{ch}_{ver}.log")
        print(f"catalog {ch} uploaded")
    from docs_to_nas import copy_all                    # CHANGELOG, ROADMAP, STATE, DECISIONS, journal (2026-11-07)
    copy_all(NAS)
    print(f"ADDONS-OK {ver}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
