"""0.77.0 (the maintainer 2026-11-06: "the latest app must work on 1.61 and 1.62 - it sees which game version you have and adapts;
at most some functions are not there, with a notice that x and y are not compatible with your game version"). The core
says in every snapshot which ATS build it runs on and what is off there (compat); this tells the player once per build."""
from __future__ import annotations

# what the core can switch off on a game build it has no data for, in the player's words
FEATURES = {
    "walk_ground": "walking on foot: the ground and the walls (you walk on a flat level instead)",
}


def message(compat: dict | None) -> str | None:
    """The notice for a core's compat, or None when everything works on this game build."""
    if not isinstance(compat, dict):
        return None
    off = [FEATURES.get(str(x), str(x)) for x in (compat.get("off") or [])]
    if not off:
        return None
    build = str(compat.get("build") or "?")
    head = (f"ATS {build}" if compat.get("known") else "Your ATS version") + " - not available on it yet: "
    return head + "; ".join(off) + ". Everything else works."


def tick(app) -> None:
    """Each poll: a new build / a new list of what is off -> one toast and one log line."""
    from . import probe_dashboard
    with probe_dashboard.lock:
        cp = probe_dashboard.state.get("compat")
    msg = message(cp)
    key = (str((cp or {}).get("build")), tuple((cp or {}).get("off") or ())) if msg else None
    if key == getattr(app, "_compat_seen", None):
        return
    app._compat_seen = key
    if msg:
        app._log("Game version: " + msg)
        if hasattr(app, "_toast"):
            app._toast(msg, "road", "warn", "Game version", "warn")
