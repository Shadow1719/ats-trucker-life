"""2026-11-10 (refactor): the core's main source as the tests read it - probe_plugin.cpp with the blocks cut out of it
into headers (each marked "cut out of probe_plugin.cpp") put back at their #include, so a test that looks for a line
of the core still finds it wherever the line now lives. Tests only; the app never imports this."""
from __future__ import annotations

import re
from pathlib import Path

CORE = Path(__file__).resolve().parents[1] / "tools" / "spf-probe"
MARK = "cut out of probe_plugin.cpp"


def core_source(name: str = "probe_plugin.cpp") -> str:
    text = (CORE / name).read_text(encoding="utf-8")

    def inline(m):
        h = CORE / m.group(1)
        if h.is_file():
            body = h.read_text(encoding="utf-8")
            if MARK in body[:400]:
                return body
        return m.group(0)
    return re.sub(r'^#include "([\w.]+\.hpp)"[^\n]*$', inline, text, flags=re.M)
