"""Live TruckTel -> deterministic trigger runtime.

Consumes TruckTel flat delta telemetry and gameplay-event websocket records.
It reconstructs latest state and emits observation/action proposals. It never
writes saves, sends game input, or mutates ATS.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from math import sqrt
from time import monotonic
from typing import Any, Callable, Mapping

from .trigger_engine import ActionRequest, RuleContext, evaluate

def _merge_flat_delta(state: dict[str, Any], delta: Mapping[str, Any]):
    for key, value in delta.items():
        if value is None: state.pop(str(key), None)
        else: state[str(key)] = value
    return state

def _speed_mps(state: Mapping[str, Any]) -> float | None:
    value = state.get("truck.local.velocity.linear")
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        try: return sqrt(sum(float(v) ** 2 for v in value[:3]))
        except (TypeError, ValueError): return None
    # SPF / SCS scalar channel (m/s, signed when reversing).
    scalar = state.get("truck.speed")
    if isinstance(scalar, (int, float)) and not isinstance(scalar, bool):
        return abs(float(scalar))
    return None

@dataclass(frozen=True)
class TriggerEvidence:
    trigger_id: str
    source: str
    predicate: str
    result: bool
    action: str | None
    capability: str
    evidence: dict[str, Any]
    outcome: dict[str, Any] | None = None

@dataclass
class TriggerRuntime:
    on_trigger: Callable[[TriggerEvidence], None] | None = None
    on_action: Callable[[ActionRequest, Mapping[str, Any]], Mapping[str, Any] | None] | None = None
    config: dict[str, Any] = field(default_factory=dict)
    state: dict[str, Any] = field(default_factory=dict)
    previous_state: dict[str, Any] | None = None
    capability: dict[str, str] = field(default_factory=lambda: {
        "record_fine": "PROVEN",
        "record_job_delivery": "PROVEN",
        "confirm_refuel_payment": "EXPERIMENTAL",
        "classify_time_skip": "PROVEN",
        "reset_session_state": "PROVEN",
    })
    _last_refuel_at: float = 0.0
    _pending_refuel: dict[str, Any] | None = None

    def _emit(self, request: ActionRequest, *, source: str, predicate: str):
        outcome = None
        if self.on_action:
            outcome = dict(self.on_action(request, self.state) or {})
        evidence = TriggerEvidence(
            trigger_id=request.rule_id,
            source=source,
            predicate=predicate,
            result=True,
            action=request.action,
            capability=self.capability.get(request.action, "UNAVAILABLE"),
            evidence=dict(request.evidence),
            outcome=outcome,
        )
        if self.on_trigger:
            self.on_trigger(evidence)

    def _evaluate(self, *, source: str, event=None):
        requests = evaluate(
            RuleContext(self.previous_state, self.state, event, self.config),
            include_refuel=False,
        )
        for request in requests:
            self._emit(request, source=source, predicate=request.reason)
        return requests

    def ingest_telemetry(self, delta: Mapping[str, Any]):
        if not isinstance(delta, Mapping): return ()
        before = dict(self.state)
        self.previous_state = before if before else None
        _merge_flat_delta(self.state, delta)

        fuel_before = before.get("truck.fuel.amount")
        fuel_after = self.state.get("truck.fuel.amount")
        gain = None
        if isinstance(fuel_before, (int, float)) and isinstance(fuel_after, (int, float)):
            gain = float(fuel_after) - float(fuel_before)

        speed = _speed_mps(self.state)
        truck_id = self.state.get("truck.id")
        min_gain = float(self.config.get("refuel_min_gain_l", 5.0))
        max_speed = float(self.config.get("refuel_max_speed_mps", 0.75))
        cooldown = float(self.config.get("refuel_cooldown_s", 5.0))

        requests = list(self._evaluate(source="telemetry.delta"))
        if gain is not None and gain >= min_gain and truck_id not in (None, ""):
            stable = speed is None or speed <= max_speed
            allowed = stable and (monotonic() - self._last_refuel_at >= cooldown)
            if allowed:
                request = ActionRequest(
                    "confirm_refuel_payment", "fuel.increase.live_candidate",
                    f"truck.fuel.amount increased by {gain:g} L while truck is stationary/unknown-speed",
                    {
                        "fuel_field": "truck.fuel.amount",
                        "fuel_before_l": fuel_before,
                        "fuel_after_l": fuel_after,
                        "gain_l": gain,
                        "truck_id": truck_id,
                        "speed_mps": speed,
                        "speed_gate": max_speed,
                    },
                    True,
                )
                self._last_refuel_at = monotonic()
                self._pending_refuel = dict(request.evidence)
                self._emit(request, source="telemetry.delta", predicate="fuel increase + stable truck context")
                requests.append(request)

        # Legacy companion implementations used engine re-enable after a
        # fuel rise as an end-of-refuel marker. Keep this explicitly
        # experimental: it is not a native TruckTel gameplay event and never
        # creates a money transaction.
        engine_before = before.get("truck.engine.enabled")
        engine_after = self.state.get("truck.engine.enabled")
        if self._pending_refuel and engine_before is False and engine_after is True:
            boundary = ActionRequest(
                "confirm_refuel_payment",
                "fuel.payment_boundary.experimental",
                "engine re-enabled after a stationary fuel increase",
                {
                    **self._pending_refuel,
                    "boundary": "truck.engine.enabled false->true",
                    "boundary_status": "EXPERIMENTAL",
                },
                True,
            )
            self._pending_refuel = None
            self._emit(boundary, source="telemetry.delta", predicate="experimental refuel payment boundary")
            requests.append(boundary)

        return tuple(requests)

    def ingest_event(self, event: Mapping[str, Any]):
        if not isinstance(event, Mapping): return ()
        return self._evaluate(source="gameplay.event", event=event)

    def snapshot(self):
        return {"state": dict(self.state), "capabilities": dict(self.capability)}
