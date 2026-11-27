"""0.74.26: reading / changing one key in a game definition file's text (SII), for every generator - moved out of
economy_mod.py (which still exports them) so the generators that Base has (physics_mod) do not need Real Economy."""
from __future__ import annotations

import re


def fmt(v) -> str:
    if isinstance(v, tuple):
        return "(" + ", ".join(fmt(x) for x in v) + ")"
    if isinstance(v, float):
        return f"{v:.6f}".rstrip("0").rstrip(".") if v != int(v) else f"{int(v)}.0"
    return str(v)


def set_key(text: str, key: str, value, unit: str | None = None) -> tuple[str, int]:
    """Replace `key: <old>` (keeping the comment) - inside unit `unit` when given."""
    pat = re.compile(rf"^(\s*{re.escape(key)}\s*:\s*)([^#\n]*?)(\s*(#.*)?)$", re.M)
    if unit:
        m = re.search(rf"^\s*\w+\s*:\s*{re.escape(unit)}\s*\{{", text, re.M)
        if not m:
            return text, 0
        end = text.find("}", m.end())
        body, n = pat.subn(lambda mm: mm.group(1) + fmt(value) + mm.group(3), text[m.end():end], count=1)
        return text[:m.end()] + body + text[end:], n
    return pat.subn(lambda mm: mm.group(1) + fmt(value) + mm.group(3), text, count=1)


def get_key(text: str, key: str) -> str | None:
    m = re.search(rf"^\s*{re.escape(key)}\s*:\s*([^#\n]*)", text, re.M)
    return m.group(1).strip() if m else None
