"""0.73.60: a small shared status file so other ATS tools can see which parts Trucker Life runs -
and switch their own copy off - without anyone opening their code. Neutral folder, one file per tool:

    %LOCALAPPDATA%\\ATS-Interop\\trucker_life.json        (ours, rewritten every 5 s while the app runs)
    %LOCALAPPDATA%\\ATS-Interop\\<other tool>.json        (theirs, same shape; read only)

Shape (schema "ats-interop/1"; unknown fields are ignored, so it can grow):
    {"schema": "ats-interop/1", "tool": "trucker_life", "name": "ATS Trucker Life", "version": "0.73.60",
     "running": true, "updated": "2026-10-23T21:04:05Z", "heartbeat_s": 5,
     "owns": {"needs": true, "sleep": true, "food_stock": true, "cab_camera": false, "pretrip": true},
     "events": [{"id": 12, "t": "2026-10-23T21:03:58Z", "kind": "drink"}, ...]}     (the last 20, ids only grow)

"owns" = this tool does that part now (true) or leaves it (false). A file whose "updated" is older than 3 heartbeats,
or "running": false, counts as not running. Writing is the app's own state only; nothing of the game is touched."""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = "ats-interop/1"
TOOL = "trucker_life"
HEARTBEAT_S = 5
ACT_EVENT = {"act_water": "drink", "act_coffee": "coffee", "act_snack": "snack", "act_meal": "meal", "act_food": "meal",
             "act_soda": "soda", "act_stretch": "stretch"}
EVENT_KINDS = ("drink", "coffee", "snack", "meal", "soda", "stretch", "sleep_start", "sleep_end")


def folder() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    return (Path(base) if base else Path.home()) / "ATS-Interop"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write(state: dict, where: Path | None = None) -> Path:
    """Atomic write of our file (temp + replace)."""
    d = where or folder()
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{TOOL}.json"
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)
    return f


def others(where: Path | None = None, now: float | None = None) -> dict:
    """{tool: its state} for every other tool's file that is running and fresh."""
    d = where or folder()
    now = time.time() if now is None else now
    out = {}
    try:
        files = list(d.glob("*.json"))
    except OSError:
        return out
    for f in files:
        if f.stem == TOOL:
            continue
        try:
            st = json.loads(f.read_text(encoding="utf-8"))
            if st.get("schema") != SCHEMA or st.get("running") is False:
                continue
            upd = datetime.strptime(str(st.get("updated")), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
            beat = float(st.get("heartbeat_s") or HEARTBEAT_S)
            if now - upd > 3 * max(1.0, beat):
                continue
        except (OSError, ValueError, TypeError, AttributeError):
            continue
        out[str(st.get("tool") or f.stem)] = st
    return out


class InteropMixin:
    # OSS-11: the Framework runs these without naming them (host._addon_steps)
    POLL_STEPS = (("interop", "_interop_tick", "after_web"),)          # %LOCALAPPDATA%\ATS-Interop\trucker_life.json
    STOP_STEPS = (("_interop_tick", {"running": False}),)

    def _interop_event(self, kind: str):
        """Something the driver just did (from our needs), for the other tools (e.g. to play their animation)."""
        if kind not in EVENT_KINDS:
            return
        ev = getattr(self, "_interop_events", None)
        if ev is None:
            ev = self._interop_events = []
        self._interop_next = getattr(self, "_interop_next", 0) + 1
        ev.append({"id": self._interop_next, "t": _now(), "kind": kind})
        del ev[:-20]

    def _interop_actions(self, actions):
        """Our needs' sound cues -> events (act_water -> drink ...)."""
        for a in dict.fromkeys(actions or ()):
            kind = ACT_EVENT.get(a)
            if kind:
                self._interop_event(kind)

    def _interop_state(self, running: bool = True) -> dict:
        s = self.settings
        nd = getattr(self, "needs", None)
        duty = getattr(self, "duty", None)
        from . import ade
        return {"schema": SCHEMA, "tool": TOOL, "name": "ATS Trucker Life", "version": ade.VERSION, "running": running,
                "updated": _now(), "heartbeat_s": HEARTBEAT_S,
                "owns": {"needs": bool(nd is not None and nd.config.enabled),
                         "sleep": bool(duty is not None and duty.config.enabled and duty.config.sleep_enabled),
                         "food_stock": s.get("supplies") is not False,
                         "cab_camera": False,                    # 2026-11-10: our old cab camera is gone (MotionCab)
                         "pretrip": bool(duty is not None and duty.config.enabled and duty.config.pretrip_enabled)},
                "events": list(getattr(self, "_interop_events", []) or [])}

    def _interop_tick(self, running: bool = True):
        """From the 1 s poll: our file every few seconds (and once with running=false on exit)."""
        if self.settings.get("interop_on") is False:
            return
        now = time.monotonic()
        if running and now - getattr(self, "_interop_at", -99.0) < HEARTBEAT_S:
            return
        self._interop_at = now
        try:
            write(self._interop_state(running))
        except OSError as e:
            if not getattr(self, "_interop_err", False):
                self._interop_err = True
                self._log(f"Interop file: {e}")
