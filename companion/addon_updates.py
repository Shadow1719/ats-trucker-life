"""2026-11-04 (the maintainer: "auto-updates for the core, the Framework and every addon"): each addon updated on its own,
without a new installer and without touching the Framework or the other addons.

The publisher (tools/deploy/build_addon_catalog.py) puts next to the addon packages a catalog signed with our addon key
(addon_keys.PUBLIC): {"format": 1, "addons": {id: {"version", "file", "sha256", "size", "early"?}}}. The app reads it
(once a day), and for every addon installed here - in the data folder or next to the app - whose catalog version is
higher, it downloads the package, checks its SHA-256 and installs it with addons.install (our signature, every file)
into the data folder. feature_addons.checked already prefers the higher version over the one the installer brought,
so the new one runs from the next start. An addon switched off stays off; an addon not installed is never added here.

Early access (early_access.py, the Patreon tiers): a catalog entry with "early": {"public": date} comes, before its
public date, only from the licence server with an early token of a paying member (2026-11-05: a free follower gets
nothing early). From the public date it is an ordinary update for everybody."""
from __future__ import annotations

import hashlib
import json
import urllib.request
from datetime import date
from pathlib import Path

from . import addon_keys, addons, ed25519

CATALOG, CATALOG_SIG = "catalog.json", "catalog.sig"
UA = {"User-Agent": "TruckerLife-app"}
# 0.79.0 (the maintainer: "many addon updates are coming, sold or not"): every build reads the catalog of its update channel
# from the licence server (/v1/addons/<public|test>), so an addon is updated without an app update. Before 0.79.0 only
# a dev build had a place (devtools/private.json) - the Base apps never looked.
ADDONS_URL = "https://trucker-life-licences.trucker-life-app.workers.dev/v1/addons/"


def channel_url(channel: str) -> str:
    return ADDONS_URL + ("test" if channel == "test" else "public")


class Source:
    """Where the catalog and the packages are: a folder (the NAS test channel) or an https base URL (the test channel
    with the dev tier's early token as the Bearer)."""

    def __init__(self, where: str, token: str | None = None):
        self.where = str(where or "").strip().strip('"')
        self.token = token or None

    def __bool__(self):
        return bool(self.where)

    def get(self, name: str) -> bytes:
        if not name or "/" in name or "\\" in name or ".." in name:
            raise ValueError(f"not a file name: {name!r}")
        if self.where.startswith("https://"):
            hdr = dict(UA, **({"Authorization": f"Bearer {self.token}"} if self.token else {}))
            req = urllib.request.Request(self.where.rstrip("/") + "/" + name, headers=hdr)
            with urllib.request.urlopen(req, timeout=120) as r:       # noqa: S310 - https only
                return r.read()
        return (Path(self.where) / name).read_bytes()


def check_catalog(raw: bytes, sig_hex: str, public: bytes = addon_keys.PUBLIC) -> dict:
    """The catalog's contents when our addon key signed exactly these bytes; ValueError otherwise."""
    try:
        sig = bytes.fromhex(sig_hex.strip())
    except ValueError:
        raise ValueError("the catalog's signature is not readable") from None
    if not ed25519.verify(public, raw, sig):
        raise ValueError("the catalog is not signed by Trucker Life")
    cat = json.loads(raw)
    if not isinstance(cat, dict) or cat.get("format") != 1 or not isinstance(cat.get("addons"), dict):
        raise ValueError("not a Trucker Life addon catalog")
    return cat


def installed_versions(data: Path, extra: tuple = (), public: bytes | None = None) -> dict:
    """{addon id: the highest version installed} - in the data folder or next to the app (signature checked)."""
    kw = {} if public is None else {"public": public}
    have = {}
    for root in (*extra, Path(data)):
        if not Path(root).is_dir():
            continue
        for a in addons.installed(Path(root), **kw):
            v = a.get("version") or "0"
            if a["id"] not in have or addons.version_key(v) > addons.version_key(have[a["id"]]):
                have[a["id"]] = v
    return have


def _day(s):
    try:
        return date.fromisoformat(str(s)) if s else None
    except ValueError:
        return None


def plan(catalog: dict, have: dict, tier: str | None = None, today: date | None = None,
         app_version: str | None = None) -> list:
    """[(addon id, entry, how)] to install now: how = "public" (from the catalog's place), "early" (the licence
    server, with the early token) or "licence" (0.79.0: a paid addon, from the licence server with this PC's licence).
    An addon not installed here is never in the plan; one built for a newer app ("min_app") waits for that app."""
    today = today or date.today()
    out = []
    for aid, e in sorted((catalog.get("addons") or {}).items()):
        if aid not in have or not isinstance(e, dict) or not e.get("version"):
            continue
        if addons.version_key(e["version"]) <= addons.version_key(have[aid]):
            continue
        if app_version and e.get("min_app") and addons.version_key(app_version) < addons.version_key(e["min_app"]):
            continue                                   # needs a newer Framework: it comes with that app update
        if e.get("licence"):
            out.append((aid, e, "licence"))
            continue
        early = e.get("early") if isinstance(e.get("early"), dict) else None
        pub = _day(early.get("public")) if early else None
        if early and (pub is None or today < pub):
            if tier in ("member", "plus", "dev"):
                out.append((aid, e, "early"))
            continue                                   # not yet for this player
        out.append((aid, e, "public"))
    return out


def run(data: Path, source: Source, extra: tuple = (), early_token: str | None = None, tier: str | None = None,
        early_get=None, log=lambda m: None, public: bytes = addon_keys.PUBLIC, today: date | None = None,
        app_version: str | None = None, licensed_get=None) -> list:
    """Check the catalog and install what is newer. Returns [(addon id, version)] installed (a restart loads them).
    early_get(token, addon) -> bytes fetches an early package from the licence server; licensed_get(addon) -> bytes |
    None the paid package with this PC's licence (None: not licensed here - the dev tier has dev_missing)."""
    if not source:
        return []
    cat = check_catalog(source.get(CATALOG), source.get(CATALOG_SIG).decode("ascii", "replace"), public)
    done = []
    tmp_dir = addons.addons_dir(data) / ".downloads"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    for aid, e, how in plan(cat, installed_versions(data, extra, public), tier=tier, today=today,
                            app_version=app_version):
        try:
            if how == "early":
                if not early_token or early_get is None:
                    continue
                raw = early_get(early_token, aid)
            elif how == "licence":
                raw = licensed_get(aid) if licensed_get is not None else None
                if raw is None:
                    continue
            else:
                raw = source.get(str(e.get("file") or ""))
            if e.get("sha256") and hashlib.sha256(raw).hexdigest() != e["sha256"]:
                log(f"Addon update: {aid} {e['version']} - the download does not match the catalog, not installed")
                continue
            pkg = tmp_dir / f"{aid}-{e['version']}.tladdon"
            pkg.write_bytes(raw)
            try:
                m = addons.install(pkg, data, log=log, public=public, defer=True)   # 0.78.3: at the next start
            finally:
                pkg.unlink(missing_ok=True)
            if m.get("id") != aid:
                log(f"Addon update: the package for {aid} holds {m.get('id')} - left as installed")
                continue
            done.append((aid, m.get("version", "")))
            log(f"Addon update: {aid} {have_text(m)} installed{' (early access)' if how == 'early' else ''}"
                f"{' (licensed)' if how == 'licence' else ''}")
        except (OSError, ValueError, addons.AddonError) as ex:
            log(f"Addon update: {aid} not updated ({type(ex).__name__}: {ex})")
    return done


def dev_missing(data: Path, paid: tuple, early_token: str | None, early_get, extra: tuple = (), log=lambda m: None,
                public: bytes = addon_keys.PUBLIC) -> list:
    """2026-11-04 (the maintainer: "full access with my Patreon account"): the dev tier gets every paid addon that is not here
    yet, from the licence server (the same signed package a buyer gets). Returns [(addon id, version)] installed.
    2026-11-05 (the maintainer's .95 log: needs / cb / law / mechanical still 0.74.25.90 - the fixed .94 packages never came):
    an installed one is updated too when the server's package is newer (checked once a run; the signature as always)."""
    if not early_token or early_get is None:
        return []
    have = installed_versions(data, extra, public)
    done = []
    tmp_dir = addons.addons_dir(data) / ".downloads"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    for aid in paid:
        try:
            raw = early_get(early_token, aid)
            pkg = tmp_dir / f"{aid}.tladdon"
            pkg.write_bytes(raw)
            if aid in have:
                new_v = _package_version(pkg, public)
                if addons.version_key(new_v) <= addons.version_key(have[aid]):
                    pkg.unlink(missing_ok=True)
                    continue                                 # the one here is the newest
            try:
                m = addons.install(pkg, data, log=log, public=public, defer=True)   # 0.78.3: never over loaded files
            finally:
                pkg.unlink(missing_ok=True)
            if m.get("id") != aid:
                log(f"Addons (dev): the package for {aid} holds {m.get('id')} - left as installed")
                continue
            done.append((aid, m.get("version", "")))
            log(f"Addons (dev): {aid} {m.get('version', '')} installed")
        except (OSError, ValueError, addons.AddonError) as ex:
            log(f"Addons (dev): {aid} not installed ({type(ex).__name__}: {ex})")
    return done


def _package_version(pkg: Path, public: bytes = addon_keys.PUBLIC) -> str:
    """The version a .tladdon's signed manifest names ("0" when it cannot be read - then it is not newer)."""
    import zipfile
    try:
        with zipfile.ZipFile(pkg) as z:
            m = addons.check(z.read(addons.MANIFEST), z.read(addons.SIGNATURE).decode("ascii", "replace"), public)
        return str(m.get("version") or "0")
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, addons.AddonError):
        return "0"


def have_text(m: dict) -> str:
    return str(m.get("version") or "")


def early_get_from_server(token: str, addon: str) -> bytes:
    """The early package from the licence server (/v1/early/download)."""
    from urllib.parse import urlencode
    from .licences import WORKER
    req = urllib.request.Request(f"{WORKER}/v1/early/download?{urlencode({'t': token, 'a': addon})}", headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r:              # noqa: S310 - our https server
        return r.read()
