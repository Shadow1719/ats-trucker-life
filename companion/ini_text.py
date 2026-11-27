"""Another plugin's INI settings file, edited line by line: comments, order and line endings stay as they are; only the
lines we change move, and a line we add carries our mark (MODGuard's smoke settings, engine_smoke.py)."""
from __future__ import annotations

import re

_SECTION = re.compile(r"^\s*\[([^\]]+)\]")
MARK = "Trucker Life"


def _find(lines, sec, key):
    """(index of the [sec] header, index of the key's line or None)."""
    head, cur = None, None
    pat = re.compile(r"^(\s*" + re.escape(key) + r"\s*=\s*)([^;\r\n]*?)(\s*(;.*)?)(\r?\n)?$", re.IGNORECASE)
    for i, line in enumerate(lines):
        m = _SECTION.match(line)
        if m:
            cur = m.group(1).strip().lower()
            if cur == sec and head is None:
                head = i
            continue
        if cur == sec and pat.match(line):
            return head, i, pat
    return head, None, pat


def ini_get(text: str, sec: str, key: str):
    lines = text.splitlines(keepends=True)
    _head, i, pat = _find(lines, sec, key)
    return None if i is None else pat.match(lines[i]).group(2).strip()


def ini_section_of(text: str, key: str):
    """The section that holds `key` (first match, any section) - for a file whose layout we do not fully know."""
    cur = None
    pat = re.compile(r"^\s*" + re.escape(key) + r"\s*=", re.IGNORECASE)
    for line in text.splitlines():
        m = _SECTION.match(line)
        if m:
            cur = m.group(1).strip().lower()
        elif cur is not None and pat.match(line):
            return cur
    return None


def ini_set(text: str, sec: str, key: str, value, mark: str = MARK) -> str:
    """value None = take the line out (it was not there before us). A missing key goes right under its section; a
    missing section at the end. `mark` labels the lines we add."""
    lines = text.splitlines(keepends=True)
    nl = "\r\n" if "\r\n" in text else "\n"
    head, i, pat = _find(lines, sec, key)
    if i is not None:
        if value is None:
            del lines[i]
            # a section only we added goes too, once it is empty
            if mark in lines[head] and (head + 1 >= len(lines) or _SECTION.match(lines[head + 1])):
                del lines[head]
        else:
            m = pat.match(lines[i])
            lines[i] = m.group(1) + str(value) + (m.group(3) or "") + (m.group(5) or "")
        return "".join(lines)
    if value is None:
        return text
    new = f"{key} = {value}   ; {mark}{nl}"
    if head is None:
        if lines and not lines[-1].endswith(("\n", "\r")):
            lines[-1] += nl
        lines += [f"[{sec}]   ; {mark}{nl}", new]
    else:
        lines.insert(head + 1, new)
    return "".join(lines)
