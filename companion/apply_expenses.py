"""Apply pending companion expenses to an ATS save.

This is the only place where the live pipeline reaches the save file, and it
does so exclusively through ``save_editor_v2.actuator.charge_money`` - the one
write path with a transaction journal, backup, atomic replace, staleness check
and post-write verification.

Flow:

1. Refuse while ATS is running (the game keeps money in memory and would
   overwrite the edit on its next save). On Windows this is checked with
   ``tasklist``; if the check itself fails we refuse. Elsewhere the caller must
   pass ``assume_game_closed=True`` explicitly.
2. If a previous batch is still open (crash, locked file, ...), finish that
   exact batch first - same id, same amount - before starting a new one.
3. Otherwise sum all pending intents into one batch whose id is a hash of the
   included transaction ids, record the batch in the store, then charge.
4. On success mark every included intent ``applied``.

Money in the save is whole dollars; the ledger is cents. A batch charges
``round_half_up(sum_cents / 100)`` dollars. A batch that would round to $0
is not started (the intents stay pending until more accumulate).
"""
from __future__ import annotations

import hashlib
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .expense_store import ExpenseStore
from .save_editor_functional.parser import Document, SaveEditorError
from .save_editor_v2 import actuator

GAME_PROCESSES = ("amtrucks.exe", "eurotrucks2.exe")


class ApplyError(RuntimeError):
    pass


@dataclass(frozen=True)
class ApplyResult:
    status: str  # nothing_pending | below_one_dollar | dry_run | charged | confirmed_from_journal
    batch_id: str | None
    amount_dollars: int
    amount_cents: int
    transaction_ids: tuple[str, ...]
    money_before: int | None
    money_after: int | None
    detail: str
    actuator: dict[str, Any] | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": True,
            "status": self.status,
            "batch_id": self.batch_id,
            "amount_dollars": self.amount_dollars,
            "amount_cents": self.amount_cents,
            "transaction_ids": list(self.transaction_ids),
            "money_before": self.money_before,
            "money_after": self.money_after,
            "detail": self.detail,
            "actuator": self.actuator,
        }


def running_game_processes() -> list[str]:
    """Names of running ATS/ETS2 processes. Raises if the check cannot run."""
    if os.name != "nt":
        raise ApplyError("Process check is only implemented on Windows.")
    try:
        proc = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True, text=True, errors="replace", timeout=15,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ApplyError(f"Cannot list running processes: {exc}") from exc
    if proc.returncode != 0:
        raise ApplyError(f"tasklist failed with exit code {proc.returncode}")
    running = []
    for line in proc.stdout.splitlines():
        name = line.split(",", 1)[0].strip().strip('"').lower()
        if name in GAME_PROCESSES:
            running.append(name)
    return running


def ensure_game_closed(assume_game_closed: bool) -> None:
    if assume_game_closed:
        return
    running = running_game_processes()
    if running:
        raise ApplyError(
            f"ATS/ETS2 is running ({', '.join(sorted(set(running)))}). Close the game completely, "
            "then apply. The game keeps money in memory and would overwrite the change."
        )


def _dollars_half_up(cents: int) -> int:
    return (cents + 50) // 100


def batch_id_for(tx_ids: list[str]) -> str:
    digest = hashlib.sha256("\n".join(sorted(tx_ids)).encode("utf-8")).hexdigest()
    return "ade-" + digest[:24]


def read_money(save: Path) -> int:
    """bank.money_account from a plaintext or ScsC(plaintext) game.sii."""
    try:
        plain, _ = actuator._open_save(save.read_bytes())  # noqa: SLF001
    except SaveEditorError as exc:
        raise ApplyError(
            f"{exc} Set  uset g_save_format \"2\"  in config.cfg, load the profile, "
            "save again, and use that save."
        ) from exc
    _, field = Document.parse(plain.decode("utf-8")).money_account()
    return int(field.value)


def inspect_save(save: Path) -> tuple[int, list[str]]:
    """(money_account, active job references) from one decode + parse of game.sii."""
    try:
        plain, _ = actuator._open_save(save.read_bytes())  # noqa: SLF001
    except SaveEditorError as exc:
        raise ApplyError(
            f"{exc} Set  uset g_save_format \"2\"  in config.cfg, load the profile, "
            "save again, and use that save."
        ) from exc
    doc = Document.parse(plain.decode("utf-8"))
    _, field = doc.money_account()
    return int(field.value), actuator.active_jobs(doc)


def _actuator_status(save: Path, batch_id: str) -> str | None:
    try:
        ledger = actuator._load_ledger(save)  # noqa: SLF001 - same package family, read-only use
    except SaveEditorError:
        return None
    tx = ledger.get("transactions", {}).get(batch_id)
    return tx.get("status") if isinstance(tx, dict) else None


def apply_pending(store: ExpenseStore, save: Path, *, dry_run: bool = False,
                  assume_game_closed: bool = False, write_format: str = "plaintext",
                  drop_check_hash: bool = True) -> ApplyResult:
    save = Path(save)
    if not save.is_file():
        raise ApplyError(f"Save not found: {save}")
    if save.name.lower() != "game.sii":
        raise ApplyError("Point --save at a save slot's game.sii (never profile.sii or info.sii).")

    open_batch = store.open_batch()
    if open_batch is not None:
        batch_id, batch = open_batch
        if Path(batch["save"]).resolve() != save.resolve():
            raise ApplyError(
                f"Batch {batch_id} is still open for another save ({batch['save']}). "
                "Run apply against that save first."
            )
        tx_ids = tuple(batch["transaction_ids"])
        amount_dollars = int(batch["amount_dollars"])
        amount_cents = int(batch["amount_cents"])
        resuming = True
    else:
        pending = store.pending()
        if not pending:
            money = read_money(save)
            return ApplyResult("nothing_pending", None, 0, 0, (), money, money, "No pending expenses.")
        tx_ids = tuple(tx_id for tx_id, _ in pending)
        amount_cents = sum(int(tx["amount_cents"]) for _, tx in pending)
        amount_dollars = _dollars_half_up(amount_cents)
        batch_id = batch_id_for(list(tx_ids))
        resuming = False
        if amount_dollars <= 0:
            money = read_money(save)
            return ApplyResult("below_one_dollar", None, 0, amount_cents, tx_ids, money, money,
                               "Pending total rounds to $0; left pending.")

    money_before, busy = inspect_save(save)
    if busy:
        raise ApplyError(
            "The save has an active delivery (" + ", ".join(busy) + "). Loading an edited save "
            "cancels it. Finish or cancel the job, make a new save, and apply to that one."
        )

    if dry_run:
        after = money_before - amount_dollars
        return ApplyResult("dry_run", batch_id, amount_dollars, amount_cents, tx_ids, money_before,
                           after if after >= 0 else None,
                           ("resume open batch" if resuming else "new batch") +
                           ("" if after >= 0 else "; INSUFFICIENT MONEY - apply would refuse"))

    ensure_game_closed(assume_game_closed)

    if resuming and _actuator_status(save, batch_id) == "committed":
        store.commit_batch(batch_id, {"status": "confirmed_from_actuator_journal"})
        return ApplyResult("confirmed_from_journal", batch_id, amount_dollars, amount_cents, tx_ids,
                           money_before, money_before,
                           "The actuator journal already shows this batch committed; store updated.")

    if not resuming:
        store.begin_batch(batch_id, list(tx_ids), amount_cents, amount_dollars, str(save))

    try:
        result = actuator.charge_money(save, amount_dollars, batch_id, write_format=write_format,
                                       drop_check_hash=drop_check_hash, require_no_active_job=True)
    except SaveEditorError as exc:
        raise ApplyError(
            f"Charge failed; batch {batch_id} stays open and will be retried as-is: {exc}"
        ) from exc

    store.commit_batch(batch_id, result)

    # Load-menu money (info.sii). game.sii is the source of truth and is already
    # committed; a failure here is reported, never rolled back.
    info = save.with_name("info.sii")
    if result.get("status") == "charged" and info.is_file():
        try:
            from .save_slot_tools import update_info
            result["info_sii"] = update_info(info, money=int(result["new_money"]),
                                             write_format=write_format)
        except (SaveEditorError, OSError) as exc:
            result["info_sii"] = {"error": f"{type(exc).__name__}: {exc}"}

    return ApplyResult(
        "charged", batch_id, amount_dollars, amount_cents, tx_ids,
        result.get("old_money", money_before), result.get("new_money", result.get("money")),
        "Charged and verified by the save actuator." if result.get("status") == "charged"
        else f"Actuator reported {result.get('status')}.",
        result,
    )
