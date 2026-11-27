"""0.74.26 (the maintainer: "auto-updates for Base and the free addons - a seamless experience"): Base's GitHub releases are
SIGNED. Next to the installer every release carries:

* release.json - {"format": 1, "version", "compiled": {"zip", "sha256", "assets", "assets_zip", "assets_sha256"},
  "core": {"dll", "sha256"}, "packs": [{"name", "sha256"}]}: the names of the release's own files (compiled.zip = the
  dist without its assets; assets-<hash>.zip once per change; the closed core; the data packs) with their SHA-256
  (tools/deploy/build_base_release.py makes it);
* release.sig - Ed25519 over release.json's bytes, our key (addon_keys.PUBLIC, the same as the addons').

The updater installs a compiled build only from a release whose release.json carries our signature: whoever got
hold of the GitHub account still could not push code to the players. Security audit SEC-01 / SEC-02: that covers the
core and the data packs too - an asset the manifest does not name is never installed (updater.py)."""
from __future__ import annotations

import json

from . import ed25519
from .addon_keys import PUBLIC

MANIFEST, SIGNATURE = "release.json", "release.sig"
PACK_SUFFIX = ".datapack.zip"


class ReleaseError(Exception):
    pass


def signed(rel: dict, fetch, token=None, public: bytes = PUBLIC) -> tuple[dict, dict] | None:
    """(the manifest, {asset name: download URL}) of a release whose release.json carries our signature and matches
    its tag; None when it has no manifest; ReleaseError when it has one that does not check out."""
    assets = {a.get("name"): a.get("url") for a in rel.get("assets") or [] if a.get("name")}
    if MANIFEST not in assets or SIGNATURE not in assets:
        return None
    raw = fetch(assets[MANIFEST], token, "application/octet-stream")
    sig = fetch(assets[SIGNATURE], token, "application/octet-stream")
    try:
        ok = ed25519.verify(public, raw, bytes.fromhex(sig.decode("ascii").strip()))
    except (ValueError, UnicodeDecodeError):
        ok = False
    if not ok:
        raise ReleaseError("the release is not signed by Trucker Life - not installed")
    try:
        m = json.loads(raw)                    # the verified bytes themselves (never fetched again)
    except ValueError:
        m = None
    tag = str(rel.get("tag_name") or "").lstrip("v")
    if not isinstance(m, dict) or m.get("format") != 1 or str(m.get("version")) != tag:
        raise ReleaseError("the release's manifest does not match its tag - not installed")
    return m, assets


def compiled_from(rel: dict, fetch, token=None, public: bytes = PUBLIC) -> dict | None:
    """rel = a GitHub release (its JSON). The "compiled" entry for updater.install_compiled, with the files' download
    URLs - or None when the release has no signed manifest. ReleaseError when it has one that does not check out."""
    got = signed(rel, fetch, token, public)
    return None if got is None else _compiled(*got)


def _compiled(m: dict, assets: dict) -> dict:
    c = m.get("compiled") or {}
    if not isinstance(c, dict):
        raise ReleaseError("the release's manifest names a file it does not carry")
    if c.get("zip") not in assets or not c.get("sha256"):
        raise ReleaseError("the release's manifest names a file it does not carry")
    out = {"zip": assets[c["zip"]], "sha256": c["sha256"], "assets": c.get("assets") or ""}
    if c.get("assets_zip"):
        if c["assets_zip"] not in assets:
            raise ReleaseError("the release's manifest names an assets file it does not carry")
        out.update(assets_zip=assets[c["assets_zip"]], assets_sha256=c.get("assets_sha256"))
    return out


def core_from(rel: dict, fetch, token=None, public: bytes = PUBLIC) -> dict | None:
    """0.74.26 (the maintainer 2026-11-03: "the core stays closed"): the in-game core is not in the installer (the installer
    and the open Framework get signed on their own); each release carries it as an asset, named with its SHA-256 in
    the signed manifest ("core": {"dll", "sha256"}). {"version", "url", "sha256"} or None (no core in that release)."""
    got = signed(rel, fetch, token, public)
    if got is None or not got[0].get("core"):
        return None
    return _core(*got)


def _core(m: dict, assets: dict) -> dict:
    c = m.get("core")
    if not isinstance(c, dict):
        raise ReleaseError("the release's manifest names a core it does not carry")
    if c.get("dll") not in assets or not c.get("sha256"):
        raise ReleaseError("the release's manifest names a core it does not carry")
    return {"version": str(m["version"]), "url": assets[c["dll"]], "sha256": str(c["sha256"])}


def _packs(m: dict, assets: dict) -> list[dict]:
    """SEC-02: the data packs the signed manifest names, with their SHA-256 and download URL."""
    packs = m.get("packs") or []
    if not isinstance(packs, list):
        raise ReleaseError("the release's manifest lists its data packs wrongly")
    out = []
    for p in packs:
        name = p.get("name") if isinstance(p, dict) else None
        sha = p.get("sha256") if isinstance(p, dict) else None
        if (not isinstance(name, str) or not name.endswith(PACK_SUFFIX) or "/" in name or "\\" in name
                or name not in assets or not isinstance(sha, str) or len(sha) != 64):
            raise ReleaseError("the release's manifest names a data pack it does not carry")
        out.append({"name": name, "url": assets[name], "sha256": sha.lower()})
    return out


def verified(rel: dict, fetch, token=None, public: bytes = PUBLIC) -> dict | None:
    """Everything a release may install, from ONE check of its signed manifest (security audit SEC-01/02/12):
    {"version", "compiled" (or None), "core" (or None), "packs": [...]}; None = no manifest; ReleaseError = one that
    does not check out. Every URL in it belongs to a file the manifest names with its SHA-256."""
    got = signed(rel, fetch, token, public)
    if got is None:
        return None
    m, assets = got
    out = {"version": str(m["version"]), "compiled": None, "core": None, "packs": _packs(m, assets)}
    if m.get("compiled"):
        out["compiled"] = _compiled(m, assets)
    if m.get("core"):
        out["core"] = _core(m, assets)
    return out
