"""0.74.23.18: the Zeemods Audio Framework's own settings file, ZeemodsAudioFramework.xml next to its DLL in
<ATS>/bin/win_x64/plugins (Settings > Mods > All mod settings, the Mods menu). Only that file is touched, one
`<name Value="..." />` at a time: comments,
order, the hotkeys and the line endings stay as they are; the file before our first change is kept once next to it
(ZeemodsAudioFramework.xml.tl-backup) and put back on request. Its DLL is never read or changed."""
from __future__ import annotations

import re
import shutil
from pathlib import Path

XML = "ZeemodsAudioFramework.xml"
BACKUP = XML + ".tl-backup"
_SETTING = re.compile(r'<(\w+)\s+Value="([^"]*)"\s*/>')
_KEY = re.compile(r'<(\w+)\s+Key="([^"]*)"\s*/>')


def find(plugins: Path | None) -> Path | None:
    if not plugins:
        return None
    p = Path(plugins) / XML
    return p if p.is_file() else None


def _settings_part(text: str) -> tuple[int, int]:
    """Where <Settings> ... </Settings> is (the whole text when the file has no such block)."""
    a, b = text.find("<Settings>"), text.find("</Settings>")
    return (a, b) if 0 <= a < b else (0, len(text))


def _uncommented(text: str, a: int, b: int):
    """The spans of text[a:b] outside <!-- comments --> (the file documents every setting in a comment)."""
    pos = a
    for m in re.finditer(r"<!--.*?-->", text[a:b], re.S):
        yield pos, a + m.start()
        pos = a + m.end()
    yield pos, b


def read(text: str) -> dict:
    """{setting name: value} from its <Settings> block."""
    a, b = _settings_part(text)
    out = {}
    for s, e in _uncommented(text, a, b):
        for m in _SETTING.finditer(text, s, e):
            out[m.group(1)] = m.group(2)
    return out


def hotkeys(text: str) -> dict:
    """{action: key} from its <Hotkeys> block (e.g. change_truck_variant: control+shift+f12)."""
    a, b = text.find("<Hotkeys>"), text.find("</Hotkeys>")
    if not 0 <= a < b:
        return {}
    out = {}
    for s, e in _uncommented(text, a, b):
        for m in _KEY.finditer(text, s, e):
            out[m.group(1)] = m.group(2)
    return out


_VK_NAMES = {"space": 0x20, "tab": 0x09, "return": 0x0D, "escape": 0x1B, "insert": 0x2D, "delete": 0x2E, "home": 0x24,
             "end": 0x23, "page_up": 0x21, "page_down": 0x22, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
             "numpad_multiply": 0x6A, "numpad_add": 0x6B, "numpad_subtract": 0x6D, "numpad_decimal": 0x6E,
             "numpad_divide": 0x6F, "pause": 0x13, "scroll_lock": 0x91, "capslock": 0x14, "numlock": 0x90}
_MODS = {"control": "ctrl", "left_control": "ctrl", "right_control": "ctrl", "shift": "shift", "left_shift": "shift",
         "right_shift": "shift", "alt": "alt", "left_alt": "alt", "right_alt": "alt"}


def combo(key: str):
    """Its key text ("control+shift+f12") -> (frozenset of modifiers, virtual key) or None."""
    mods, vk = set(), None
    for p in (x.strip().lower() for x in (key or "").split("+") if x.strip()):
        if p in _MODS:
            mods.add(_MODS[p])
        elif re.fullmatch(r"f([1-9]|1\d|2[0-4])", p):
            vk = 0x6F + int(p[1:])
        elif re.fullmatch(r"numpad_\d", p):
            vk = 0x60 + int(p[-1])
        elif re.fullmatch(r"[a-z0-9]", p):
            vk = ord(p.upper())
        else:
            vk = _VK_NAMES.get(p, vk)
    return (frozenset(mods), vk) if vk else None


def plan(text: str, values: dict) -> tuple[str, list]:
    """The file with `values` in its <Settings>; a name the file does not have is left out (never added)."""
    a, b = _settings_part(text)
    spans = []
    for s, e in _uncommented(text, a, b):
        for m in _SETTING.finditer(text, s, e):
            if m.group(1) in values and m.group(2) != str(values[m.group(1)]):
                spans.append((m.start(2), m.end(2), str(values[m.group(1)]), m.group(1)))
    for s, e, v, _ in reversed(spans):
        text = text[:s] + v + text[e:]
    return text, [n for *_, n in spans]


def write(xml: Path, values: dict) -> list:
    raw = xml.read_bytes()
    new, changed = plan(raw.decode("utf-8", errors="replace"), values)
    if changed:
        backup = xml.with_name(BACKUP)
        if not backup.exists():
            backup.write_bytes(raw)
        xml.write_bytes(new.encode("utf-8"))
    return changed


def restore(xml: Path) -> bool:
    backup = xml.with_name(BACKUP)
    if not backup.is_file():
        return False
    shutil.copyfile(backup, xml)
    backup.unlink()
    return True
