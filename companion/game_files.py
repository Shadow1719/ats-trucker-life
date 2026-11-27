"""0.74.26 (docs/MODULAR_BASE.md): reading the installed game - where it is, the mod folder, one archive's files
(HashFS / ZIP, with the has / has-not index), the active mods, the Workshop folders, the game's own archives. Moved out
of economy_mod / physics_mod / parking_mod: the mods integration in Base reads the game too, without the generators."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import threading
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "scs-defs"))
from hashfs import HashFS  # noqa: E402

from .autostart import find_ats_dir  # noqa: E402

ATS = find_ats_dir(Path(r"C:\Program Files (x86)\Steam\steamapps\common\American Truck Simulator"))
MODS = Path.home() / "Documents" / "American Truck Simulator" / "mod"
MAP_MODS = ("coast_to_coast", "eastern_canada_expansion", "western_canada_expansion", "more american cities", "more_american_cities")


def workshop_dirs(ats: Path = ATS) -> list[Path]:
    """steamapps/workshop/content/270880 next to the game's steamapps folder."""
    return [p for p in [ats.parent.parent / "workshop" / "content" / "270880"] if p.is_dir()]


def game_archives(ats: Path = ATS) -> list[Path]:
    """The game's own archives in load order (base first, DLCs after)."""
    names = sorted(ats.glob("*.scs"))
    return [p for p in names if not p.name.startswith("dlc_")] + [p for p in names if p.name.startswith("dlc_")]


# ---- reading the game ----------------------------------------------------------------------------------------
# 0.68 (profile 2026-10-16: 85 mods on a test PC): every generator opened EVERY archive just to ask "do you have
# def/x.sii?" - millions of ZIP header reads at each start, and the background scans starved the UI. Now an archive is
# opened only when the answer is not known yet: what an archive answered (has / has not, per asked path) is kept per
# (path, size, mtime), in memory and in <data>/archive_index.json - small, only the asked paths.
_INDEX_PREFIXES = ("def/", "unit/", "material/", "vehicle/")
_INDEX: dict = {}
_INDEX_LOCK = threading.Lock()
_INDEX_STATE = {"loaded": False, "dirty": False}


def _index_file() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ATSDriverExpenses" / "archive_index.json"


def _index_load() -> None:
    if _INDEX_STATE["loaded"]:
        return
    _INDEX_STATE["loaded"] = True
    try:
        data = json.loads(_index_file().read_text(encoding="utf-8"))
        if data.get("v") == 2:
            _INDEX.update(data.get("a") or {})
    except (OSError, ValueError, AttributeError):
        pass
    import atexit
    atexit.register(index_save)


def index_save() -> None:
    """Write the archive index (at exit)."""
    with _INDEX_LOCK:
        if not _INDEX_STATE["dirty"]:
            return
        keep = {k: v for k, v in _INDEX.items() if Path(v.get("p", "")).exists()}
        _INDEX_STATE["dirty"] = False
    try:
        f = _index_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps({"v": 2, "a": keep}), encoding="utf-8")
        tmp.replace(f)
    except OSError:
        pass


class Source:
    """One archive (HashFS .scs or ZIP .scs/.zip): only the files we need. Opened on first real use (0.68)."""

    def __init__(self, path: Path):
        self.path, self.name = Path(path), Path(path).name
        st = self.path.stat()                       # a missing archive still fails here, as before
        self._key = f"{self.path}|{st.st_size}|{int(st.st_mtime)}"
        self._hfs = self._zip = None
        self._opened = False
        with _INDEX_LOCK:
            _index_load()
            self._entry = _INDEX.setdefault(self._key, {"p": str(self.path), "h": {}})

    def _open(self) -> None:
        if self._opened:
            return
        self._opened = True
        with open(self.path, "rb") as f:
            magic = f.read(4)
        self._hfs = HashFS(str(self.path)) if magic == b"SCS#" else None
        self._zip = zipfile.ZipFile(self.path) if magic[:2] == b"PK" else None

    @property
    def hfs(self):
        self._open()
        return self._hfs

    @property
    def zip(self):
        self._open()
        return self._zip

    def close(self) -> None:
        for obj in (self._zip, getattr(self._hfs, "f", None)):
            try:
                if obj is not None:
                    obj.close()
            except Exception:  # noqa: BLE001
                pass

    def walk(self, folder: str):
        """Every file under folder, sub-folders included."""
        if self.hfs is not None:
            r = self.hfs.listdir(folder)
            if not r:
                return
            for f in r[1]:
                yield f"{folder}/{f}"
            for d in r[0]:
                yield from self.walk(f"{folder}/{d}")
        elif self.zip is not None:
            yield from (n for n in self.zip.namelist() if n.startswith(folder + "/") and not n.endswith("/"))

    def list(self, folder: str) -> list[str]:
        if self.hfs is not None:
            r = self.hfs.listdir(folder)
            return [f"{folder}/{f}" for f in (r[1] if r else [])]
        if self.zip is not None:
            return [n for n in self.zip.namelist() if n.startswith(folder + "/") and "/" not in n[len(folder) + 1:]]
        return []

    def read(self, path: str) -> str | None:
        known = path.startswith(_INDEX_PREFIXES)
        if known and self._entry["h"].get(path) is False:
            return None                             # this archive said "not here" before: no need to open it
        text = None
        try:
            if self.hfs is not None:
                text = self.hfs.read(path).decode("utf-8", "replace") if self.hfs.has(path) else None
            elif self.zip is not None:
                try:
                    text = self.zip.read(path).decode("utf-8", "replace")
                except KeyError:
                    text = None
        except Exception:  # noqa: BLE001 - an unreadable member
            return None
        if known and self._entry["h"].get(path) != (text is not None):
            with _INDEX_LOCK:
                self._entry["h"][path] = text is not None
                _INDEX_STATE["dirty"] = True
        return text


def active_mods(log: Path | None = None) -> set[str] | None:
    """Mod package names active in the last game session (game.log.txt), or None when unknown."""
    log = log or Path.home() / "Documents" / "American Truck Simulator" / "game.log.txt"
    try:
        text = log.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    # 0.56: game.log.txt is rewritten at every game start, so every "Active ... mod" line is from the last session.
    # (It used to split on "[mods] Active " and keep the last block - that is one line: only the LAST mod counted.)
    # 0.56: names can have spaces ("my map mod (v1.0b)"): the name ends at " (name:" when the line has it
    # (a Code, the 1.60 log); a Workshop item "id 1247532088" also counts as its bare id.
    found = set()
    for line in re.findall(r"\[mods\] Active (?:local|workshop) mod (.+)", text):
        name = line.split(" (name:")[0] if " (name:" in line else line.split()[0]
        name = name.strip().lower()
        found.add(name)
        if re.fullmatch(r"id \d+", name):
            found.add(name[3:])
    return found or None


# 2026-11-04: from economy_mod.py - the game + DLC + map mods' archives, read by every generator
def archive_paths(ats: Path = ATS, mods: Path = MODS, only_active: bool = False) -> list[Path]:
    """def.scs + whatever DLC is installed (none, some or all) + the map mods (only the active ones if asked)."""
    out = [ats / "def.scs"] + sorted(ats.glob("dlc_*.scs"))
    active = active_mods() if only_active else None
    if mods.is_dir():
        for p in sorted(mods.iterdir()):
            n = p.name.lower().replace("-", "_")
            if active is not None and p.stem.lower() not in active:
                continue
            if p.suffix.lower() in (".scs", ".zip") and any(k in n or k in p.name.lower() for k in MAP_MODS):
                out.append(p)
    return out


def sources(ats: Path = ATS, mods: Path = MODS, only_active: bool = False) -> list[Source]:
    """The game + DLC, and the map mods that were active in the last session (all of them if unknown).
    A DLC or mod archive that cannot be read (half downloaded, new format) is skipped; def.scs must read."""
    out = []
    for p in archive_paths(ats, mods, only_active):
        try:
            out.append(Source(p))
        except Exception:  # noqa: BLE001 - skip that archive only
            if p.name == "def.scs":
                raise
    return out


def game_signature(ats: Path = ATS, mods: Path = MODS) -> str:
    """Changes when the game updates/downgrades or a DLC / map mod is added or removed -> time to rebuild."""
    h = hashlib.sha1()
    for p in archive_paths(ats, mods):
        try:
            st = p.stat()
        except OSError:
            continue
        h.update(f"{p.name.lower()}|{st.st_size}|{int(st.st_mtime)}\n".encode())
    return h.hexdigest()[:16]


def collect(srcs: list[Source], folder: str) -> dict[str, tuple[str, str]]:
    """path -> (text, archive); later archives (DLC, mods) win like in the game."""
    files = {}
    for s in srcs:
        for p in s.list(folder):
            if p.endswith((".sii", ".sui")):
                t = s.read(p)
                if t is not None:
                    files[p] = (t, s.name)
    return files


def first(srcs: list[Source], path: str) -> tuple[str, str] | None:
    got = None
    for s in srcs:
        t = s.read(path)
        if t is not None:
            got = (t, s.name)
    return got
