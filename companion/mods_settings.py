"""0.74.23.18: every mod's settings in one place (the maintainer 2026-10-29: "each DLL comes with its own menu and its own key
combination - I want everything in one place"; option 3: in the app every setting, in the game the keys + the
switches used most).

The mods' own settings files, read as they are, edited one value at a time (comments, order, line endings kept; a
setting the file does not have is never added; the file before our first change kept once next to it, ".tl-backup"):

  Zeemods        ZeemodsAudioFramework.xml    <!-- notes --> before a setting      read at the game's start
  Snowymoon      snowymoon.io_lighting_*.cfg  key=value, no notes                  its own menu (End) saves it too
  MODGuard       moddir.txt                   INI, notes above                     re-read while the game runs

Their DLLs are never read or changed. The Keys table: every key combination each of them listens to, with the ones
two of them share marked."""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from . import zaf_cfg

BACKUP = ".tl-backup"
_SEC = re.compile(r"^\s*\[([^\]]+)\]")
_KV = re.compile(r"^(\s*)([A-Za-z0-9_.]+)(\s*=\s*)([^;\r\n]*?)(\s*(;.*)?)(\r?\n)?$")
_BOOL_NOTE = re.compile(r"\b[01]\s*=", re.I)


def _kind(value: str, note: str) -> str:
    v = value.strip().lower()
    if v in ("yes", "no"):
        return "yesno"
    if v in ("0", "1") and _BOOL_NOTE.search(note or ""):
        return "bool"
    if re.fullmatch(r"0x[0-9a-f]+", v):
        return "text"
    if re.fullmatch(r"-?\d+(\.\d+)?", v):
        return "num"
    return "text"


def parse_ini(text: str) -> list:
    """[{sec, key, value, note, kind}] in file order. A note is the ';' text after the value, else the ';' lines right
    above the key (a blank line or a section starts a new note)."""
    out, sec, pending = [], "", []
    for line in text.splitlines():
        s = line.strip()
        if not s:
            pending = []
            continue
        m = _SEC.match(line)
        if m:
            sec, pending = m.group(1).strip(), []
            continue
        if s.startswith(";") or s.startswith("#"):
            pending.append(s.lstrip(";#").strip())
            continue
        kv = _KV.match(line)
        if not kv:
            pending = []
            continue
        inline = (kv.group(6) or "").lstrip(";").strip()
        note = inline or " ".join(pending)
        value = kv.group(4).strip()
        out.append({"sec": sec, "key": kv.group(2), "value": value, "note": note, "kind": _kind(value, note)})
        pending = []
    return out


def set_ini(text: str, sec: str, key: str, value: str) -> tuple[str, bool]:
    """The value of an existing key in [sec] ("" = before any section) replaced; everything else kept."""
    lines = text.splitlines(keepends=True)
    cur = ""
    for i, line in enumerate(lines):
        m = _SEC.match(line)
        if m:
            cur = m.group(1).strip()
            continue
        if cur.lower() != sec.lower():
            continue
        kv = _KV.match(line)
        if kv and kv.group(2).lower() == key.lower():
            if kv.group(4).strip() == str(value):
                return text, False
            lines[i] = kv.group(1) + kv.group(2) + kv.group(3) + str(value) + (kv.group(5) or "") + (kv.group(7) or "")
            return "".join(lines), True
    return text, False


_XML_TOKEN = re.compile(r'<!--(.*?)-->|<(\w+)\s+(Value|Key)="([^"]*)"\s*/>', re.S)


def parse_xml(text: str) -> list:
    """The Zeemods file: its <Settings> (Value) and <Hotkeys> (Key), each with the comment right before it (a
    comment is one token, so an example inside it is never taken for a setting)."""
    out = []
    for block in ("Settings", "Hotkeys"):
        a, b = text.find(f"<{block}>"), text.find(f"</{block}>")
        if not 0 <= a < b:
            continue
        note = ""
        for m in _XML_TOKEN.finditer(text, a, b):
            if m.group(1) is not None:
                c = re.sub(r"\s+", " ", m.group(1)).strip()
                note = c if c and not c.lower().startswith("this is an experimental") else note
                continue
            name, attr, value = m.group(2), m.group(3), m.group(4)
            kind = "key" if attr == "Key" else _kind(value, note)
            out.append({"sec": block, "key": name, "value": value, "note": note if attr == "Value" else "", "kind": kind})
            note = ""
    return out


def set_xml(text: str, sec: str, key: str, value: str) -> tuple[str, bool]:
    if sec == "Settings":
        new, changed = zaf_cfg.plan(text, {key: value})
        return new, bool(changed)
    a, b = text.find("<Hotkeys>"), text.find("</Hotkeys>")
    if not 0 <= a < b:
        return text, False
    pat = re.compile(r'(<' + re.escape(key) + r'\s+Key=")([^"]*)(")')
    part = text[a:b]
    m = pat.search(part)
    if not m or m.group(2) == value:
        return text, False
    return text[:a] + part[:m.start(2)] + value + part[m.end(2):] + text[b:], True


# -- where each file is -------------------------------------------------------------------------------------------
def sources(plugins: Path | None) -> list:
    """[{id, name, path, fmt, when}] for the files that are there."""
    if not plugins:
        return []
    p = Path(plugins)
    out = []

    def add(mid, name, path, fmt, when):
        if path is not None and Path(path).is_file():
            out.append({"id": mid, "name": name, "path": Path(path), "fmt": fmt, "when": when})

    add("zaf", "Zeemods Audio Framework", zaf_cfg.find(p), "xml", "start")
    snowy = sorted(p.parent.glob("snowymoon.io_lighting_*.cfg"))
    add("snowy", "Snowymoon", snowy[-1] if snowy else None, "ini", "menu")
    add("mg", "MODGuard", p / "moddir.txt", "ini", "live")
    return out


def read(src: dict) -> list:
    try:
        text = src["path"].read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return parse_xml(text) if src["fmt"] == "xml" else parse_ini(text)


def write(src: dict, sec: str, key: str, value: str) -> bool:
    path = src["path"]
    raw = path.read_bytes()
    text = raw.decode("utf-8", errors="replace")
    new, changed = (set_xml if src["fmt"] == "xml" else set_ini)(text, sec, key, str(value))
    if changed:
        backup = path.with_name(path.name + BACKUP)
        if not backup.exists():
            backup.write_bytes(raw)
        path.write_bytes(new.encode("utf-8"))
    return changed


def restore(src: dict) -> bool:
    backup = src["path"].with_name(src["path"].name + BACKUP)
    if not backup.is_file():
        return False
    shutil.copyfile(backup, src["path"])
    backup.unlink()
    return True


# -- the keys of all of them, side by side ------------------------------------------------------------------------
def key_rows(srcs: list) -> list:
    """[{mod, action, combo, text, clash}] - every keyboard combination the mods listen to; clash = the other
    mod(s) on the same combination."""
    from .mods_menu import key_text, zaf_entries
    rows = []
    for s in srcs:
        try:
            text = s["path"].read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        ent = {"zaf": zaf_entries}.get(s["id"])
        for aid, combo in (ent(text) if ent else []):
            rows.append({"mod": s["name"], "action": aid, "combo": _norm(combo), "text": key_text(combo)})
    by = {}
    for r in rows:
        by.setdefault(r["combo"], []).append(r["mod"])
    for r in rows:
        r["clash"] = sorted({m for m in by[r["combo"]] if m != r["mod"]})
    return rows


def _norm(combo: str) -> str:
    """One spelling per combination: modifiers sorted, the key as a virtual-key code."""
    from .hotkey import key_to_vk
    parts = [x for x in (combo or "").lower().split("+") if x]
    mods = sorted(x for x in parts[:-1] if x in ("ctrl", "shift", "alt"))
    vk = key_to_vk(parts[-1]) if parts else None
    return "+".join(mods + [f"0x{vk:02x}" if vk else (parts[-1] if parts else "")])


class ModsSettingsMixin:
    """The Mods settings page (Settings > Mods > All mod settings): the panel's rows and the edits."""

    def _ms_sources(self) -> list:
        plugins = self._mods_plugins() if hasattr(self, "_mods_plugins") else None
        return sources(plugins)

    def modcfg_rows(self) -> dict:
        """The panel (cached; re-read after an edit or every 30 s - the files are small, their menus may save too)."""
        import time
        now = time.monotonic()
        cache = getattr(self, "_ms_cache", None)
        if cache and now - cache[0] < 30:
            return cache[1]
        srcs = self._ms_sources()
        mods = [{"id": s["id"], "name": s["name"], "file": s["path"].name, "when": self.t("ms_when_" + s["when"]),
                 "backup": s["path"].with_name(s["path"].name + BACKUP).is_file(), "rows": read(s)} for s in srcs]
        keys = key_rows(srcs)
        for k in keys:                                    # the action's name as the Mods menu shows it
            name = self.t("mm_" + k["action"])
            k["action"] = name if name != "mm_" + k["action"] else k["action"].split("_", 1)[-1].replace("_", " ")
        data = {"mods": mods, "keys": keys, "t": {k: self.t(k) for k in (
            "ms_keys", "ms_clash", "ms_filter", "ms_restore", "ms_none", "ms_settings_n")}}
        self._ms_cache = (now, data)
        return data

    def _ms_set(self, arg) -> str:
        """arg = JSON [mod id, section, key, value]."""
        import json
        try:
            mid, sec, key, value = json.loads(arg)
        except (TypeError, ValueError):
            return ""
        src = next((s for s in self._ms_sources() if s["id"] == mid), None)
        if src is None:
            return self.feature_status("mods_settings", self.t("ms_none"))
        known = {(r["sec"], r["key"]) for r in read(src)}
        if (sec, key) not in known:
            return ""
        try:
            changed = write(src, sec, key, str(value).strip())
        except OSError as exc:
            return self.feature_status("mods_settings", str(exc))
        self._ms_cache = None
        if changed:
            self._log(f"Mod settings: {src['name']} [{sec}] {key} = {value}")
        return self.feature_status("mods_settings", self.t("ms_saved", m=src["name"], s=key, v=value,
                                                          w=self.t("ms_when_" + src["when"])) if changed else "")

    def _ms_restore(self, mid) -> str:
        src = next((s for s in self._ms_sources() if s["id"] == mid), None)
        if src is None:
            return ""
        ok = restore(src)
        self._ms_cache = None
        if ok:
            self._log(f"Mod settings: {src['name']} - its file put back ({src['path']})")
        return self.feature_status("mods_settings", self.t("ms_restored") if ok else self.t("ms_no_backup"))
