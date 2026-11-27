"""Live charging: turn pending expenses into CHARGE commands for the probe.

One expense at a time. Before a command is sent the expense is marked
"live_sending" in the store, so if the app dies between the probe's write and
its acknowledgement the expense is never re-sent automatically (it would be
charged twice after a game restart). Within one game run the probe ignores a
repeated id, so resending the same id while waiting is safe.

0.55.13: an expense the bank cannot cover (charge-later rules) waits until the money rises above what it was at
the refusal; before that it is not sent at all (with negative money the same charge went out 2,909 times, 1/s).
"""
from __future__ import annotations

import time
from typing import Callable

RETRY_SECONDS = 10.0
GRACE_SECONDS = 15.0   # a delivery can be the event that links the bank: give its own expense time
FINAL_FAILURES = {"insufficient", "bad_amount", "write_failed", "verify_failed", "read_failed"}


class LiveCharger:
    def __init__(self, store, send: Callable[[str], bool], clock=time.monotonic,
                 charge_later: Callable[[str], bool] = lambda rule_id: False):
        self.store, self.send, self.clock, self.charge_later = store, send, clock, charge_later
        self.inflight: dict | None = None
        self.last_message = ""
        self.first_seen: dict[str, float] = {}
        self.missed: list[tuple[str, dict, str]] = []
        self.blocked: dict[str, int] = {}     # tx id -> money when the bank could not cover it (retry above it)
        self.broke_told = False               # "not enough money" said once until a charge goes through

    @staticmethod
    def rule_of(tx_id: str) -> str:
        parts = tx_id.split(":")
        return parts[3] if len(parts) > 3 else ""

    def _miss(self, tx_id: str, tx: dict, reason: str) -> None:
        self.store.mark_missed(tx_id, reason)
        self.missed.append((tx_id, tx, reason))
        self.last_message = f"Missed: {tx.get('reason', tx_id).split(' (')[0]} ${tx['amount_cents'] / 100:.2f} ({reason})"

    def _wait_for_money(self, tx_id: str, money) -> None:
        self.blocked[tx_id] = int(money)
        if not self.broke_told:
            self.broke_told = True
            self.last_message = "Not enough money for the next expense - it waits until the money rises."

    @staticmethod
    def dollars(cents: int) -> int:
        return (int(cents) + 50) // 100

    def command(self, tx_id: str, dollars: int, expected: int) -> str:
        return f"CHARGE {tx_id} {dollars} {expected}"

    def tick(self, enabled: bool, bank_status: str | None, money: int | None) -> None:
        """Call about once per second with the latest probe state."""
        if self.inflight:
            if self.clock() - self.inflight["sent_at"] >= RETRY_SECONDS:
                if self.send(self.inflight["cmd"]):          # same id: the probe dedupes
                    self.inflight["sent_at"] = self.clock()
            return
        now = self.clock()
        pending = list(self.store.pending())
        for tx_id, _ in pending:
            self.first_seen.setdefault(tx_id, now)
        if not enabled or bank_status != "confirmed" or not isinstance(money, int):
            why = "live charging off" if not enabled else "bank not linked"
            for tx_id, tx in pending:
                if now - self.first_seen[tx_id] >= GRACE_SECONDS and not self.charge_later(self.rule_of(tx_id)):
                    self._miss(tx_id, tx, why)
            return
        for tx_id in [t for t, m in self.blocked.items() if money > m]:
            del self.blocked[tx_id]                          # the money rose: try it again
        for tx_id, tx in pending:
            amount = self.dollars(tx["amount_cents"])
            if amount <= 0 or tx_id in self.blocked:
                continue
            if money < amount and self.charge_later(self.rule_of(tx_id)):
                self._wait_for_money(tx_id, money)           # cannot cover it: do not even ask the probe
                continue
            cmd = self.command(tx_id, amount, money)
            self.store.mark_live_sending(tx_id, expected=money, dollars=amount)
            self.inflight = {"tx": tx_id, "cmd": cmd, "sent_at": self.clock(), "dollars": amount}
            if not self.send(cmd):
                self.store.revert_live_sending(tx_id)
                self.inflight = None
            return

    def on_result(self, result: dict) -> None:
        tx_id = result.get("id")
        if not self.inflight or tx_id != self.inflight["tx"]:
            return
        reason = result.get("reason")
        if result.get("ok"):
            self.broke_told = False                          # paid again: a new shortage is told again
            self.store.mark_live_applied(tx_id, result)
            self.last_message = f"Charged live: ${self.inflight['dollars']} ({result.get('before')} → {result.get('after')})"
        elif reason in FINAL_FAILURES:
            self.store.revert_live_sending(tx_id)
            tx = self.store.transactions().get(tx_id, {})
            if not self.charge_later(self.rule_of(tx_id)):
                self._miss(tx_id, tx, "not enough money" if reason == "insufficient" else reason)
            elif reason == "insufficient":
                before = result.get("before")
                self._wait_for_money(tx_id, before if isinstance(before, int) else self.inflight["cmd"].split()[-1])
            else:
                self.blocked[tx_id] = int(self.inflight["cmd"].split()[-1])   # a failed write: not again at once
                self.last_message = f"Live charge failed: {reason}"
        else:  # money_changed / not_confirmed: retry on a later tick with fresh numbers
            self.store.revert_live_sending(tx_id)
        self.inflight = None
