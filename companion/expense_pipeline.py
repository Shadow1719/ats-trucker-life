"""0.74.26 (docs/MODULAR_BASE.md): the expense side of a Core session, moved out of spf_session.py - the evidence
runtime (TriggerRuntime), the derived triggers (sleep / time skip / refuel), the IF/THEN/ELSE rules and the pending
intents they add to the ExpenseStore. Part of Real Economy: spf_session loads it by name, so a build without this
module reads the game the same way and simply has no rules.

Pipeline per probe line (called by SpfSession)::

    telemetry -> TriggerRuntime (existing evidence rules)
    event     -> DerivedTriggerDetector.on_event, TriggerRuntime, RuleSet
    state     -> DerivedTriggerDetector.on_state -> RuleSet -> ExpenseStore (pending intents)
"""
from __future__ import annotations

from typing import Any, Callable, Mapping

from .derived_triggers import DerivedTriggerDetector
from .expense_rules import GAMEPLAY_TRIGGERS, RuleOutcome, RuleSet
from .expense_store import ExpenseStore
from .trigger_actions import TriggerActionDispatcher
from .trigger_runtime import TriggerEvidence, TriggerRuntime


class ExpensePipeline:
    def __init__(self, session, *, rules: RuleSet | None = None, store: ExpenseStore | None = None,
                 detector: DerivedTriggerDetector | None = None, runtime_config: Mapping[str, Any] | None = None,
                 on_trigger: Callable[[TriggerEvidence], None] | None = None,
                 on_rule: Callable[[RuleOutcome], None] | None = None):
        self.session = session
        self.rules = rules
        self.store = store
        self.detector = detector or DerivedTriggerDetector()
        self.dispatcher = TriggerActionDispatcher()
        self._external_on_trigger = on_trigger
        self._external_on_rule = on_rule
        # 2026-11-10 (the maintainer: "si banii la fel. tot atunci trebuie sa platesti"): while this says True (the nozzle in hand,
        # foot_fuel_ui) a refuel the telemetry sees is held - the pauses in F made several, each charged at once - and
        # runs once, its litres summed, when the nozzle goes back (release_refuel)
        self.hold_refuel: Callable[[], bool] | None = None
        self._held_refuel = None
        self.runtime = TriggerRuntime(
            on_trigger=self._on_trigger,
            on_action=self._on_action,
            config={
                "fuel_field": "truck.fuel.amount",
                "game_time_field": "game.time",
                **dict(runtime_config or {}),
            },
        )

    # -- callbacks from the existing runtime ------------------------------

    def _on_action(self, request, state):
        result = self.dispatcher.dispatch(request.action, request.evidence, state)
        return {"status": result.status, "detail": result.detail, "transaction_id": result.transaction_id}

    def _on_trigger(self, evidence: TriggerEvidence) -> None:
        from .spf_session import _utc_now
        s = self.session
        s.counts["runtime_triggers"] += 1
        s._write("triggers", {
            "ts": _utc_now(), "trigger_id": evidence.trigger_id, "source": evidence.source,
            "predicate": evidence.predicate, "action": evidence.action,
            "capability": evidence.capability, "evidence": evidence.evidence,
            "outcome": evidence.outcome,
        })
        if self._external_on_trigger:
            self._external_on_trigger(evidence)

    def run_rules(self, trigger: str, event: Mapping[str, Any] | None,
                  extra: Mapping[str, Any] | None, evidence: Mapping[str, Any] | None) -> None:
        from .spf_session import _utc_now
        s = self.session
        if not self.rules:
            return
        extra = dict(extra or {})
        now, last_meal = s.state.get("game.time"), s.state.get("meal.last_time")
        # a negative interval means an older save was loaded: treat it as "long ago"
        since_meal = (now - last_meal) if isinstance(now, (int, float)) and isinstance(last_meal, (int, float)) else -1
        extra["meal.minutes_since"] = since_meal if since_meal >= 0 else 10 ** 9
        for key, value in list(s.state.items()):
            if key.startswith("last.") and isinstance(now, (int, float)) and isinstance(value, (int, float)):
                extra["since." + key[5:]] = now - value if now >= value else 10 ** 9
        for rule in getattr(self.rules, "rules", []):
            extra.setdefault("since." + rule.rule_id, 10 ** 9)
        ctx = self.rules.build_context(s.state, event, extra)
        for outcome in self.rules.evaluate(trigger, ctx):
            s.counts["rule_evaluations"] += 1
            added = []
            for tx in outcome.transactions:
                if self.store is not None and self.store.add(tx, {
                    "rule": outcome.rule_id, "trigger": trigger,
                    "session": str(s.session_dir) if s.session_dir else None,
                }):
                    added.append(tx.transaction_id)
                    s.new_intents.append(tx.transaction_id)
                    if getattr(tx.category, "value", tx.category) == "food" and isinstance(now, (int, float)):
                        s.state["meal.last_time"] = now
                    if isinstance(now, (int, float)):
                        s.state["last." + outcome.rule_id] = now
            s.counts["intents_added"] += len(added)
            if added:
                s._save_memory()
            record = outcome.as_dict()
            record.update({"ts": _utc_now(), "added_to_store": added, "trigger_evidence": dict(evidence or {})})
            s._write("rules", record)
            if self._external_on_rule:
                self._external_on_rule(outcome)

    # -- what SpfSession hands over ---------------------------------------

    def ingest_telemetry(self, telemetry) -> None:
        self.runtime.ingest_telemetry(telemetry)

    def on_event(self, event_type: str, event) -> None:
        self.detector.on_event(event_type)
        if event_type in GAMEPLAY_TRIGGERS:
            self.runtime.ingest_event(event)
            self.run_rules(event_type, event, None, None)

    def on_state(self, before, after) -> None:
        from .spf_session import _utc_now
        s = self.session
        for derived in self.detector.on_state(before, after):
            if derived.name == "refuel" and self.hold_refuel is not None and self.hold_refuel():
                held = self._held_refuel
                litres = float((derived.extra or {}).get("refuel.liters") or 0)
                if held is not None:
                    litres += float((held.extra or {}).get("refuel.liters") or 0)
                self._held_refuel = type(derived)("refuel", {**dict(derived.extra or {}), "refuel.liters": litres},
                                                  dict(derived.evidence or {}))
                continue
            self._derived(derived)

    def release_refuel(self) -> bool:
        """The nozzle went back: the held refuel (if any) counts and its rules run now. Takes the session's lock."""
        held, self._held_refuel = self._held_refuel, None
        if held is None:
            return False
        with self.session._lock:  # noqa: SLF001
            self._derived(held)
        return True

    def _derived(self, derived) -> None:
        from .spf_session import _utc_now
        s = self.session
        s.counts[f"derived_{derived.name}"] += 1
        s.last_events[f"derived_{derived.name}"] = dict(derived.extra or {})   # 0.48: e.g. refuel.liters
        s._write("events", {"ts": _utc_now(), "derived": derived.name,
                            "evidence": derived.evidence, "state": dict(s.state)})
        self.run_rules(derived.name, None, derived.extra, derived.evidence)

    def summary(self) -> dict:
        return {"trigger_capabilities": dict(self.runtime.capability),
                "evidence_ledger_transactions": len(self.dispatcher.ledger.transactions)}

    def close(self, session_dir) -> None:
        if session_dir:
            # Evidence-only ledger from the existing dispatcher (fines etc.).
            # These are never charged; see apply_expenses for what is.
            from .ui_util import atomic_write_json
            atomic_write_json(session_dir / "evidence_ledger.json", list(self.dispatcher.ledger.export()))
