"""Local, non-ATS-mutating trigger action dispatcher."""
from __future__ import annotations
from dataclasses import dataclass
from typing import Any, Mapping

from .expense_engine import ExpenseCategory, ExpenseEngine, ExpenseLedger, ExpenseTransaction, GameSnapshot, Point, SleepCapability, make_transaction_id


@dataclass(frozen=True)
class DispatchResult:
    status: str
    detail: str
    transaction_id: str | None = None


class TriggerActionDispatcher:
    """Executes only local companion actions.

    No method here changes the ATS save, ATS balance, or game input.
    """

    def __init__(self, expense_engine: ExpenseEngine | None = None):
        self.ledger = expense_engine.ledger if expense_engine else ExpenseLedger()
        self.expense_engine = expense_engine

    def _snapshot(self, state: Mapping[str, Any]) -> GameSnapshot | None:
        game_time = state.get("game.time")
        placement = state.get("truck.world.placement")
        if not isinstance(game_time, (int, float)):
            return None
        if not isinstance(placement, (list, tuple)) or len(placement) < 3:
            return None
        try:
            return GameSnapshot(
                game_time=int(game_time),
                position=Point(float(placement[0]), float(placement[2])),
                sleep_capability=SleepCapability.UNKNOWN,
            )
        except (TypeError, ValueError):
            return None

    def dispatch(self, action: str, evidence: Mapping[str, Any], state: Mapping[str, Any]) -> DispatchResult:
        if action == "record_fine":
            amount = evidence.get("fine.amount")
            offence = evidence.get("fine.offence", "generic")
            snapshot = self._snapshot(state)
            if not isinstance(amount, (int, float)):
                return DispatchResult("NOT_RECORDED", "fine.amount missing from authoritative event")
            if snapshot is None:
                return DispatchResult("NOT_RECORDED", "game.time/position unavailable for deterministic ledger id")

            transaction_id = make_transaction_id(
                ExpenseCategory.FINES,
                snapshot.game_time,
                None,
                f"{offence}:{int(amount)}",
            )
            transaction = ExpenseTransaction(
                transaction_id=transaction_id,
                category=ExpenseCategory.FINES,
                amount_cents=int(amount),
                game_time=snapshot.game_time,
                reason=f"ATS fine: {offence}",
            )
            if not self.ledger.commit(transaction):
                return DispatchResult("DUPLICATE_OR_REJECTED", "fine transaction already exists", transaction_id)
            return DispatchResult("RECORDED", "fine committed to local ledger", transaction_id)

        if action == "record_job_delivery":
            return DispatchResult("OBSERVED", "job.delivered evidence captured; no expense created")

        if action == "confirm_refuel_payment":
            return DispatchResult("PENDING_CONFIRMATION", "fuel increase is only a refuel/payment candidate")

        return DispatchResult("UNHANDLED", f"no dispatcher for action {action!r}")
