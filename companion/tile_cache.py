"""0.74.26 (the maintainer: "save the cache locally and only update when the new set of data comes"): the map's tiles kept on
this PC (<data>/tiles), served to the map by the app (/api/tile). A tile is fetched once, then read from disk:
  - the base map and the names / borders do not change: kept 30 days;
  - clouds (NASA GIBS, EUMETSAT) and RainViewer radar carry their observation time in the address: a new picture is
    a new address, so a tile is never fetched twice;
  - the NOAA radar (Iowa Mesonet) is "the latest" at one address: fetched again once per 5-minute data step.
Offline or a provider down: the last copy we have. Only these hosts (not an open proxy). Nothing runs at start: a
tile is read or fetched only when the map asks for it."""
from __future__ import annotations

import hashlib
import threading
import time
import urllib.request
from urllib.parse import urlsplit
from pathlib import Path

from . import ofm_tiles

# (host, dot-suffix allowed, seconds, per data step). The host is compared exactly (or as a dot-suffix for
# RainViewer's tilecache.* hosts) on the parsed address, never by a prefix regex: evilrainviewer.com is not ours.
HOSTS = (("mesonet.agron.iastate.edu", False, 5 * 60, True),
         ("tile.openstreetmap.org", False, 30 * 86400, False),
         # 2026-11-06: our base map (ofm_tiles.py): drawn here from OpenFreeMap's vector tiles, kept like OSM's were
         ("tiles.openfreemap.org", False, 30 * 86400, False),
         ("gibs.earthdata.nasa.gov", False, 30 * 86400, False),
         ("view.eumetsat.int", False, 30 * 86400, False),
         ("rainviewer.com", True, 30 * 86400, False))
MAX_FILES = 60000                      # ~1 GB at most; the oldest go first (2026-11-06: 15000 -> 60000, the map's
                                       # tiles are drawn ahead in the background - map_prefetch.py)
MAX_TILE = 4 << 20                     # a tile is a few hundred kB at most; more is not a tile
IMAGE_TYPES = ("image/png", "image/jpeg", "image/webp")
UA = "TruckerLife map (+https://github.com/Shadow1719/ats-trucker-life)"


def rule(url: str):
    """(seconds, per data step) for one of the map's tile addresses, else None."""
    if not isinstance(url, str) or not url.startswith("https://") or any(c in url for c in "\\\r\n\t "):
        return None
    try:
        u = urlsplit(url)
        port = u.port
    except ValueError:
        return None
    host = (u.hostname or "").lower()
    if u.scheme != "https" or port not in (None, 443) or u.username is not None or u.password is not None \
            or not u.path.startswith("/") or u.netloc.lower() != host:
        return None
    for name, sub, seconds, step in HOSTS:
        if host == name or (sub and host.endswith("." + name)):
            return seconds, step
    return None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A tile is answered where it was asked: a redirect (to another host, http://, the LAN) is a failed fetch."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def fresh(age_from: float, seconds: int, per_step: bool, now: float) -> bool:
    """A copy written at age_from is still good: inside the same data step, or younger than seconds."""
    if per_step:
        return int(age_from // seconds) == int(now // seconds)
    return now - age_from < seconds


def ctype(body: bytes) -> str:
    if body[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if body[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if body[:4] == b"RIFF" and body[8:12] == b"WEBP":
        return "image/webp"
    return "application/octet-stream"


class TileCache:
    def __init__(self, root: Path, fetch=None):
        self.root = Path(root)
        self.fetch = fetch or self._fetch
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()
        self._writes = 0

    @staticmethod
    def _fetch(url: str) -> bytes:
        """The tile's bytes: no redirects, an image type, at most MAX_TILE bytes (else an error: not stored)."""
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with _OPENER.open(req, timeout=15) as r:
            if getattr(r, "status", 200) != 200:
                raise OSError(f"tile: HTTP {r.status}")
            kind = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if kind not in IMAGE_TYPES:
                raise OSError(f"tile: not an image ({kind or 'no type'})")
            body = r.read(MAX_TILE + 1)
        if len(body) > MAX_TILE:
            raise OSError("tile: too big")
        return body

    def path(self, url: str) -> Path:
        h = hashlib.sha1(url.encode("utf-8")).hexdigest()
        return self.root / h[:2] / (h + ".tile")

    def get(self, url: str, now: float | None = None) -> tuple[bytes, str] | None:
        """The tile's bytes and type, or None (not one of ours / not to be had)."""
        r = rule(url)
        if r is None:
            return None
        now = time.time() if now is None else now
        p = self.path(url)
        with self._guard:
            lock = self._locks.setdefault(str(p), threading.Lock())
        with lock:                                          # the same tile asked twice at once: one fetch
            try:
                if fresh(p.stat().st_mtime, r[0], r[1], now):
                    body = p.read_bytes()
                    return body, ctype(body)
            except OSError:
                pass
            try:
                body = self._ofm(url) if ofm_tiles.ours(url) else self.fetch(url)
                kind = ctype(body or b"")
                if not body or kind not in IMAGE_TYPES or len(body) > MAX_TILE:   # not a tile: never stored or served
                    raise ValueError("not a tile")
            except Exception:  # noqa: BLE001 - offline / provider down / not a tile: the last copy, if any
                try:
                    body = p.read_bytes()
                    return body, ctype(body)
                except OSError:
                    return None
            self._store(p, body)
            return body, kind

    def _ofm(self, url: str) -> bytes:
        """2026-11-06: one of our base map tiles, drawn from OpenFreeMap's vector tile (ofm_tiles.py). The vector tile
        is kept here too (30 days, trimmed with the rest; offline: the last copy)."""
        now = time.time()

        def vec(z, x, y):
            if z < 13:                                      # 2026-11-06: kept in memory only (ofm_tiles.vector) - the
                return ofm_tiles.vector(z, x, y)            # pictures stay on disk; z13+ draw every deeper zoom
            vp = self.path(f"ofm-vector/{z}/{x}/{y}")
            with self._guard:
                lock = self._locks.setdefault(str(vp), threading.Lock())
            with lock:                                      # a z14 vector tile draws every z15+ tile under it
                try:
                    if fresh(vp.stat().st_mtime, 30 * 86400, False, now):
                        return vp.read_bytes()
                except OSError:
                    pass
                try:
                    body = ofm_tiles.vector(z, x, y)
                except Exception:  # noqa: BLE001 - offline: the last copy, else no tile
                    return vp.read_bytes()
                self._store(vp, body)
                return body
        return ofm_tiles.png(url, fetch=vec)

    def _store(self, p: Path, body: bytes):
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".part")
            tmp.write_bytes(body)
            tmp.replace(p)
        except OSError:
            return
        self._writes += 1
        if self._writes % 500 == 0:
            threading.Thread(target=self.trim, daemon=True).start()

    def trim(self, keep: int = MAX_FILES):
        try:
            files = sorted(self.root.glob("*/*.tile"), key=lambda f: f.stat().st_mtime)
        except OSError:
            return
        for f in files[:max(0, len(files) - keep)]:
            try:
                f.unlink()
            except OSError:
                pass
