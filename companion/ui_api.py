"""JSON API behind the local web UI (served by probe_dashboard on 127.0.0.1).

GET  /api/config   token + paths (same-origin only: no CORS headers are sent)
GET  /api/rules    current rules file
POST /api/rules    validate with RuleSet, write atomically, hot-reload the session
GET  /api/pending  pending charge intents + open batch
GET  /api/saves    save slots from info.sii only (name, game time, menu money) - fast
POST /api/apply    {"save": "<game.sii>", "dry_run": bool} -> apply_pending

Every POST must carry the per-run token in ``X-ADE-Token`` and a Host (and
Origin, if sent) of this server. A custom header forces a CORS preflight that
this server never answers, so other web pages cannot trigger an apply.
"""
from __future__ import annotations

import json
import secrets
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from .apply_expenses import ApplyError, apply_pending
from .expense_rules import RuleSet, RuleSetError
from .expense_store import ExpenseStoreError, atomic_write_json
from .save_editor_functional.parser import SaveEditorError
from .save_slot_tools import read_info

MAX_BODY = 1_000_000


class UiApi:
    def __init__(self, *, rules_path: Path, ats_dir: Path, port: int,
                 get_session: Callable[[], Any]):
        self.rules_path = Path(rules_path)
        self.ats_dir = Path(ats_dir)
        self.port = port
        self.get_session = get_session
        self.token = secrets.token_urlsafe(24)
        self._hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    # -- request plumbing ---------------------------------------------------

    def handles(self, path: str) -> bool:
        return path.split("?", 1)[0] in (
            "/api/config", "/api/rules", "/api/pending", "/api/saves", "/api/apply")

    def _check_post(self, headers) -> str | None:
        if headers.get("Host", "") not in self._hosts:
            return "bad host"
        origin = headers.get("Origin")
        if origin and origin not in {f"http://{h}" for h in self._hosts}:
            return "bad origin"
        if not secrets.compare_digest(headers.get("X-ADE-Token", ""), self.token):
            return "bad token"
        return None

    def dispatch(self, method: str, path: str, headers, body: bytes) -> tuple[int, dict]:
        path = path.split("?", 1)[0]
        try:
            if method == "GET":
                if path == "/api/config":
                    return 200, {"token": self.token, "rules_path": str(self.rules_path),
                                 "ats_dir": str(self.ats_dir)}
                if path == "/api/rules":
                    return 200, json.loads(self.rules_path.read_text(encoding="utf-8"))
                if path == "/api/pending":
                    return 200, self._pending()
                if path == "/api/saves":
                    return 200, {"saves": self._saves()}
                return 405, {"error": "method not allowed"}
            if method == "POST":
                problem = self._check_post(headers)
                if problem:
                    return 403, {"error": problem}
                if len(body) > MAX_BODY:
                    return 413, {"error": "request too large"}
                data = json.loads(body.decode("utf-8") or "{}")
                if path == "/api/rules":
                    return 200, self._save_rules(data)
                if path == "/api/apply":
                    return 200, self._apply(data)
                return 405, {"error": "method not allowed"}
            return 405, {"error": "method not allowed"}
        except (RuleSetError, ApplyError, SaveEditorError, ExpenseStoreError,
                ValueError, OSError) as exc:
            return 400, {"error": str(exc), "type": type(exc).__name__}

    # -- in-process calls (desktop window; no HTTP, so no token) ----------------

    def _call(self, fn) -> tuple[int, dict]:
        try:
            return 200, fn()
        except (RuleSetError, ApplyError, SaveEditorError, ExpenseStoreError,
                ValueError, OSError) as exc:
            return 400, {"error": str(exc), "type": type(exc).__name__}

    def save_rules_direct(self, body: bytes) -> tuple[int, dict]:
        return self._call(lambda: self._save_rules(json.loads(body.decode("utf-8"))))

    def apply_direct(self, body: bytes) -> tuple[int, dict]:
        return self._call(lambda: self._apply(json.loads(body.decode("utf-8"))))

    # -- operations -----------------------------------------------------------

    def _store(self):
        session = self.get_session()
        if session is None or session.store is None:
            raise ApplyError("No expense store is active.")
        return session.store

    def _pending(self) -> dict:
        store = self._store()
        pending = store.pending()
        total = sum(int(tx["amount_cents"]) for _, tx in pending)
        return {"count": len(pending), "total_cents": total,
                "total_dollars": (total + 50) // 100, "open_batch": store.open_batch(),
                "items": [{"id": k, **v} for k, v in pending]}

    def _saves(self) -> list[dict]:
        rows = []
        for folder in ("profiles", "steam_profiles"):
            for info in (self.ats_dir / folder).glob("*/save/*/info.sii"):
                game = info.with_name("game.sii")
                if not game.is_file():
                    continue
                try:
                    meta = read_info(info)
                except (OSError, SaveEditorError):
                    meta = {"name": None, "info_money_account": None}
                rows.append({
                    "save": str(game),
                    "slot": info.parent.name,
                    "name": meta.get("name") or f"({info.parent.name})",
                    "menu_money": meta.get("info_money_account"),
                    "modified": datetime.fromtimestamp(game.stat().st_mtime).isoformat(timespec="seconds"),
                    "cloud": folder == "steam_profiles",
                })
        rows.sort(key=lambda r: r["modified"], reverse=True)
        return rows

    def _save_rules(self, data: dict) -> dict:
        rules = data.get("rules")
        if not isinstance(rules, dict):
            raise RuleSetError("body must be {\"rules\": {...}}")
        ruleset = RuleSet.from_mapping(rules, str(self.rules_path))  # validates or raises
        atomic_write_json(self.rules_path, rules)
        session = self.get_session()
        if session is not None:
            session.rules = RuleSet.from_file(self.rules_path)
        return {"ok": True, "rules": [r.rule_id for r in ruleset.rules]}

    def _apply(self, data: dict) -> dict:
        from . import probe_dashboard                 # 0.38: multiplayer kill-switch covers save edits too
        if probe_dashboard.state.get("connected") and probe_dashboard.multiplayer():
            raise ApplyError(f"Multiplayer ({probe_dashboard.multiplayer()}): save changes are off.")
        save = Path(str(data.get("save", "")))
        allowed = {Path(r["save"]).resolve() for r in self._saves()}
        if save.resolve() not in allowed:
            raise ApplyError("Unknown save; pick one from the list.")
        result = apply_pending(self._store(), save, dry_run=bool(data.get("dry_run", True)))
        return result.as_dict()
