"""2026-11-08 (the maintainer: "trebuie sa avem live logs si o atentionare inainte sa pornesti jocul, DACA aplicatia face ceva sau
ii lipseste ceva. eu nu am de unde sa stiu ca lipsesc fisiere"): is the app ready for the game?

The checks only read: which core is in the game against the one this PC should have, what is still being downloaded or
waits for a restart, and whether every switched-on addon has its files. Each finding says what it costs in game and what
to do, in plain words. Levels:
  wait    - the app is working on it: do not start the game yet (or close it: see in_game)
  restart - something waits for a restart of the app
  missing - the game can run, but this part stays silent / absent

ReadyMixin runs it every few seconds, logs every change (so a support archive shows it), and the web pages show it on
every look (core.js #tl-ready). The game running = the same findings as a message in game, once each."""
from __future__ import annotations

import hashlib
import os
import time
from pathlib import Path

from . import res

TICK_MS = 5000
LOG_LINES = 200
CORE_TAIL_BYTES = 64 * 1024

# what ships outside the addons' own file lists: (addon, folder or file under the data folder, the text's key)
CONTENT = (("cb", ("cb_library", "lines_app.csv"), "ready_cb_lines"),
           ("cb", ("driver_voices", "elevenlabs", "cb"), "ready_cb_voice"),
           ("needs", ("driver_voices", "elevenlabs"), "ready_driver_voice"),
           ("law", ("knock_audio",), "ready_police_voice"),
           ("law", ("portraits",), "ready_portraits"))


def has_content(path: Path) -> bool:
    """A file, or a folder with at least one file in it."""
    try:
        if path.is_file():
            return True
        with os.scandir(path) as it:
            return any(e.is_file() for e in it)
    except OSError:
        return False


def _asset_there(pattern: str, roots: list) -> bool:
    """A Module.assets / Module.data entry: a file, a folder or a name with * (needs/act_*), in any addon's folder."""
    for r in roots:
        if "*" in pattern:
            folder, _, name = pattern.rpartition("/")
            try:
                if any(Path(r, folder).glob(name)):
                    return True
            except OSError:
                pass
        elif Path(r, pattern).exists():
            return True
    return False


def missing_files(mod, roots: list | None = None) -> list[str]:
    """The files an addon says it ships and that are not on this PC."""
    roots = res.roots() if roots is None else roots
    out = []
    for kind, items in (("assets", mod.assets), ("data", mod.data)):
        for item in items:
            if not _asset_there(f"{kind}/{item}", roots):
                out.append(f"{kind}/{item}")
    return out


def core_finding(want_full: bool, full_sha: str | None, game_sha: str | None, fetching: bool, game_running: bool) -> str | None:
    """The key of what is wrong with the core in the game, None = fine.
    want_full: a licence or the dev tier; full_sha: the checked full core on this PC; game_sha: the DLL in the game."""
    if game_sha is None:
        return "ready_core_none_game" if game_running else "ready_core_none"
    if not want_full:
        return None
    if full_sha is None:
        return "ready_core_fetching" if not game_running else "ready_core_base_game"
    if game_sha != full_sha:
        return "ready_core_base_game" if game_running else "ready_core_installing"
    return "ready_core_fetching" if fetching and not game_running else None


def state_of(items: list) -> str:
    levels = {i["level"] for i in items}
    return "wait" if "wait" in levels else "restart" if "restart" in levels else "missing" if "missing" in levels else "ok"


def tail(path, max_bytes: int = CORE_TAIL_BYTES, lines: int = LOG_LINES) -> list[str]:
    """The last lines of a log, without reading all of it."""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - max_bytes))
            raw = f.read()
    except OSError:
        return []
    text = raw.decode("utf-8", "replace").splitlines()
    return text[-lines:] if size <= max_bytes else text[1:][-lines:]


class ReadyMixin:
    def _ready_sha(self, path: Path) -> str | None:
        """A DLL's hash, read again only when the file changed."""
        try:
            st = path.stat()
        except OSError:
            return None
        cache = self.__dict__.setdefault("_ready_sha_cache", {})
        key, val = cache.get(str(path), (None, None))
        sig = (st.st_mtime_ns, st.st_size)
        if key != sig:
            try:
                val = hashlib.sha256(path.read_bytes()).hexdigest()
            except OSError:
                return val
            cache[str(path)] = (sig, val)
        return val

    def _ready_core_items(self, game_running: bool) -> list:
        if not getattr(self, "CORE_OWNER", None):       # the dev app from source keeps its own core
            return []
        from . import core_fetch
        from .autostart import PROBE_REL, find_ats_dir
        from .core_names import CORE_DLL
        ats = find_ats_dir()
        if ats is None:
            return []
        want_full = bool(self._full_core_token()) if hasattr(self, "_full_core_token") else False
        full = core_fetch.installed(self.data_dir) if want_full and core_fetch.is_full(self.data_dir) else None
        key = core_finding(want_full, self._ready_sha(full) if full else None,
                           self._ready_sha(Path(ats) / PROBE_REL / CORE_DLL),
                           bool(getattr(self, "_core_fetching", False)), game_running)
        return [{"id": key, "level": "wait", "text": self.t(key)}] if key else []

    def _ready_addon_items(self) -> list:
        from . import modules
        items = []
        on = set(getattr(self, "ADDONS_ON", ()) or ())
        roots = res.roots()
        for mod in modules.MODULES:
            if mod.id not in on:
                continue
            gone = missing_files(mod, roots)
            if gone:
                items.append({"id": f"files:{mod.id}", "level": "missing",
                              "text": self.t("ready_addon_files", a=mod.name or mod.id, n=len(gone), f=", ".join(gone[:3]))})
        for aid, parts, key in CONTENT:
            if aid in on and not has_content(Path(self.data_dir).joinpath(*parts)):
                items.append({"id": key, "level": "missing", "text": self.t(key)})
        return items

    def ready_items(self, game_running: bool) -> list:
        items = self._ready_core_items(game_running) + self._ready_addon_items()
        if getattr(self, "_addons_pending", False):
            items.append({"id": "ready_addons_restart", "level": "restart", "text": self.t("ready_addons_restart")})
        return items

    def _ready_tick(self):
        self.root.after(TICK_MS, self._ready_tick)
        from . import updater
        game = bool(updater.ats_running())
        try:
            items = self.ready_items(game)
        except Exception as e:  # noqa: BLE001 - the check never stops the app; it says so
            items = [{"id": "ready_failed", "level": "missing", "text": f"{type(e).__name__}: {e}"}]
        self._ready = {"state": state_of(items), "game": game, "items": items, "at": time.time()}
        ids = {i["id"] for i in items}
        seen = self.__dict__.setdefault("_ready_seen", set())
        for i in items:
            if i["id"] not in seen:
                self._log(f"Ready check: {i['level']} - {i['text']}")
                if game and hasattr(self, "_toast"):         # the game is on: he may not be looking at the app
                    self._toast(i["text"], "road", "warn", self.t("ready_title_game"), "warn")
        for gone in seen - ids:
            self._log(f"Ready check: solved - {gone}")
        self._ready_seen = ids

    def _ready_core_log(self) -> list:
        """The core's own log, while the log panel is open."""
        try:
            from .autostart import find_probe_dir
            pdir = find_probe_dir(remembered=self.settings.get("probe_dir"))
            return tail(Path(pdir) / "logs" / "TruckerLifeCore.log") if pdir else []
        except Exception:  # noqa: BLE001 - no core folder: an empty panel
            return []

    def ready_state(self) -> dict:
        """The snapshot's block: the findings, and the logs only while the panel is open."""
        out = dict(getattr(self, "_ready", None) or {"state": "ok", "game": False, "items": []})
        if getattr(self, "_log_panel_on", False):
            out["log"] = list(getattr(self, "_log_lines", []))[-LOG_LINES:]
            out["core_log"] = self._ready_core_log()
        return out
