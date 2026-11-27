"""0.74.26 (docs/ADDONS.md): Base's addons - installed from a signed package, switched on / off, verified each start.

A package (.tladdon) is a zip: addon.json (the manifest), addon.sig (Ed25519 over addon.json's bytes, our key -
addon_keys.PUBLIC) and payload/<files>. The manifest names every file with its SHA-256; installing checks the
signature, then every file against it, and nothing outside the list gets in. Installed addons live in
<data>/addons/<id>/; which ones are on is <data>/addons/state.json.

Kinds: "app" - a whole app that takes over when it is on (the Dev addon: the dev app with its own Python and the full
core; Base hands over to it at start, and runs itself when it is off). Addons that plug into Base's own process come
with the first paid addon.

Security audit 2026-11: an installed folder is used only while every listed file matches its SHA-256 and no code
file the manifest does not list sits in it (files_ok - SEC-03 / SEC-07: checked at each start, the hand-over too);
the hash list is the one in the manifest bytes whose signature was checked (SEC-08); an older version never replaces
a newer one unless asked (SEC-10)."""
from __future__ import annotations

import hashlib
import json
import shutil
import zipfile
from pathlib import Path

from . import ed25519
from .addon_keys import PUBLIC

MANIFEST, SIGNATURE, PAYLOAD = "addon.json", "addon.sig", "payload/"
FORMAT = 1
# SEC-03 / SEC-07: a file of these kinds in an addon folder must be one its manifest lists
CODE_SUFFIXES = {".py", ".pyc", ".pyo", ".pyd", ".pyw", ".pth", ".so", ".dll", ".exe", ".com", ".scr", ".bat", ".cmd",
                 ".ps1", ".vbs", ".js", ".sys", ".ocx", ".cpl", ".msi", ".lnk", ".asi", ".zip"}


class AddonError(Exception):
    pass


def addons_dir(data: Path) -> Path:
    return Path(data) / "addons"


def _state_file(data: Path) -> Path:
    return addons_dir(data) / "state.json"


def _state(data: Path) -> dict:
    try:
        d = json.loads(_state_file(data).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def check(manifest: bytes, signature_hex: str, public: bytes = PUBLIC) -> dict:
    """The manifest when our signature is on it, else AddonError."""
    try:
        sig = bytes.fromhex(signature_hex.strip())
    except ValueError:
        raise AddonError("the signature is not readable") from None
    if not ed25519.verify(public, manifest, sig):
        raise AddonError("the signature does not match - not one of our addons, or changed after it was signed")
    m = json.loads(manifest)
    if m.get("format") != FORMAT or not isinstance(m.get("id"), str) or not m["id"].isidentifier():
        raise AddonError("unknown addon format")
    if not isinstance(m.get("files"), dict) or not m["files"]:
        raise AddonError("the addon lists no files")
    return m


def version_key(v) -> tuple:
    import re
    return tuple(int(n) for n in re.findall(r"\d+", str(v or "").split("-")[0])[:4]) or (0,)


def mutable_of(m: dict) -> tuple:
    """An "app" addon's signed "mutable" list: folders (ending in "/") that program updates in place by itself (the
    Dev addon's app/ - the dev app's own test-channel updates), so their files are not pinned. Never the program."""
    got = m.get("mutable") if m.get("kind") == "app" else None
    return tuple(x for x in got if isinstance(x, str) and x.endswith("/") and _safe(x.rstrip("/"))) \
        if isinstance(got, list) else ()


def files_ok(folder: Path, files: dict, log=lambda m: None, mutable: tuple = ()) -> bool:
    """Every listed file matches its SHA-256, and no code file outside the list is in the folder (Python's own
    __pycache__ folders aside: nothing of ours loads from them - feature_addons' loader runs the checked source).
    `mutable` (mutable_of) = folders left out of both checks."""
    folder = Path(folder)
    for rel, want in files.items():
        if not _safe(rel):
            return False
        if rel.startswith(tuple(mutable)) or "/__pycache__/" in "/" + rel:
            continue                                  # 2026-11-04: Python rewrites its caches (an older Dev addon listed them)
        h = hashlib.sha256()
        try:
            with (folder / rel).open("rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
        except OSError:
            log(f"missing: {rel}")
            return False
        if h.hexdigest() != want:
            log(f"changed: {rel}")
            return False
    listed = set(files) | {MANIFEST, SIGNATURE}
    for f in folder.rglob("*"):
        rel = f.relative_to(folder)
        if "__pycache__" in rel.parts or rel.as_posix() in listed or (rel.as_posix() + "/").startswith(tuple(mutable)):
            continue
        if f.is_symlink() or (f.is_file() and f.suffix.lower() in CODE_SUFFIXES):
            log(f"not in its manifest: {rel.as_posix()}")
            return False
    return True


def _safe(rel: str) -> bool:
    p = Path(rel)
    return bool(rel) and not p.is_absolute() and ".." not in p.parts and ":" not in rel and "\\" not in rel


def apply_staged(data: Path, log=lambda m: None) -> list:
    """0.78.3: at start, before any addon module loads - the packages staged while the app ran go into place."""
    root = addons_dir(data)
    done = []
    for st in sorted(root.glob(".*.staged")) if root.is_dir() else []:
        aid = st.name[1:-len(".staged")]
        dst, old = root / aid, root / f".{aid}.old"
        try:
            if old.exists():
                shutil.rmtree(old)
            if dst.exists():
                dst.rename(old)
            st.rename(dst)
            shutil.rmtree(old, ignore_errors=True)
            done.append(aid)
            log(f"Addons: {aid} - the update downloaded last time is in place")
        except OSError as e:
            log(f"Addons: {aid} - the staged update could not go in ({e}); the old one stays")
    return done


def install(package: Path, data: Path, log=lambda m: None, public: bytes = PUBLIC, allow_older: bool = False,
            defer: bool = False) -> dict:
    """Unpack a .tladdon into <data>/addons/<id> after checking it all; the old copy is replaced only when the new one
    is complete. Returns the manifest. SEC-10: a version lower than the installed one is refused unless allow_older
    (the player chose "install an older version")."""
    with zipfile.ZipFile(package) as z:
        names = set(z.namelist())
        if MANIFEST not in names or SIGNATURE not in names:
            raise AddonError("not an addon package (no manifest / signature)")
        raw = z.read(MANIFEST)
        m = check(raw, z.read(SIGNATURE).decode("ascii", "replace"), public)
        files = m["files"]
        for rel in files:
            if not _safe(rel):
                raise AddonError(f"a file outside the addon: {rel}")
        extra = [n for n in names if n.startswith(PAYLOAD) and not n.endswith("/") and n[len(PAYLOAD):] not in files]
        if extra or any(n not in (MANIFEST, SIGNATURE) and not n.startswith(PAYLOAD) for n in names):
            raise AddonError("the package holds files its manifest does not list")
        root = addons_dir(data)
        new, old, dst = root / f".{m['id']}.new", root / f".{m['id']}.old", root / m["id"]
        have = next((a for a in installed(data, public) if a["id"] == m["id"]), None)
        if have and not allow_older and version_key(m.get("version")) < version_key(have["version"]):
            raise AddonError(f"an older version ({m.get('version')}) than the one installed ({have['version']}) - "
                             "not installed")
        for d in (new, old):
            if d.exists():
                shutil.rmtree(d)
        new.mkdir(parents=True)
        for rel, want in files.items():
            out = new / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            h = hashlib.sha256()
            try:
                with z.open(PAYLOAD + rel) as src, out.open("wb") as f:
                    for chunk in iter(lambda: src.read(1 << 20), b""):
                        h.update(chunk)
                        f.write(chunk)
            except KeyError:
                shutil.rmtree(new)
                raise AddonError(f"a listed file is missing: {rel}") from None
            if h.hexdigest() != want:
                shutil.rmtree(new)
                raise AddonError(f"a file was changed: {rel}")
        (new / MANIFEST).write_bytes(raw)
        (new / SIGNATURE).write_bytes(z.read(SIGNATURE))
    if defer and dst.exists():
        # 0.78.3 (the maintainer: "knock_visit ... does not match its addon's signature" - the new files went over the ones the
        # running app had loaded; a module imported later failed its check): staged, swapped in at the next start
        staged = root / f".{m['id']}.staged"
        if staged.exists():
            shutil.rmtree(staged)
        new.rename(staged)
        log(f"Addon downloaded: {m.get('name') or m['id']} {m.get('version', '')} - in place at the next start")
        return m
    if dst.exists():
        dst.rename(old)
    new.rename(dst)
    if old.exists():
        shutil.rmtree(old, ignore_errors=True)
    log(f"Addon installed: {m.get('name') or m['id']} {m.get('version', '')}")
    return m


def installed(data: Path, public: bytes = PUBLIC) -> list[dict]:
    """The installed addons whose signature checks out, with "on" from state.json."""
    on = _state(data).get("enabled") or {}
    out = []
    root = addons_dir(data)
    for d in sorted(root.iterdir()) if root.is_dir() else []:
        if d.name.startswith(".") or not d.is_dir():
            continue
        try:
            m = check((d / MANIFEST).read_bytes(), (d / SIGNATURE).read_text(encoding="ascii"), public)
        except (OSError, AddonError, ValueError):
            continue
        if m["id"] != d.name:
            continue
        out.append({"id": m["id"], "name": m.get("name") or m["id"], "version": m.get("version", ""),
                    "kind": m.get("kind", ""), "description": m.get("description", ""), "on": bool(on.get(m["id"])),
                    "folder": str(d), "run": m.get("run"),
                    "files": m["files"],             # SEC-08: from the manifest bytes whose signature was checked
                    "mutable": mutable_of(m),
                    "licence": m.get("licence") is True,     # a paid addon: loaded only with a licence (licences.py)
                    # Patreon early access: before this date only with an early token (early_access.py)
                    "early_until": m.get("early_until") if isinstance(m.get("early_until"), str) else None})
    return out


def set_enabled(data: Path, addon_id: str, on: bool) -> None:
    st = _state(data)
    st.setdefault("enabled", {})[addon_id] = bool(on)
    f = _state_file(data)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=1), encoding="utf-8")
    tmp.replace(f)


def handover(data: Path, public: bytes = PUBLIC, log=lambda m: None) -> tuple[list[str], Path] | None:
    """The command of the "app" addon that is on (the Dev addon): (argv, cwd), its program inside its own folder.
    None = Base runs itself. 2026-11-04 (the maintainer: the Dev addon on, yet Base started, with no word why): every reason
    an "app" addon that is on is not started goes to ``log``."""
    for a in installed(data, public):
        if not a["on"] or a["kind"] != "app" or not isinstance(a.get("run"), dict):
            continue
        folder = Path(a["folder"]).resolve()
        run = a["run"]
        exe = (folder / str(run.get("exe", ""))).resolve()
        cwd = (folder / str(run.get("cwd", "."))).resolve()
        if folder not in exe.parents or not exe.is_file() or (cwd != folder and folder not in cwd.parents):
            log(f"Addons: {a['id']} is on but its program is missing ({exe}) - Base runs")
            continue
        # SEC-07: the program is one the manifest lists, and every file still matches it (at each start)
        rel_exe = exe.relative_to(folder).as_posix()
        mutable = a.get("mutable") or ()
        if rel_exe not in a["files"] or rel_exe.startswith(tuple(mutable)) or \
                not files_ok(folder, a["files"], log=lambda m: log(f"Addons: {a['id']} {m}"), mutable=mutable):
            log(f"Addons: {a['id']} is on but its files are not the signed ones - Base runs (install it again)")
            continue
        args = [str(x) for x in run.get("args") or []]
        return [str(exe), *args], cwd
    return None
