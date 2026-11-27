"""Updates from GitHub releases (0.38): a test PC pulls what a source checkout publishes.

A release is a tag ``v<version>`` on the repo; its source zip is the app, and an optional asset ``TruckerLifeCore.dll``
is the probe. Rules:
* checked at app start (switch ``update_check``), installed on a click or, with ``update_auto``, by itself;
* never while ATS runs (the probe DLL is locked and the app is in use);
* the app folder is backed up first; files are copied over it (nothing is deleted); the old probe is kept as
  ``TruckerLifeCore.dll.bak-<stamp>`` and the new one is verified by hash;
* the data folder (%LOCALAPPDATA%\\ATSDriverExpenses) is never touched;
* a private repo needs a read-only token in ``<data>/github_token.txt`` (never in code or settings).

Security audit (SEC-01/02/05/12, 2026-11): what an update installs is either named with its SHA-256 in the release's
signed release.json (release_manifest.verified) or not installed at all:
* a compiled build installs only a signed release; its core comes from the manifest's "core" (core_fetch), never
  from an asset that merely has the core's name;
* data packs are installed only when the manifest lists them (name + SHA-256), and only into the content folders
  of PACK_DIRS / PACK_FILES (never addons/, components/, core/ or the state files), never a code file;
* a source copy of the public (base) edition does not update itself - nothing would check what it copies (git pull);
* only the dev edition's own channels (its private source repo, the LAN test folder - their app zip is unsigned
  too) still install an unsigned core / packs, as before.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

from .app_settings import dev_private

PUBLIC_REPO = "Shadow1719/ats-trucker-life"            # 0.74.26: the Base app's releases (the maintainer 2026-11-02)
# 2026-11-05 (the maintainer: "auto-update now - does a private repo work?"): the Base app's releases come from our own store,
# the licence server (services/licence-worker /v1/releases/<channel>) - no GitHub, nothing public before the launch.
# "public" for everybody; "test" for the dev tier only (its early token as the Bearer). Same signed release.json.
RELEASES = "https://trucker-life-licences.trucker-life-app.workers.dev/v1/releases/"


def releases_url(channel: str) -> str:
    return RELEASES + ("test" if channel == "test" else "public")
# OSS-09: the private source repo and the LAN test channel (tools/deploy/publish_test.py) come from devtools/ in a dev
# build only; "" everywhere else (the public tree names no private repo and no LAN path)
DEFAULT_REPO = dev_private("update_repo")
DEFAULT_NAS = dev_private("update_nas")
API = "https://api.github.com/repos/{repo}/releases/latest"
SKIP_PARTS = {".git", ".github", "build", "dist", "__pycache__"}
CORE_ASSETS = ("TruckerLifeCore.dll", "SPFProbe.dll")
# SEC-02: where a data pack may write inside the data folder (what the readers use: actions_needs / cb_library -
# driver_voices, tacho_ui - tacho_voices, sky_mod - sky_hd / sky_pairs, scenes_ui - knock_audio, actions_cb - cb_library,
# actions_hours - sleep_spots.json, actions_mechanical / phone_map - road_surface.json). Nothing else.
PACK_DIRS = ("driver_voices", "tacho_voices", "sky_hd", "knock_audio", "cb_library", "sky_pairs", "portraits")   # sky_pairs: 2026-11-06
PACK_FILES = ("sleep_spots.json", "road_surface.json")
CODE_SUFFIXES = {".py", ".pyc", ".pyo", ".pyd", ".pyw", ".pth", ".so", ".dll", ".exe", ".com", ".scr", ".sys", ".ocx",
                 ".cpl", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".js", ".lnk", ".asi", ".fx", ".ini", ".html", ".htm"}


def pack_path_ok(name: str) -> bool:
    """SEC-02: a data pack's file may land only in a content folder / file of the data folder, and is never code."""
    if not name or "\\" in name or ":" in name or name.startswith("/"):
        return False
    parts = name.split("/")
    if any(p in ("", ".", "..") for p in parts):
        return False
    if Path(parts[-1]).suffix.lower() in CODE_SUFFIXES:
        return False
    return (len(parts) > 1 and parts[0] in PACK_DIRS) or (len(parts) == 1 and parts[0] in PACK_FILES)


def parse_version(v: str | None) -> tuple[int, ...]:
    nums = re.findall(r"\d+", (v or "").split("-")[0])
    return tuple(int(n) for n in nums[:4]) or (0,)


def newer(remote: str | None, local: str) -> bool:
    return parse_version(remote) > parse_version(local)


def read_token(data_dir: Path) -> str | None:
    try:
        tok = (Path(data_dir) / "github_token.txt").read_text(encoding="utf-8").strip()
        return tok or None
    except OSError:
        return None


class _DropAuthOnHostChange(urllib.request.HTTPRedirectHandler):
    """Release assets redirect to a signed storage URL that rejects our token: send it to GitHub only."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and urllib.parse.urlsplit(newurl).hostname != urllib.parse.urlsplit(req.full_url).hostname:
            new.headers.pop("Authorization", None)
            new.unredirected_hdrs.pop("Authorization", None)
        return new


def is_dev_tree(app_root) -> bool:
    """0.74.25.52: the development source folder (it has the core's C++ - never shipped) is never overwritten by an
    update: on 2026-11-01 the app run from it installed 0.74.25.51 over that day's unpublished work and the new core.
    0.74.25.54: marked by .dev_source (git-ignored, never shipped) - tools/spf-probe alone also matched the maintainer's own
    git checkout on a test PC, which then refused every update ("This is the development source folder")."""
    return (Path(app_root) / ".dev_source").is_file()


def _get(url: str, token: str | None, accept: str = "application/vnd.github+json", timeout: float = 60) -> bytes:
    req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": "ATS-Trucker-Life-updater"})
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.build_opener(_DropAuthOnHostChange).open(req, timeout=timeout) as r:
        return r.read()


def ats_running() -> bool:
    if sys.platform != "win32":
        return False
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq amtrucks.exe", "/NH"], capture_output=True, text=True,
                             timeout=10, creationflags=0x08000000).stdout
    except (OSError, subprocess.SubprocessError):
        return True                                  # cannot tell: behave as if the game runs (fail closed)
    return "amtrucks.exe" in out.lower()


class Updater:
    def __init__(self, app_root: Path, data_dir: Path, version: str, repo: str = DEFAULT_REPO,
                 fetch: Callable[[str, str | None, str], bytes] | None = None,
                 game_running: Callable[[], bool] = ats_running,
                 probe_dir: Callable[[], Path | None] | None = None, local_dir: Path | str | None = None,
                 edition: str | None = None, public: bytes | None = None, auth: str | None = None):
        self.app_root, self.data_dir, self.version, self.repo = Path(app_root), Path(data_dir), version, repo
        self.auth = auth                     # 2026-11-05: our store's test channel - the dev tier's early token
        if edition is None:
            from .edition import edition as _ed
            edition = _ed()
        self.edition = edition
        self.public = public                                         # None = our key (release_manifest.PUBLIC)
        self.refused: list[str] = []                                 # SEC-02: packs / files not installed, and why
        # 0.40: test channel in a LAN folder (no GitHub) - the dev edition's only (nothing on it is signed)
        self.local_dir = Path(local_dir) if local_dir and edition == "dev" else None
        net = fetch or (lambda url, token, accept: _get(url, token, accept))
        self.fetch = lambda url, token, accept: (Path(url).read_bytes()
                                                 if not str(url).startswith("http") and Path(url).is_file()
                                                 else net(url, token, accept))
        self.game_running = game_running
        self.probe_dir = probe_dir or self._find_probe_dir

    @staticmethod
    def _find_probe_dir() -> Path | None:
        from .autostart import find_probe_dir
        return find_probe_dir()

    members_only = False                     # the last check was refused: no paying Patreon on this PC

    def latest(self) -> dict | None:
        """{"version", "tag", "zip", "probe", "notes"} of the newest release, or None when it is not newer."""
        if self.local_dir is not None:
            return self._latest_local()
        token = self._token()
        try:
            rel = json.loads(self.fetch(self._api("/latest"), token, "application/vnd.github+json"))
        except urllib.error.HTTPError as e:
            if self.ours() and e.code == 404:          # our channel with no release yet (public, before the launch)
                return None
            if self.ours() and e.code in (401, 403):   # 2026-11-09: updates are for paying patrons (the Worker's channelOk): not an error
                Updater.members_only = True
                return None
            raise
        Updater.members_only = False
        tag = rel.get("tag_name") or ""
        if not newer(tag, self.version):
            return None
        return self.describe(rel, token)

    def ours(self) -> bool:
        """2026-11-05: the channel is our own store (an https base URL), not a GitHub repo."""
        return str(getattr(self, "repo", "") or "").startswith("https://")

    def _api(self, tail: str) -> str:
        """tail = "/latest", "?per_page=N" or "/tags/vX": GitHub's releases API, or our store in the same shape."""
        if self.ours():
            return self.repo.rstrip("/") + tail
        return API.format(repo=self._repo()).replace("/latest", tail)

    def _token(self) -> str | None:
        return getattr(self, "auth", None) if self.ours() else read_token(self.data_dir)

    def _repo(self) -> str:
        if not self.repo:                       # OSS-09: a dev build without devtools/private.json and no setting
            raise RuntimeError("No update channel is set (Settings > Updates > repository).")
        return self.repo

    def unsigned_ok(self) -> bool:
        """SEC-01/02: only the dev edition's own channels may install a core / pack that no signature names - its
        private source repo (the source zip itself is unsigned there) and the LAN test folder. Never a compiled build
        from GitHub, never the public (base) edition."""
        from . import compiled_update as cu
        return self.edition == "dev" and (self.local_dir is not None or not cu.is_compiled())

    def _verified(self, rel: dict, token):
        from .release_manifest import compiled_from, verified
        # our key = compiled_from's default (addon_keys.PUBLIC; test_release_manifest swaps a test key in there)
        public = self.public if self.public is not None else compiled_from.__defaults__[-1]
        return verified(rel, self.fetch, token, public)

    def describe(self, rel: dict, token=None) -> dict | None:
        """A GitHub release as the installer takes it: {"version", "tag", "zip", "notes", "probe", "core", "packs",
        "compiled"?}. With a signed manifest, the core, the packs and the compiled build come from it ONLY (an asset it
        does not name is ignored); without one, only unsigned_ok() channels get the legacy assets. None = a compiled
        build and no signed compiled entry (nothing it may install). ReleaseError = a manifest that does not check out."""
        from . import compiled_update as cu
        tag = rel.get("tag_name") or ""
        out = {"version": tag.lstrip("v"), "tag": tag, "zip": rel.get("zipball_url"), "notes": rel.get("body") or "",
               "probe": None, "core": None, "packs": [], "signed": False}
        sig = self._verified(rel, token)
        if sig is not None:
            out.update(core=sig["core"], packs=sig["packs"], signed=True)
            if sig["compiled"]:
                out["compiled"] = sig["compiled"]
        elif self.unsigned_ok():
            probe = next((a for a in rel.get("assets") or [] if a.get("name") in CORE_ASSETS), None)
            out.update(probe=probe.get("url") if probe else None, packs=self._asset_packs(rel))
        if cu.is_compiled() and not out.get("compiled"):
            return None                         # 0.74.26: a compiled build (Base) installs ONLY a signed release
        return out

    @staticmethod
    def _asset_packs(rel: dict) -> list[dict]:
        return [{"name": a["name"], "url": a.get("url")} for a in rel.get("assets") or []
                if str(a.get("name", "")).endswith(".datapack.zip")]

    def versions(self, limit: int = 25) -> list[dict]:
        """0.74.20 (the maintainer: "choose the app's version - back to the one that worked after a broken update"): every
        release on the channel, newest first: {"version", "date", "notes", "zip", "probe", "packs"}. Installing an older
        one is the same install (backup first, its own probe)."""
        out = []
        if self.local_dir is not None:
            for d in self.local_dir.iterdir() if self.local_dir.is_dir() else []:
                if not d.is_dir() or not all(p.isdigit() for p in d.name.split(".")) or not (d / "app.zip").is_file():
                    continue
                try:
                    notes = (d / "notes.txt").read_text(encoding="utf-8").strip()
                except OSError:
                    notes = ""
                out.append({"version": d.name, "tag": f"v{d.name}", "date": time.strftime(
                    "%Y-%m-%d %H:%M", time.localtime((d / "app.zip").stat().st_mtime)), "notes": notes,
                            "zip": str(d / "app.zip"), "probe": next((str(d / n) for n in ("TruckerLifeCore.dll", "SPFProbe.dll")
                                                                      if (d / n).is_file()), None),
                            "packs": self._local_packs(), "compiled": self._local_compiled(d)})
        else:
            from . import compiled_update as cu
            from .release_manifest import MANIFEST, SIGNATURE
            token = self._token()
            url = self._api(f"?per_page={limit}")
            for rel in json.loads(self.fetch(url, token, "application/vnd.github+json")) or []:
                tag = rel.get("tag_name") or ""
                if not tag or rel.get("draft"):
                    continue
                names = {a.get("name") for a in rel.get("assets") or []}
                if cu.is_compiled() and not {MANIFEST, SIGNATURE} <= names:
                    continue                    # SEC-12: a compiled build lists only what it could install (signed)
                # SEC-12: what to install is worked out (and its signature checked) by install(), from "release"
                out.append({"version": tag.lstrip("v"), "tag": tag, "date": str(rel.get("published_at") or "")[:16]
                            .replace("T", " "), "notes": rel.get("body") or "", "zip": rel.get("zipball_url"),
                            "probe": None, "packs": [], "release": rel})
        out.sort(key=lambda r: parse_version(r["version"]), reverse=True)
        return out[:limit]

    def _latest_local(self) -> dict | None:
        """Test channel: <local_dir>/latest.json -> {"version", "notes", "zip", "probe"}, files in <local_dir>/<version>/;
        content packs in <local_dir>/packs/ (each installed once, like the GitHub ones)."""
        info = json.loads((self.local_dir / "latest.json").read_text(encoding="utf-8"))
        v = str(info.get("version") or "")
        if not newer(v, self.version):
            return None
        d = self.local_dir / v
        return {"version": v, "tag": f"v{v}", "zip": str(d / info["zip"]), "notes": info.get("notes") or "",
                "probe": str(d / info["probe"]) if info.get("probe") else None, "packs": self._local_packs(),
                "compiled": self._local_compiled(d)}

    def _local_compiled(self, d: Path) -> dict | None:
        """0.74.25.49: <version>/compiled.json (the publisher's --compiled) with its paths made absolute."""
        try:
            c = json.loads((Path(d) / "compiled.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        out = dict(c)
        out["zip"] = str(Path(d) / c["zip"])
        if c.get("assets_zip"):
            out["assets_zip"] = str(Path(d) / c["assets_zip"])
        return out

    def _local_packs(self) -> list[dict]:
        packs = self.local_dir / "packs" if self.local_dir else None
        return [{"name": f.name, "url": str(f)} for f in sorted(packs.glob("*.datapack.zip"))] if packs and packs.is_dir() else []

    def ensure_packs(self) -> list[str]:
        """The content packs of the release this app IS (installed by an older updater that knew no packs)."""
        if self.local_dir is not None:
            return self.install_packs(self._local_packs(), None)
        token = self._token()
        rel = json.loads(self.fetch(self._api(f"/tags/v{self.version}"), token, "application/vnd.github+json"))
        sig = self._verified(rel, token)                # SEC-02: the signed list, else (dev only) the assets
        packs = sig["packs"] if sig is not None else (self._asset_packs(rel) if self.unsigned_ok() else [])
        return self.install_packs(packs, token)

    def install_packs(self, packs: list[dict], token: str | None) -> list[str]:
        """Content packs (e.g. the recorded driver voice) unzip into the data folder's content folders, each name only
        once. SEC-02: a pack needs its SHA-256 from the signed manifest (only unsigned_ok() channels go without), and
        its files land only where pack_path_ok() says - the rest of it is refused (self.refused says what)."""
        mark = self.data_dir / "datapacks.json"
        try:
            done = set(json.loads(mark.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            done = set()
        got = []
        refused = getattr(self, "refused", None)
        if refused is None:
            refused = self.refused = []
        root = self.data_dir.resolve()
        for p in packs:
            folder = p["name"].split(".datapack")[0]
            # 0.78.3 (the maintainer's purple sky: sky_pairs marked done, its folder gone): a content folder must be there
            if p["name"] in done and (folder not in PACK_DIRS or any((self.data_dir / folder).glob("*"))):
                continue
            want = p.get("sha256")
            if not want and not self.unsigned_ok():
                refused.append(f"{p['name']}: not named in the signed release")
                continue
            raw = self.fetch(p["url"], token, "application/octet-stream")
            if want and hashlib.sha256(raw).hexdigest() != str(want).lower():
                refused.append(f"{p['name']}: does not match the signed release")
                continue
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                for n in z.namelist():
                    if n.endswith("/"):
                        continue
                    dst = (self.data_dir / n).resolve()
                    if not pack_path_ok(n) or root not in dst.parents:
                        refused.append(f"{p['name']}: {n}")       # outside the content folders, or code
                        continue
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(z.read(n))
            done.add(p["name"])
            got.append(p["name"])
            mark.write_text(json.dumps(sorted(done)), encoding="utf-8")
        return got

    def install(self, rel: dict) -> dict:
        """Backup, copy the release over the app, install the probe. Returns what was done."""
        if rel.get("release") is not None:            # SEC-12: a row of versions() - checked now, signed or nothing
            full = self.describe(rel["release"], self._token())
            if full is None:
                raise RuntimeError("That version is not a signed release - not installed.")
            rel = full
        if getattr(sys, "frozen", False):
            from . import compiled_update as cu
            if cu.is_compiled() and rel.get("compiled"):
                return self.install_compiled(rel)           # 0.74.25.49: the Nuitka build swaps its whole folder
            raise RuntimeError("This is the EXE build; updates work only for the source install (run.bat).")
        if getattr(self, "edition", None) != "dev":
            # SEC-05: a source copy of the public edition: the source zip carries no signature - updated with git
            raise RuntimeError("This copy runs from its source code: update it with git pull (or install the new "
                               "release from the release page). It does not update itself - nothing could check what "
                               "it would copy.")
        if is_dev_tree(self.app_root):
            raise RuntimeError("This is the development source folder - it already holds the newest code; "
                               "updates go to installed copies only.")
        if self.game_running():
            raise RuntimeError("Close American Truck Simulator first.")
        token = self._token()
        raw = self.fetch(rel["zip"], token, "application/vnd.github+json")
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup = self.app_root.parent.parent / f"backup-src-preupdate-{rel['version']}-{stamp}"
        if (self.app_root.parent / "install.json").is_file():     # 0.74.2: an installed copy keeps its backups inside
            backups = self.app_root.parent / "backups"
            old = sorted(backups.glob("backup-*")) if backups.is_dir() else []
            for b in old[:-2]:                                     # the last three are enough
                shutil.rmtree(b, ignore_errors=True)
            backup = backups / f"backup-{rel['version']}-{stamp}"
        n = 1
        while backup.exists():                                     # 0.74.9: two installs in the same second (WinError 183)
            n += 1
            backup = backup.with_name(f"{backup.name.split('~')[0]}~{n}")
        shutil.copytree(self.app_root, backup, ignore=shutil.ignore_patterns(*SKIP_PARTS, "*.pyc"))
        copied = 0
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            names = [n for n in z.namelist() if not n.endswith("/")]
            prefix = names[0].split("/", 1)[0] + "/" if names and all(n.startswith(names[0].split("/", 1)[0] + "/") for n in names) else ""
            for n in names:
                rel_path = n[len(prefix):]
                if not rel_path or set(Path(rel_path).parts) & SKIP_PARTS:
                    continue
                dst = self.app_root / rel_path
                if self.app_root.resolve() not in dst.resolve().parents:
                    continue                          # no path tricks out of the app folder
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(z.read(n))
                copied += 1
        done = {"version": rel["version"], "backup": str(backup), "files": copied, "probe": None,
                "packs": self.install_packs(rel.get("packs") or [], token)}
        done["probe"] = self._install_probe(rel, token, stamp)
        return done

    def install_compiled(self, rel: dict) -> dict:
        """0.74.25.49: a compiled build - the new dist verified and unpacked next to this one, the assets only when
        they changed, the core as usual; the folder swap runs after the app closes (done["swap"] = the script)."""
        import os
        from . import compiled_update as cu
        if self.game_running():
            raise RuntimeError("Close American Truck Simulator first.")
        token = self._token()
        c = rel["compiled"]
        data = self.fetch(c["zip"], token, "application/octet-stream")
        cu.verify(data, c.get("sha256"))
        dist = cu.dist_root()
        assets = None
        if c.get("assets") and c.get("assets") != cu.local_assets_hash(dist) and c.get("assets_zip"):
            assets = self.fetch(c["assets_zip"], token, "application/octet-stream")
            cu.verify(assets, c.get("assets_sha256"))
        new, n = cu.stage(dist, data, assets)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        # 2026-11-05: the EXE the new folder holds (TruckerLife.exe after the rename), not necessarily this one's name
        script = cu.write_swap(self.data_dir, dist, new, cu.main_exe(new, Path(sys.executable).name), os.getpid())
        return {"version": rel["version"], "backup": str(dist.with_name(dist.name + ".old")) + " (until the swap)",
                "files": n, "probe": self._install_core(rel, token, stamp),
                "packs": self.install_packs(rel.get("packs") or [], token), "swap": str(script),
                "assets": "new" if assets is not None else "kept"}

    def _install_core(self, rel: dict, token, stamp: str):
        """A compiled build's core (SEC-01): Base keeps the signed core in <data>/core (core_fetch - checked again at
        each use; core_swap puts it in the game with ATS closed); the dev edition's compiled build puts it in the game
        itself, as before (signed, or from its LAN test folder)."""
        info = rel.get("core")
        if info and getattr(self, "edition", None) == "base":
            from . import core_fetch
            if core_fetch.needed(self.data_dir, info):
                core_fetch.download(self.data_dir, info, lambda url: self.fetch(url, token, "application/octet-stream"))
            return str(core_fetch.installed(self.data_dir))
        if not info and not rel.get("probe"):
            return None
        return self._install_probe(rel, token, stamp)

    def _install_probe(self, rel: dict, token, stamp: str):
        """The release's Trucker Life Core into the game's plugin folder (the old one stashed). None = no core in it.
        SEC-01: the core is the one the signed manifest names (rel["core"]: its SHA-256 must match); an asset that only
        has the core's name (rel["probe"]) is taken only on the dev edition's unsigned channels (unsigned_ok)."""
        info = rel.get("core")
        url, want = (info["url"], str(info["sha256"]).lower()) if info else (rel.get("probe"), None)
        if not url:
            return None
        if want is None and not self.unsigned_ok():
            return "not installed: the core is not named in the signed release"
        pdir = self.probe_dir()
        if pdir is None:
            return "not installed: probe folder not found"
        dll = self.fetch(url, token, "application/octet-stream")
        got = hashlib.sha256(dll).hexdigest()
        if want is not None and got != want:
            raise RuntimeError("The core download does not match the signed release; the old core is untouched.")
        from .core_names import CORE_DLL, LEGACY, LEGACY_DLL
        # 0.74.24: Trucker Life Core; in a folder not moved yet the old name stays (the move renames it)
        cur = Path(pdir) / (LEGACY_DLL if Path(pdir).name == LEGACY else CORE_DLL)
        tmp = cur.with_name(cur.name + ".new")
        tmp.write_bytes(dll)
        if hashlib.sha256(tmp.read_bytes()).hexdigest() != (want or got):     # the file written is the checked one
            tmp.unlink(missing_ok=True)
            raise RuntimeError("The core was not written whole; the old core is untouched.")
        if cur.is_file():
            from .plugin_housekeeping import stash
            stash(cur, stamp)                         # kept outside the game folder
        tmp.replace(cur)
        return str(cur)


def restart_later(run_bat: Path, seconds: int = 5) -> None:
    """Start run.bat a few seconds after this process has gone (the single-instance mutex must be free)."""
    if sys.platform != "win32":
        return
    # 0.46.2: call run.bat inside this hidden cmd ("start" of a .bat opened a console that stayed: cmd /K)
    subprocess.Popen(f'cmd /c ping -n {seconds + 1} 127.0.0.1 >nul & call "{run_bat}"',
                     cwd=str(run_bat.parent), creationflags=0x00000008 | 0x08000000)
