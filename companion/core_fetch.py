"""0.74.26 (the maintainer 2026-11-03: "the core stays closed"; docs/FRAMEWORK.md "Signing"): the in-game core
(TruckerLifeCore.dll) is not shipped inside the Framework's installer - the installer and the open Framework are
signed on their own (SignPath), the closed core is not part of them. The app downloads the core from its own GitHub
release, after checking it:

* the release's release.json carries our Ed25519 signature (release_manifest.core_from) and names the core asset with
  its SHA-256;
* the downloaded bytes must match that SHA-256, else nothing is written;
* it lands in <data>/core/TruckerLifeCore.dll (+ core.json: version, sha256), written whole (a .part file renamed).

At each use the file is checked against core.json again; a file that does not match is not used (core_swap then has
no own core and leaves the game's as it is). A copy inside the app (core_swap.SHIPPED - the dev addon, an older
build) still wins."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .core_names import CORE_DLL

FOLDER, STATE = "core", "core.json"


def _paths(data: Path) -> tuple[Path, Path]:
    d = Path(data) / FOLDER
    return d / CORE_DLL, d / STATE


def installed(data: Path) -> Path | None:
    """The downloaded core when it is there and matches what was recorded when it was checked."""
    dll, st = _paths(data)
    try:
        want = json.loads(st.read_text(encoding="utf-8")).get("sha256")
        return dll if want and hashlib.sha256(dll.read_bytes()).hexdigest() == want else None
    except (OSError, ValueError, AttributeError):
        return None


def installed_version(data: Path) -> str | None:
    try:
        return json.loads(_paths(data)[1].read_text(encoding="utf-8")).get("version")
    except (OSError, ValueError, AttributeError):
        return None


def own_core(data: Path) -> Path | None:
    from .core_swap import SHIPPED
    return SHIPPED if SHIPPED.is_file() else installed(data)


def needed(data: Path, info: dict | None) -> bool:
    """A core to download: none checked here yet, or the release carries a different one."""
    if not info:
        return False
    try:
        have = json.loads(_paths(data)[1].read_text(encoding="utf-8")).get("sha256")
    except (OSError, ValueError, AttributeError):
        have = None
    return have != info["sha256"] or installed(data) is None


def download(data: Path, info: dict, get, log=lambda m: None) -> Path:
    """get(url) -> bytes. Writes the core only when its SHA-256 is the signed one; ValueError otherwise."""
    blob = get(info["url"])
    if hashlib.sha256(blob).hexdigest() != info["sha256"]:
        raise ValueError("the downloaded core does not match the signed release - not used")
    dll, st = _paths(data)
    dll.parent.mkdir(parents=True, exist_ok=True)
    part = dll.with_suffix(".part")
    part.write_bytes(blob)
    part.replace(dll)
    tmp = st.with_suffix(".tmp")
    tmp.write_text(json.dumps({"version": info["version"], "sha256": info["sha256"]}), encoding="utf-8")
    tmp.replace(st)
    log(f"Core: {info['version']} downloaded and checked")
    return dll


# ---- 2026-11-04 (the maintainer: "full core on licence"): the FULL core from the licence server -------------------------------
# Base's own core has no shop, sleep dial, police dialogue / lights, pump terminal or the phone's other pages - the paid
# addons need them in the game. A PC with a paid addon's licence (or the dev tier - his Patreon account) gets the full
# core from the Worker's /v1/core: a zip of core.json ({"version", "sha256", "kind": "full"}), core.sig (our ADDON key
# signed exactly core.json) and the DLL. Checked here, then written like the release's (core_swap puts it in with ATS
# closed). Without a licence any more the release's core replaces it at the next check (needed() sees a different one).
FULL_JSON, FULL_SIG = "core.json", "core.sig"


def check_full(zip_bytes: bytes, public: bytes | None = None) -> tuple[dict, bytes]:
    """(manifest, dll bytes) when our addon key signed the manifest and the DLL matches it; ValueError otherwise."""
    import io
    import zipfile
    from . import ed25519
    from .addon_keys import PUBLIC
    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
            raw, sig, dll = z.read(FULL_JSON), z.read(FULL_SIG), z.read(CORE_DLL)
    except (zipfile.BadZipFile, KeyError) as e:
        raise ValueError(f"the full core package is not complete ({e})") from None
    try:
        ok = ed25519.verify(public or PUBLIC, raw, bytes.fromhex(sig.decode("ascii").strip()))
    except ValueError:
        ok = False
    if not ok:
        raise ValueError("the full core is not signed by Trucker Life")
    man = json.loads(raw)
    if man.get("kind") != "full" or hashlib.sha256(dll).hexdigest() != man.get("sha256"):
        raise ValueError("the full core does not match its signed manifest")
    return man, dll


def is_full(data: Path) -> bool:
    try:
        return installed(data) is not None and json.loads(_paths(data)[1].read_text(encoding="utf-8")).get("kind") == "full"
    except (OSError, ValueError, AttributeError):
        return False


def download_full(data: Path, token: str, mh: str, get=None, log=lambda m: None, public: bytes | None = None) -> Path | None:
    """The full core for this PC (a licence token or the dev early token). None = already this one."""
    from urllib.parse import urlencode
    from .licences import WORKER
    if get is None:
        import urllib.request

        def get(url):
            req = urllib.request.Request(url, headers={"User-Agent": "TruckerLife-app"})
            with urllib.request.urlopen(req, timeout=180) as r:          # noqa: S310 - our https server
                return r.read()
    man, dll = check_full(get(f"{WORKER}/v1/core?{urlencode({'t': token, 'm': mh})}"), public)
    path, st = _paths(data)
    try:
        if json.loads(st.read_text(encoding="utf-8")).get("sha256") == man["sha256"] and installed(data) is not None:
            return None
    except (OSError, ValueError, AttributeError):
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    part.write_bytes(dll)
    part.replace(path)
    tmp = st.with_suffix(".tmp")
    tmp.write_text(json.dumps({"version": man.get("version"), "sha256": man["sha256"], "kind": "full"}), encoding="utf-8")
    tmp.replace(st)
    log(f"Core: the full core {man.get('version')} downloaded and checked (paid addons)")
    return path
