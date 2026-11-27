"""Durable store of expenses the companion intends to charge.

The live listener adds charge intents here; ``apply_expenses.py`` later turns
pending intents into one save-actuator transaction ("batch"). The store never
touches the ATS save itself.

File layout (JSON, written atomically)::

    {
      "schema": 1,
      "transactions": {
        "<tx id>": {"category": "motel", "amount_cents": 8900, "game_time": 1234,
                    "reason": "...", "status": "pending" | "applied",
                    "batch": null | "<batch id>", "added_utc": "...", "source": {...}}
      },
      "batches": {
        "<batch id>": {"status": "applying" | "committed",
                       "transaction_ids": [...], "amount_cents": 12345,
                       "amount_dollars": 123, "save": "...", "created_utc": "...",
                       "result": {...}}
      }
    }

Transaction ids are the deterministic ids produced by ``expense_rules``, so
adding the same intent twice is a no-op.
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from .expense_engine import ExpenseTransaction

STORE_SCHEMA = 1


class ExpenseStoreError(RuntimeError):
    pass


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


from .ui_util import atomic_write_json  # noqa: E402,F401 - 0.74.26: moved to ui_util (Base saves with it too)


class ExpenseStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.RLock()
        self._data = self._load()

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"schema": STORE_SCHEMA, "transactions": {}, "batches": {}}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ExpenseStoreError(f"Cannot read expense store {self.path}: {exc}") from exc
        if not isinstance(data, dict) or data.get("schema") != STORE_SCHEMA:
            raise ExpenseStoreError(f"Unsupported expense store format in {self.path}")
        if not isinstance(data.get("transactions"), dict) or not isinstance(data.get("batches"), dict):
            raise ExpenseStoreError(f"Corrupt expense store {self.path}")
        return data

    def _save(self) -> None:
        atomic_write_json(self.path, self._data)

    # -- intents ----------------------------------------------------------

    def add(self, tx: ExpenseTransaction, source: Mapping[str, Any] | None = None) -> bool:
        """Record a charge intent. Returns False if the id already exists."""
        with self._lock:
            if tx.transaction_id in self._data["transactions"]:
                return False
            self._data["transactions"][tx.transaction_id] = {
                "category": tx.category.value,
                "amount_cents": tx.amount_cents,
                "game_time": tx.game_time,
                "reason": tx.reason,
                "status": "pending",
                "batch": None,
                "added_utc": _utc_now(),
                "source": dict(source or {}),
            }
            self._save()
            return True

    def transactions(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            return json.loads(json.dumps(self._data["transactions"]))

    def pending(self) -> list[tuple[str, dict[str, Any]]]:
        with self._lock:
            items = [
                (tx_id, dict(tx)) for tx_id, tx in self._data["transactions"].items()
                if tx.get("status") == "pending" and tx.get("batch") is None
            ]
        return sorted(items, key=lambda kv: (kv[1].get("game_time", 0), kv[0]))

    # -- live charging ----------------------------------------------------

    def mark_live_sending(self, tx_id: str, *, expected: int, dollars: int) -> None:
        with self._lock:
            tx = self._data["transactions"][tx_id]
            if tx.get("status") != "pending" or tx.get("batch") is not None:
                raise ExpenseStoreError(f"Transaction {tx_id} is not pending.")
            tx.update(status="live_sending", live={"expected": expected, "dollars": dollars, "sent_utc": _utc_now()})
            self._save()

    def revert_live_sending(self, tx_id: str) -> None:
        with self._lock:
            tx = self._data["transactions"][tx_id]
            if tx.get("status") == "live_sending":
                tx["status"] = "pending"
                tx.pop("live", None)
                self._save()

    def mark_live_applied(self, tx_id: str, result: Mapping[str, Any]) -> None:
        with self._lock:
            tx = self._data["transactions"][tx_id]
            tx.update(status="applied", batch="live", applied_utc=_utc_now(), live_result=dict(result))
            self._save()

    def mark_missed(self, tx_id: str, reason: str) -> None:
        """Dropped on purpose (could not be charged in time, or discarded): never charged later."""
        with self._lock:
            tx = self._data["transactions"][tx_id]
            if tx.get("status") == "pending" and tx.get("batch") is None:
                tx.update(status="missed", missed_reason=reason, missed_utc=_utc_now())
                self._save()

    def cover_loyalty(self, tx_id: str, cents: int, note: str) -> bool:
        """0.48: a loyalty card pays part or all of a pending charge before it is charged. Fully covered ->
        status "loyalty" (never charged); partly -> the amount drops and the covered part is kept for the record."""
        with self._lock:
            tx = self._data["transactions"].get(tx_id)
            if not tx or tx.get("status") != "pending" or tx.get("batch") is not None or cents <= 0:
                return False
            tx["loyalty_cents"] = int(tx.get("loyalty_cents", 0)) + int(cents)
            tx["loyalty_note"] = note
            if cents >= tx["amount_cents"]:
                tx.update(status="loyalty", loyalty_utc=_utc_now())
            else:
                tx["amount_cents"] = int(tx["amount_cents"]) - int(cents)
            self._save()
            return True

    def uncertain_live(self) -> list[str]:
        """Expenses sent to the probe whose result never arrived (check manually)."""
        with self._lock:
            return [k for k, v in self._data["transactions"].items() if v.get("status") == "live_sending"]

    # -- batches ----------------------------------------------------------

    def open_batch(self) -> tuple[str, dict[str, Any]] | None:
        """A batch that was started but never confirmed committed."""
        with self._lock:
            for batch_id, batch in self._data["batches"].items():
                if batch.get("status") == "applying":
                    return batch_id, dict(batch)
        return None

    def begin_batch(self, batch_id: str, tx_ids: list[str], amount_cents: int,
                    amount_dollars: int, save: str) -> None:
        with self._lock:
            if self.open_batch() is not None:
                raise ExpenseStoreError("Another batch is still open; finish it first.")
            if batch_id in self._data["batches"]:
                raise ExpenseStoreError(f"Batch {batch_id} already exists.")
            for tx_id in tx_ids:
                tx = self._data["transactions"].get(tx_id)
                if tx is None or tx.get("status") != "pending" or tx.get("batch") is not None:
                    raise ExpenseStoreError(f"Transaction {tx_id} is not pending.")
            for tx_id in tx_ids:
                self._data["transactions"][tx_id]["batch"] = batch_id
            self._data["batches"][batch_id] = {
                "status": "applying",
                "transaction_ids": list(tx_ids),
                "amount_cents": amount_cents,
                "amount_dollars": amount_dollars,
                "save": save,
                "created_utc": _utc_now(),
                "result": None,
            }
            self._save()

    def commit_batch(self, batch_id: str, result: Mapping[str, Any]) -> None:
        with self._lock:
            batch = self._data["batches"].get(batch_id)
            if batch is None or batch.get("status") != "applying":
                raise ExpenseStoreError(f"Batch {batch_id} is not open.")
            for tx_id in batch["transaction_ids"]:
                tx = self._data["transactions"][tx_id]
                tx["status"] = "applied"
                tx["applied_utc"] = _utc_now()
            batch["status"] = "committed"
            batch["committed_utc"] = _utc_now()
            batch["result"] = dict(result)
            self._save()
