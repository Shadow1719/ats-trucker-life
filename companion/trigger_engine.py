"""Deterministic telemetry -> action trigger engine.

Rules are fail-closed. ActionRequest is a proposal only; this module never
changes ATS state, sends input, or edits saves.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Mapping

@dataclass(frozen=True)
class ActionRequest:
    action: str
    rule_id: str
    reason: str
    evidence: dict[str, Any]
    requires_confirmation: bool = False

@dataclass(frozen=True)
class RuleContext:
    before: Mapping[str, Any] | None
    after: Mapping[str, Any] | None
    event: Mapping[str, Any] | None = None
    config: Mapping[str, Any] = field(default_factory=dict)

def changed(ctx: RuleContext, key: str):
    if not ctx.before or not ctx.after or key not in ctx.before or key not in ctx.after:
        return None
    return ctx.before[key], ctx.after[key]

def _event_type(event: Mapping[str, Any]) -> str | None:
    for key in ("_", "event", "event.id", "event_id", "type"):
        value = event.get(key)
        if value not in (None, ""):
            return str(value)
    return None

def rule_refuel_candidate(ctx: RuleContext) -> ActionRequest | None:
    field = str(ctx.config.get("fuel_field", "truck.fuel.amount"))
    pair = changed(ctx, field)
    if not pair:
        return None
    before, after = pair
    if not isinstance(before, (int, float)) or not isinstance(after, (int, float)) or after <= before:
        return None
    min_gain = float(ctx.config.get("refuel_min_gain", 5.0))
    if after - before < min_gain:
        return None
    return ActionRequest(
        "confirm_refuel_payment", "fuel.increase",
        f"{field} increased by {after-before:g}",
        {"fuel_field": field, "fuel_before": before, "fuel_after": after, "gain": after-before},
        True,
    )

def rule_fined(ctx: RuleContext) -> ActionRequest | None:
    if not ctx.event or _event_type(ctx.event) != "player.fined":
        return None
    return ActionRequest("record_fine", "event.player.fined",
                         "ATS declared player.fined event", dict(ctx.event))

def rule_job_delivered(ctx: RuleContext) -> ActionRequest | None:
    if not ctx.event or _event_type(ctx.event) != "job.delivered":
        return None
    return ActionRequest("record_job_delivery", "event.job.delivered",
                         "ATS declared job.delivered event", dict(ctx.event))

def rule_time_skip(ctx: RuleContext) -> ActionRequest | None:
    field = str(ctx.config.get("game_time_field", "game.time"))
    pair = changed(ctx, field)
    if not pair:
        return None
    before, after = pair
    if not isinstance(before, (int, float)) or not isinstance(after, (int, float)):
        return None
    jump = after - before
    threshold = float(ctx.config.get("time_skip_min_jump", 120))
    if jump < threshold:
        return None
    return ActionRequest("classify_time_skip", "time.jump",
                         f"{field} jumped {jump:g} minutes",
                         {"field": field, "before": before, "after": after, "jump": jump})

def rule_world_reload(ctx: RuleContext) -> ActionRequest | None:
    field = str(ctx.config.get("game_time_field", "game.time"))
    pair = changed(ctx, field)
    if not pair:
        return None
    before, after = pair
    if isinstance(before, (int, float)) and isinstance(after, (int, float)) and after < before:
        return ActionRequest("reset_session_state", "game_time.rollback",
                             f"{field} moved backwards",
                             {"field": field, "before": before, "after": after})

def evaluate(ctx: RuleContext, *, include_refuel: bool = True) -> tuple[ActionRequest, ...]:
    rules = [rule_fined, rule_job_delivered]
    if include_refuel:
        rules.append(rule_refuel_candidate)
    rules.extend((rule_time_skip, rule_world_reload))
    out = []
    for rule in rules:
        request = rule(ctx)
        if request:
            out.append(request)
    return tuple(out)
