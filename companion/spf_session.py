"""One live (or replayed) Trucker Life Core session.

Pipeline per probe line::

    raw JSON -> spf_adapter -> the state (what the game says, for every module)
                            -> expense_pipeline (Real Economy, when the module is there): TriggerRuntime,
                               DerivedTriggerDetector, RuleSet (IF/THEN/ELSE) -> ExpenseStore (pending intents)

Everything is recorded under the session directory so a session can be
replayed offline with ``replay_file``. Capability boundary: this module never
opens an ATS save and never sends game input. Charging happens later, only
through ``apply_expenses.apply_pending``.
"""
from __future__ import annotations

import importlib
import json
import threading
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from .spf_adapter import adapt
from .ui_util import atomic_write_json

SESSION_SCHEMA = 1


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _dumps(value: Any) -> bytes:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False, default=str).encode("utf-8") + b"\n"


SCREEN_HOOK = None          # 0.74.25.32: screen_ui's handler for the in-game page's mouse (called on the socket thread)


class SpfSession:
    def __init__(
        self,
        *,
        rules=None,
        store=None,
        session_dir: Path | None = None,
        detector=None,
        runtime_config: Mapping[str, Any] | None = None,
        on_trigger: Callable | None = None,
        on_rule: Callable | None = None,
        memory_path: Path | None = None,
    ):
        # last purchase times (last.<rule>, meal.last_time) survive an app restart
        self.memory_path = Path(memory_path) if memory_path else None
        self.state: dict[str, Any] = {}
        self.state.update(self._load_memory())
        self.counts: Counter[str] = Counter()
        self.event_counts: Counter[str] = Counter()
        self.last_events: dict[str, dict] = {}   # event type -> its latest event
        self.warnings: Counter[str] = Counter()
        self.new_intents: list[str] = []
        self._lock = threading.RLock()
        self._closed = False
        # 0.74.26 (docs/MODULAR_BASE.md): the expense side (Real Economy) - loaded by name; without the module the
        # session only reads the game
        try:
            pipe = importlib.import_module(".expense_pipeline", __package__ or "companion")
        except ImportError:
            pipe = None
        self.pipeline = pipe.ExpensePipeline(self, rules=rules, store=store, detector=detector,
                                             runtime_config=runtime_config, on_trigger=on_trigger,
                                             on_rule=on_rule) if pipe else None

        self.session_dir = Path(session_dir) if session_dir else None
        self._files: dict[str, Any] = {}
        if self.session_dir:
            self.session_dir.mkdir(parents=True, exist_ok=False)
            for name in ("raw", "events", "triggers", "rules"):
                self._files[name] = (self.session_dir / f"{name}.ndjson").open("ab", buffering=0)
            meta = {
                "schema": SESSION_SCHEMA,
                "started_utc": _utc_now(),
                "source": "spf_probe",
                "save_access": False,
                "input_enabled": False,
                "rules_file": rules.source if rules else None,
                "rules_sha256": rules.digest if rules else None,
                "expense_store": str(store.path) if store else None,
            }
            (self.session_dir / "session.json").write_bytes(_dumps(meta))

    # -- the expense side, when it is there ----------------------------------

    @property
    def rules(self):
        return self.pipeline.rules if self.pipeline else None

    @rules.setter
    def rules(self, value):
        if self.pipeline:
            self.pipeline.rules = value

    @property
    def store(self):
        return self.pipeline.store if self.pipeline else None

    @property
    def runtime(self):
        return self.pipeline.runtime if self.pipeline else None

    @property
    def detector(self):
        return self.pipeline.detector if self.pipeline else None

    @property
    def dispatcher(self):
        return self.pipeline.dispatcher if self.pipeline else None

    # -- purchase memory --------------------------------------------------

    _MEMORY_KEYS = ("last.", "meal.last_time")

    def _load_memory(self) -> dict:
        if self.memory_path is None or not self.memory_path.is_file():
            return {}
        try:
            data = json.loads(self.memory_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {k: v for k, v in data.items()
                if k.startswith(self._MEMORY_KEYS) and isinstance(v, (int, float)) and not isinstance(v, bool)}

    def _save_memory(self) -> None:
        if self.memory_path is None:
            return
        data = {k: v for k, v in self.state.items() if k.startswith(self._MEMORY_KEYS)}
        try:
            tmp = self.memory_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
            tmp.replace(self.memory_path)
        except OSError:
            pass

    # -- plumbing ---------------------------------------------------------

    def _write(self, name: str, record: Mapping[str, Any]) -> None:
        handle = self._files.get(name)
        if handle is not None:
            handle.write(_dumps(record))

    def _run_rules(self, trigger, event, extra, evidence) -> None:
        if self.pipeline:
            self.pipeline.run_rules(trigger, event, extra, evidence)

    # -- public API -------------------------------------------------------

    def handle_line(self, line: bytes | str) -> None:
        text = line.decode("utf-8", errors="replace") if isinstance(line, bytes) else line
        text = text.strip()
        if not text:
            return
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            with self._lock:
                self.warnings[f"bad_json: {exc.msg}"] += 1
                self._write("raw", {"ts": _utc_now(), "bad_json": text[:500]})
            return
        self.handle_payload(payload)

    def handle_payload(self, payload: Any) -> None:
        with self._lock:
            if self._closed:
                return
            self.counts["messages"] += 1
            self._write("raw", {"ts": _utc_now(), "payload": payload})
            try:
                adapted = adapt(payload)
            except TypeError as exc:
                self.warnings[str(exc)] += 1
                return
            for w in adapted.warnings:
                self.warnings[w] += 1
            self.counts[f"probe_schema_{adapted.schema}"] += 1

            before = dict(self.state)
            for key, value in adapted.telemetry.items():
                if value is None:
                    self.state.pop(key, None)
                else:
                    self.state[key] = value
            if self.pipeline:
                self.pipeline.ingest_telemetry(adapted.telemetry)

            if adapted.event is not None:
                event_type = str(adapted.event.get("_"))
                self.event_counts[event_type] += 1
                self.last_events[event_type] = dict(adapted.event)
                if event_type == "spf.screen_input" and SCREEN_HOOK is not None:   # 0.74.25.32: the mouse, at once
                    try:
                        SCREEN_HOOK(adapted.event)
                    except Exception:  # noqa: BLE001 - the page's mouse never breaks the session
                        pass
                self._write("events", {"ts": _utc_now(), "event": adapted.event, "state": dict(self.state)})
                if self.pipeline:
                    self.pipeline.on_event(event_type, adapted.event)

            if self.pipeline:
                self.pipeline.on_state(before, self.state)

    def run_trigger(self, trigger: str, extra: Mapping[str, Any] | None = None,
                    evidence: Mapping[str, Any] | None = None) -> None:
        """A trigger raised by the app itself (e.g. "inspection")."""
        with self._lock:
            self.counts[f"app_{trigger}"] += 1
            self._run_rules(trigger, None, extra, evidence)

    def summary(self) -> dict[str, Any]:
        with self._lock:
            out = {
                "counts": dict(self.counts),
                "events": dict(self.event_counts),
                "warnings": dict(self.warnings),
                "new_intents": list(self.new_intents),
            }
            if self.pipeline:
                out.update(self.pipeline.summary())
            return out

    def close(self) -> dict[str, Any]:
        with self._lock:
            if self._closed:
                return self.summary()
            self._closed = True
            summary = self.summary()
            summary["ended_utc"] = _utc_now()
            for handle in self._files.values():
                handle.close()
            if self.session_dir:
                if self.pipeline:
                    self.pipeline.close(self.session_dir)
                atomic_write_json(self.session_dir / "summary.json", summary)
            return summary


SESSIONS_KEEP = 30              # 0.74.25.36: the newest recordings always kept...
SESSIONS_DAYS = 14              # ...and any younger than this; older ones are deleted (they piled up at every start)


def prune_sessions(root: Path, keep: int = SESSIONS_KEEP, days: int = SESSIONS_DAYS, now: float | None = None) -> int:
    """Delete old raw recordings (spf-* folders): beyond the `keep` newest AND older than `days`. Returns how many."""
    import shutil
    import time
    root = Path(root)
    if not root.is_dir():
        return 0
    dirs = sorted((p for p in root.iterdir() if p.is_dir() and p.name.startswith("spf-")), key=lambda p: p.name,
                  reverse=True)
    limit = (time.time() if now is None else now) - days * 86400
    gone = 0
    for p in dirs[keep:]:
        try:
            if p.stat().st_mtime < limit:
                shutil.rmtree(p)
                gone += 1
        except OSError:
            continue
    return gone


def new_session_dir(root: Path) -> Path:
    prune_sessions(root)
    base = Path(root) / ("spf-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    candidate, n = base, 1
    while candidate.exists():
        n += 1
        candidate = Path(f"{base}-{n}")
    return candidate


def replay_file(path: Path, session: SpfSession) -> dict[str, Any]:
    """Replay a recorded raw.ndjson (or a plain probe capture) through a session."""
    with Path(path).open("rb") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                session.handle_line(line)
                continue
            if isinstance(record, dict) and "payload" in record and "ts" in record:
                session.handle_payload(record["payload"])
            elif isinstance(record, dict) and "bad_json" in record:
                continue
            else:
                session.handle_payload(record)
    return session.close()
