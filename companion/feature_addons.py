"""0.74.26 (docs/FRAMEWORK.md; the maintainer 2026-11-03: "Trucker Life Framework - everything in it an addon: weather, radio,
walking in the cab, outside... so a player takes out what he does not want"): which free addons run in this start, and
the app class made of them.

An addon is a module of modules.py with removable=True. Its code is either here already (a source copy, the dev app)
or comes from an installed addon folder - "module" kind (addons.py), its files at companion/<name>.pyd: each start
checks the signature and every file's SHA-256, then a finder at the end of sys.meta_path serves companion.<name> from
those folders, so the addon's modules import as if they were next to the others (what is already here wins). A folder
that does not check out is never loaded.

Security audit 2026-11 (SEC-03 / SEC-08 / SEC-10): the finder serves ONLY the files a folder's checked manifest lists
(a module name -> (file, SHA-256)); a folder holding a code file its manifest does not list is not loaded at all; a
.py is run from the bytes hashed right before (never re-read, no __pycache__), a .pyd is hashed again right before
it loads; between the user's copy of an addon and the bundled one the higher version wins (the bundled on a tie).

Which are on: <data>/addons/state.json "features" ({id: bool}, missing = on - the free addons come on). Turning one
on or off takes effect at the next start (the app class is made once)."""
from __future__ import annotations

import hashlib
import importlib
import importlib.abc
import importlib.util
import json
from pathlib import Path

from . import addons, modules

PKG = __package__ or "companion"


def _state(data: Path) -> dict:
    return addons._state(data)


def set_on(data: Path, addon_id: str, on: bool) -> None:
    st = _state(data)
    st.setdefault("features", {})[addon_id] = bool(on)
    f = addons._state_file(data)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=1), encoding="utf-8")
    tmp.replace(f)


def is_on(data: Path, addon_id: str) -> bool:
    return (_state(data).get("features") or {}).get(addon_id) is not False


def _files_ok(folder: Path, files: dict) -> bool:
    return addons.files_ok(folder, files)


def checked(data: Path, extra: tuple = (), public: bytes | None = None, log=lambda m: None, licensed=None) -> dict:
    """{addon id: {"folder", "version", "files"}} for every installed "module" addon that checks out (signature +
    every file + no unlisted code). `extra` = more addons folders (the ones the installer put next to the app).
    SEC-10: when both have it, the higher version wins; on a tie the bundled one (it came with the signed app).
    A paid addon (its signed manifest says "licence": true) only with a valid licence on this PC (licences.py)."""
    found = {}
    kw = {} if public is None else {"public": public}
    if licensed is None:
        from . import early_access, licences
        dev = early_access.dev(data)                    # 2026-11-04: the maintainer's Patreon account = every paid addon
        licensed = lambda i: dev or licences.valid(data, i) is not None   # noqa: E731
    for root in (*extra, Path(data)):
        for a in addons.installed(root, **kw) if Path(root).is_dir() else []:
            if a["kind"] != "module":
                continue
            if a.get("licence") and not licensed(a["id"]):
                log(f"Addons: {a['name']} {a['version']} - no licence on this PC, not loaded")
                continue
            if a.get("early_until"):
                from . import early_access
                if early_access.locked(data, a["early_until"]):
                    log(f"Addons: {a['name']} {a['version']} - early access for Patreon members until "
                        f"{a['early_until']}, not loaded")
                    continue
            folder = Path(a["folder"])
            why = []
            if not addons.files_ok(folder, a["files"], log=why.append):     # SEC-08: the checked manifest's list
                log(f"Addons: {a['name']} {a['version']} - its files do not match its signature"
                    f"{' (' + why[0] + ')' if why else ''}, not loaded")
                continue
            have = found.get(a["id"])
            if have and addons.version_key(a["version"]) <= addons.version_key(have["version"]):
                log(f"Addons: {a['name']} {a['version']} in {folder} - {have['version']} is used")
                continue
            found[a["id"]] = {"folder": folder, "version": a["version"], "files": dict(a["files"])}
    return found


def folders(data: Path, extra: tuple = (), public: bytes | None = None, log=lambda m: None) -> dict:
    """{addon id: its folder} of checked() - see there."""
    return {i: c["folder"] for i, c in checked(data, extra, public, log).items()}


def present(mod: modules.Module) -> bool:
    """Every file its mixins live in can be imported (here, or from an addon folder already on the path)."""
    for spec in mod.mixins:
        try:
            if importlib.util.find_spec(f"{PKG}.{spec.split('.')[0]}") is None:
                return False
        except (ImportError, ValueError):
            return False
    return bool(mod.mixins)


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


class _CheckedSource(importlib.abc.Loader):
    """A listed .py: read once, hashed, and that very text is run (SEC-08 - no second read, no .pyc)."""

    def __init__(self, path: Path, sha256: str):
        self.path, self.sha256 = Path(path), sha256

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        raw = self.path.read_bytes()
        if _sha(raw) != self.sha256:
            raise ImportError(f"{self.path.name} does not match its addon's signature - not loaded")
        exec(compile(raw, str(self.path), "exec", dont_inherit=True), module.__dict__)


def _checked_extension(name: str, path: Path, sha256: str):
    from importlib.machinery import ExtensionFileLoader

    class _CheckedExtension(ExtensionFileLoader):
        def create_module(self, spec):
            # SEC-08: hashed again right before Windows maps it (the narrowest a file-based loader can make it)
            if _sha(Path(self.path).read_bytes()) != sha256:
                raise ImportError(f"{Path(self.path).name} does not match its addon's signature - not loaded")
            return super().create_module(spec)
    return _CheckedExtension(name, str(path))


class AddonFinder:
    """companion.<name> from the checked addon folders (a compiled .pyd, or a .py), after every other finder.
    SEC-03: only a file its folder's checked manifest lists (companion/<name>.<ext>), with its SHA-256.
    2026-11-04 (step 4): also one level of sub-package, companion.<package>.<name> (the paid needs addon reads the
    player's save with the save editor's parser); the package itself is a namespace one."""

    def __init__(self):
        self.dirs: list[Path] = []
        self.modules: dict[str, tuple[Path, str]] = {}          # short name -> (file, sha256); the first folder wins
        self.packages: set[str] = set()                         # companion.<package> with modules of an addon

    def add(self, folder: Path, files: dict) -> Path:
        """A checked addon folder's companion/ modules (files = its manifest's {relative path: sha256})."""
        from importlib.machinery import EXTENSION_SUFFIXES
        sub = Path(folder) / PKG
        found = {}
        for rel, sha in files.items():
            parts = rel.split("/")
            if len(parts) not in (2, 3) or parts[0] != PKG:
                continue
            fname, pkg = parts[-1], (parts[1] + "." if len(parts) == 3 else "")
            if pkg and not parts[1].isidentifier():
                continue
            here = sub / parts[1] if pkg else sub
            suffix = next((x for x in EXTENSION_SUFFIXES if fname.endswith(x)), None)
            if suffix:
                found[pkg + fname[:-len(suffix)]] = (here / fname, sha)          # compiled first, as before
            elif fname.endswith(".py") and pkg + fname[:-3] not in found:
                found[pkg + fname[:-3]] = (here / fname, sha)
        for short, (f, sha) in found.items():
            if all(x.isidentifier() for x in short.split(".")) and not short.endswith("__init__"):
                self.modules.setdefault(short, (f, sha))
                if "." in short:
                    self.packages.add(short.split(".")[0])
        if sub not in self.dirs:
            self.dirs.append(sub)
        return sub

    def find_spec(self, name, path=None, target=None):
        if not name.startswith(PKG + ".") or name.count(".") not in (1, 2):
            return None
        short = name.split(".", 1)[1]
        if "." not in short and short in self.packages and short not in self.modules:
            from importlib.machinery import ModuleSpec
            spec = ModuleSpec(name, None, is_package=True)          # a namespace package: its modules come from here
            spec.submodule_search_locations = []
            return spec
        got = self.modules.get(short)
        if got is None:
            return None
        f, sha = got
        if not f.is_file():
            return None
        from importlib.machinery import EXTENSION_SUFFIXES
        if any(f.name.endswith(x) for x in EXTENSION_SUFFIXES):
            return importlib.util.spec_from_file_location(name, f, loader=_checked_extension(name, f, sha))
        return importlib.util.spec_from_file_location(name, f, loader=_CheckedSource(f, sha))


FINDER = AddonFinder()


def prepare(data: Path, extra: tuple = (), log=lambda m: None) -> set:
    """At start: the checked addon folders to the finder, then the addons that are here and on (and whose required
    addons are too). Sets modules.ACTIVE - the Settings, the radial and the tiers follow it."""
    import sys
    if FINDER not in sys.meta_path:
        sys.meta_path.append(FINDER)
    addons.apply_staged(data, log=log)             # 0.78.3: the packages downloaded while the app ran, before any loads
    for addon_id, c in checked(data, extra, log=log).items():
        if (c["folder"] / PKG).is_dir() and (c["folder"] / PKG) not in FINDER.dirs:
            FINDER.add(c["folder"], c["files"])
            log(f"Addons: {addon_id} {c['version']} from {c['folder']}")
    on = {m.id for m in modules.MODULES if m.removable and is_on(data, m.id) and present(m)}
    modules.ACTIVE = _with_requires(on)
    return modules.ACTIVE


def _with_requires(on: set) -> set:
    """FW-14: drop an addon whose required addon is not on, until nothing changes (A -> B -> C, C missing: both go)."""
    on = set(on)
    while True:
        keep = {i for i in on if all(r in on for r in modules.BY_ID[i].requires)}
        if keep == on:
            return on
        on = keep


def app_dir_tick(app, send=None) -> None:
    """2026-11-05 (the maintainer's phone showed Fargo and last night's radar, the truck at Edmonton): each game connection, the
    core is told which app's data folder is ours - "APPDIR base" / "APPDIR dev" (the full core a licensed PC gets is
    built for the dev folder; on Base it read the dev app's old phone frames and wrote the cities where Base never
    looks). A name the core maps to one of two fixed folders, never a path."""
    from . import probe_dashboard
    from .edition import edition
    if not probe_dashboard.state.get("connected"):
        app._app_dir_sent = False
        return
    if getattr(app, "_app_dir_sent", False):
        return
    if (send or probe_dashboard.send_command)("APPDIR " + ("base" if edition() == "base" else "dev")):
        app._app_dir_sent = True


def core_off_tick(app, send=None) -> None:
    """Each game connection: what the core must be told about the Framework's addons that are off (the drawn phone
    shows until the core hears HUDCFG 0). Nothing in the dev app (every addon there)."""
    from . import probe_dashboard
    app_dir_tick(app, send)
    if modules.ACTIVE is None:
        return
    if not probe_dashboard.state.get("connected"):
        app._core_off_sent = False
        return
    if getattr(app, "_core_off_sent", False):
        return
    send = send or probe_dashboard.send_command
    for m in modules.MODULES:
        if m.removable and m.id not in modules.ACTIVE:
            for line in m.core_off:
                send(line)
    app._core_off_sent = True


def texts(addon_id: str) -> bool:
    """2026-11-05 (the maintainer's screenshot: the bought CB showed "cb_card", "cb_test"... in Settings): a paid addon brings its
    own texts as companion/addon_texts_<id> (build_paid_addons.py writes it; importing it registers them). The dev tree
    has every text already, so none is there - nothing to do."""
    try:
        importlib.import_module(f".addon_texts_{addon_id}", PKG)
        return True
    except ImportError:
        return False


def compose(base_cls: type, ids) -> type:
    """The app class: the host's class with the mixins of the addons that are on. An addon whose mixins do not import
    is left out whole (the class's ADDONS_MISSING says why - the app logs it)."""
    mixins, missing, ok = [], [], set()
    for m in modules.MODULES:
        if m.id not in ids:
            continue
        got = []
        for spec in m.mixins:
            file, cls = spec.split(".")
            try:
                got.append(getattr(importlib.import_module(f".{file}", PKG), cls))
            except (ImportError, AttributeError) as e:
                missing.append(f"{m.id}: {type(e).__name__}: {e}")
                break
        else:
            mixins += [c for c in got if c not in mixins]       # a mixin two addons share (the ring) goes in once
            ok.add(m.id)
            texts(m.id)
    if modules.ACTIVE is not None:
        modules.ACTIVE = _with_requires(modules.ACTIVE & ok)   # one that did not load is not there for the Settings either
    return type(base_cls.__name__, (base_cls, *mixins), {"ADDONS_ON": tuple(sorted(ok)), "ADDONS_MISSING": tuple(missing)})
