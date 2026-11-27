"""Declarative IF / THEN / ELSE expense rules.

Rules live in a JSON file (see ``companion/rules.example.json``). Each rule
listens to one or more triggers, tests a condition against the current
context, and produces zero or more *charge intents* from its ``then`` or
``else`` branch.

Design constraints (from the project rules):

- No ``eval``: conditions are a small JSON structure, validated at load time.
- Deterministic: the same trigger at the same ``game.time`` always produces the
  same transaction ids and the same "random" rolls, so replaying a session
  cannot double-book an expense.
- Fail closed: missing ``game.time`` => nothing is charged; a comparison with a
  missing variable is false.
- Not a second economy engine: only companion-owned categories can be
  charged. Fuel, fines, tolls, ferries and trains are paid natively by ATS and
  are refused at load time.
- This module never touches the ATS save. It only returns
  ``ExpenseTransaction`` objects; applying them is ``apply_expenses.py``'s job.

Condition grammar::

    {"all": [cond, ...]}          every sub-condition true (empty list = true)
    {"any": [cond, ...]}          at least one true (empty list = false)
    {"not": cond}
    {"var": "<name>", "<op>": value}
        op in: eq, ne, gt, gte, lt, lte, in (list), exists (bool)

Charge grammar::

    {"charge": {"category": "motel", "amount": 89, "label": "Motel"}}
    {"charge": {"category": "commodities", "min": 8, "max": 20,
                "chance": 0.7, "label": "Snacks"}}

Amounts are dollars in the file and integer cents everywhere else.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from .expense_engine import (
    ExpenseCategory,
    ExpenseTransaction,
    dollars_to_cents,
    make_transaction_id,
)

RULES_SCHEMA = 1

# Categories the companion may charge. Everything ATS already charges natively
# (fuel, fines, tolls, ferry/train tickets) is deliberately absent.
CHARGEABLE_CATEGORIES: frozenset[ExpenseCategory] = frozenset({
    ExpenseCategory.FOOD,
    ExpenseCategory.HOTEL,
    ExpenseCategory.MOTEL,
    ExpenseCategory.SHOWER,
    ExpenseCategory.COMMODITIES,
    ExpenseCategory.MISC,
})

GAMEPLAY_TRIGGERS = frozenset({
    "job.delivered",
    "job.cancelled",
    "player.fined",
    "player.tollgate.paid",
    "player.use.ferry",
    "player.use.train",
})
DERIVED_TRIGGERS = frozenset({"sleep", "time_skip", "refuel", "inspection", "shop"})   # shop: the app (store visit)   # inspection: the app (HOS check)
KNOWN_TRIGGERS = GAMEPLAY_TRIGGERS | DERIVED_TRIGGERS

_COMPARE_OPS = ("eq", "ne", "gt", "gte", "lt", "lte", "in", "exists")
_MAX_AMOUNT_DOLLARS = 1_000_000


class RuleSetError(ValueError):
    """The rules file is invalid. Raised at load time, never mid-session."""


# --------------------------------------------------------------------------
# Model


@dataclass(frozen=True)
class ChargeSpec:
    category: ExpenseCategory
    label: str
    amount_cents: int | None = None
    min_cents: int | None = None
    max_cents: int | None = None
    chance: float = 1.0
    per: str | None = None      # price is per unit: multiplied by this context value (e.g. stock_missing.water)


@dataclass(frozen=True)
class Rule:
    rule_id: str
    triggers: frozenset[str]
    condition: Any
    then: tuple[ChargeSpec, ...]
    otherwise: tuple[ChargeSpec, ...]
    description: str = ""


@dataclass(frozen=True)
class CabConfig:
    default: str = "unknown"
    by_truck_id: Mapping[str, str] = field(default_factory=dict)
    by_name: Mapping[str, str] = field(default_factory=dict)
    by_cabin_key: Mapping[str, str] = field(default_factory=dict)

    def resolve(self, context: Mapping[str, Any]) -> str:
        # 1. the user's choice for the detected cabin, 2. the automatic classification,
        # 3. manual per-truck / per-name mapping, 4. default.
        cabin_key = context.get("truck.cabin_key")
        if isinstance(cabin_key, str) and cabin_key in self.by_cabin_key:
            return self.by_cabin_key[cabin_key]
        auto = context.get("truck.cab_auto")
        if isinstance(auto, str) and auto not in ("", "unknown"):
            return auto
        truck_id = context.get("truck.id")
        if isinstance(truck_id, str) and truck_id in self.by_truck_id:
            return self.by_truck_id[truck_id]
        brand = context.get("truck.brand")
        name = context.get("truck.name")
        if isinstance(brand, str) and isinstance(name, str):
            full = f"{brand} {name}".strip()
            if full in self.by_name:
                return self.by_name[full]
        return self.default


@dataclass(frozen=True)
class RuleOutcome:
    """Audit record for one rule evaluated against one trigger."""

    rule_id: str
    trigger: str
    status: str  # MATCHED_THEN | MATCHED_ELSE | NOT_EVALUATED
    detail: str
    transactions: tuple[ExpenseTransaction, ...] = ()
    skipped: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "trigger": self.trigger,
            "status": self.status,
            "detail": self.detail,
            "transactions": [
                {
                    "transaction_id": t.transaction_id,
                    "category": t.category.value,
                    "amount_cents": t.amount_cents,
                    "game_time": t.game_time,
                    "reason": t.reason,
                }
                for t in self.transactions
            ],
            "skipped": list(self.skipped),
        }


# --------------------------------------------------------------------------
# Loading / validation


def _require(cond: bool, msg: str) -> None:
    if not cond:
        raise RuleSetError(msg)


def _dollars(value: Any, where: str) -> int:
    _require(
        isinstance(value, (int, float)) and not isinstance(value, bool),
        f"{where} must be a number (dollars)",
    )
    _require(0 <= value <= _MAX_AMOUNT_DOLLARS, f"{where} must be within 0..{_MAX_AMOUNT_DOLLARS}")
    return dollars_to_cents(float(value))


def _validate_condition(cond: Any, where: str) -> None:
    if cond is None:
        return
    _require(isinstance(cond, Mapping), f"{where}: condition must be an object")
    keys = set(cond)
    if keys & {"all", "any"}:
        _require(len(keys) == 1, f"{where}: 'all'/'any' must be the only key")
        key = next(iter(keys))
        items = cond[key]
        _require(isinstance(items, list), f"{where}.{key} must be a list")
        for i, sub in enumerate(items):
            _validate_condition(sub, f"{where}.{key}[{i}]")
        return
    if "not" in keys:
        _require(keys == {"not"}, f"{where}: 'not' must be the only key")
        _validate_condition(cond["not"], f"{where}.not")
        return
    _require("var" in keys, f"{where}: leaf condition needs 'var'")
    _require(isinstance(cond["var"], str) and cond["var"], f"{where}.var must be a non-empty string")
    ops = keys - {"var"}
    _require(len(ops) == 1, f"{where}: exactly one operator required, got {sorted(ops)}")
    op = next(iter(ops))
    _require(op in _COMPARE_OPS, f"{where}: unknown operator {op!r} (use one of {', '.join(_COMPARE_OPS)})")
    if op == "in":
        _require(isinstance(cond[op], list), f"{where}.in must be a list")
    if op == "exists":
        _require(isinstance(cond[op], bool), f"{where}.exists must be true/false")
    if op in ("gt", "gte", "lt", "lte"):
        v = cond[op]
        _require(isinstance(v, (int, float)) and not isinstance(v, bool), f"{where}.{op} must be a number")


def _parse_charge(obj: Any, where: str) -> ChargeSpec:
    _require(isinstance(obj, Mapping), f"{where} must be an object")
    _require(set(obj) == {"charge"}, f"{where}: action must be {{\"charge\": {{...}}}}")
    c = obj["charge"]
    _require(isinstance(c, Mapping), f"{where}.charge must be an object")
    allowed = {"category", "amount", "min", "max", "chance", "label", "per"}
    extra = set(c) - allowed
    _require(not extra, f"{where}.charge: unknown keys {sorted(extra)}")

    cat_raw = c.get("category")
    _require(isinstance(cat_raw, str), f"{where}.charge.category is required")
    try:
        category = ExpenseCategory(cat_raw)
    except ValueError:
        raise RuleSetError(f"{where}.charge.category {cat_raw!r} is not a known category") from None
    _require(
        category in CHARGEABLE_CATEGORIES,
        f"{where}.charge.category {cat_raw!r} is paid natively by ATS and cannot be charged by the companion",
    )

    per = c.get("per")
    _require(per is None or (isinstance(per, str) and per.strip()), f"{where}.charge.per must be a variable name")

    label = c.get("label", category.value)
    _require(isinstance(label, str) and label.strip(), f"{where}.charge.label must be a non-empty string")

    chance = c.get("chance", 1.0)
    _require(
        isinstance(chance, (int, float)) and not isinstance(chance, bool) and 0 <= chance <= 1,
        f"{where}.charge.chance must be within 0..1",
    )

    has_fixed = "amount" in c
    has_range = "min" in c or "max" in c
    _require(has_fixed != has_range, f"{where}.charge: use either 'amount' or 'min'+'max'")
    if has_fixed:
        return ChargeSpec(category, label.strip(), amount_cents=_dollars(c["amount"], f"{where}.charge.amount"),
                          chance=float(chance), per=per)
    _require("min" in c and "max" in c, f"{where}.charge: range needs both 'min' and 'max'")
    lo = _dollars(c["min"], f"{where}.charge.min")
    hi = _dollars(c["max"], f"{where}.charge.max")
    _require(lo <= hi, f"{where}.charge: min must be <= max")
    return ChargeSpec(category, label.strip(), min_cents=lo, max_cents=hi, chance=float(chance), per=per)


def _parse_branch(value: Any, where: str) -> tuple[ChargeSpec, ...]:
    if value is None:
        return ()
    items = value if isinstance(value, list) else [value]
    return tuple(_parse_charge(item, f"{where}[{i}]") for i, item in enumerate(items))


class RuleSet:
    def __init__(self, rules: Sequence[Rule], cabs: CabConfig, source: str = "<memory>", digest: str = ""):
        self.rules = tuple(rules)
        self.cabs = cabs
        self.source = source
        self.digest = digest

    # -- construction -----------------------------------------------------

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any], source: str = "<memory>") -> "RuleSet":
        _require(isinstance(data, Mapping), "rules file must be a JSON object")
        _require(data.get("schema") == RULES_SCHEMA, f"rules file schema must be {RULES_SCHEMA}")
        currency = data.get("currency", "USD")
        _require(currency == "USD", "only currency 'USD' (ATS) is supported")

        cabs_raw = data.get("cabs", {})
        _require(isinstance(cabs_raw, Mapping), "'cabs' must be an object")
        by_id = cabs_raw.get("by_truck_id", {})
        by_name = cabs_raw.get("by_name", {})
        _require(isinstance(by_id, Mapping) and all(isinstance(k, str) and isinstance(v, str) for k, v in by_id.items()),
                 "cabs.by_truck_id must map strings to strings")
        _require(isinstance(by_name, Mapping) and all(isinstance(k, str) and isinstance(v, str) for k, v in by_name.items()),
                 "cabs.by_name must map strings to strings")
        by_key = cabs_raw.get("by_cabin_key", {})
        _require(isinstance(by_key, Mapping) and all(isinstance(k, str) and isinstance(v, str) for k, v in by_key.items()),
                 "cabs.by_cabin_key must map strings to strings")
        default_cab = cabs_raw.get("default", "unknown")
        _require(isinstance(default_cab, str), "cabs.default must be a string")
        cabs = CabConfig(default_cab, dict(by_id), dict(by_name), dict(by_key))

        rules_raw = data.get("rules")
        _require(isinstance(rules_raw, list), "'rules' must be a list")
        seen: set[str] = set()
        rules: list[Rule] = []
        for i, r in enumerate(rules_raw):
            where = f"rules[{i}]"
            _require(isinstance(r, Mapping), f"{where} must be an object")
            allowed = {"id", "on", "if", "then", "else", "enabled", "description", "charge_later"}
            extra = set(r) - allowed
            _require(not extra, f"{where}: unknown keys {sorted(extra)}")
            rid = r.get("id")
            _require(isinstance(rid, str) and rid.strip() and ":" not in rid, f"{where}.id must be a non-empty string without ':'")
            _require(rid not in seen, f"{where}: duplicate rule id {rid!r}")
            seen.add(rid)
            enabled = r.get("enabled", True)
            _require(isinstance(enabled, bool), f"{where}.enabled must be true/false")
            on = r.get("on")
            on_list = [on] if isinstance(on, str) else on
            _require(isinstance(on_list, list) and on_list and all(isinstance(t, str) for t in on_list),
                     f"{where}.on must be a trigger name or a list of them")
            unknown = [t for t in on_list if t not in KNOWN_TRIGGERS]
            _require(not unknown, f"{where}.on: unknown trigger(s) {unknown}; known: {sorted(KNOWN_TRIGGERS)}")
            _validate_condition(r.get("if"), f"{where}.if")
            then = _parse_branch(r.get("then"), f"{where}.then")
            otherwise = _parse_branch(r.get("else"), f"{where}.else")
            if not enabled:
                continue
            rules.append(Rule(rid, frozenset(on_list), r.get("if"), then, otherwise, str(r.get("description", ""))))
        digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode("utf-8")).hexdigest()
        return cls(rules, cabs, source, digest)

    @classmethod
    def from_file(cls, path: Path) -> "RuleSet":
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise RuleSetError(f"{path}: invalid JSON: {exc}") from exc
        return cls.from_mapping(data, str(path))

    # -- evaluation -------------------------------------------------------

    def build_context(self, state: Mapping[str, Any], event: Mapping[str, Any] | None = None,
                      extra: Mapping[str, Any] | None = None) -> dict[str, Any]:
        ctx: dict[str, Any] = dict(state)
        if event:
            for key, value in event.items():
                if key == "_":
                    ctx["event.type"] = value
                else:
                    ctx[f"event.{key}"] = value
        if extra:
            ctx.update(extra)
        ctx["truck.cab"] = self.cabs.resolve(ctx)
        return ctx

    def evaluate(self, trigger: str, context: Mapping[str, Any]) -> list[RuleOutcome]:
        outcomes: list[RuleOutcome] = []
        for rule in self.rules:
            if trigger not in rule.triggers:
                continue
            game_time = context.get("game.time")
            if not isinstance(game_time, (int, float)) or isinstance(game_time, bool):
                outcomes.append(RuleOutcome(rule.rule_id, trigger, "NOT_EVALUATED",
                                            "game.time unavailable; nothing charged (fail closed)"))
                continue
            matched = evaluate_condition(rule.condition, context)
            branch = "then" if matched else "else"
            specs = rule.then if matched else rule.otherwise
            txs: list[ExpenseTransaction] = []
            skipped: list[str] = []
            for index, spec in enumerate(specs):
                discriminator = f"{rule.rule_id}:{trigger}:{branch}:{index}"
                tx_id = make_transaction_id(spec.category, int(game_time), None, discriminator)
                if spec.chance < 1.0 and _unit_roll(tx_id + "|chance") >= spec.chance:
                    skipped.append(f"{spec.label}: chance roll failed ({spec.chance:g})")
                    continue
                if spec.amount_cents is not None:
                    cents = spec.amount_cents
                else:
                    span = spec.max_cents - spec.min_cents  # type: ignore[operator]
                    cents = spec.min_cents + int(_unit_roll(tx_id + "|amount") * (span + 1))  # type: ignore[operator]
                    cents = min(cents, spec.max_cents)  # type: ignore[type-var]
                if spec.per:                                     # per unit: e.g. bottles missing from the cab stock
                    units = context.get(spec.per, 1)                 # unknown (stock off): one unit
                    if isinstance(units, (int, float)) and not isinstance(units, bool):
                        cents *= max(0, int(units))
                scale = context.get("economy.percent", 100)     # price profile (Settings > Economy)
                if isinstance(scale, (int, float)) and not isinstance(scale, bool) and scale != 100:
                    cents = int(round(cents * max(0, scale) / 100))
                if cents <= 0:
                    skipped.append(f"{spec.label}: amount is zero")
                    continue
                txs.append(ExpenseTransaction(
                    transaction_id=tx_id,
                    category=spec.category,
                    amount_cents=cents,
                    game_time=int(game_time),
                    reason=f"{spec.label} (rule {rule.rule_id}, trigger {trigger}, {branch})",
                ))
            status = "MATCHED_THEN" if matched else "MATCHED_ELSE"
            outcomes.append(RuleOutcome(rule.rule_id, trigger, status,
                                        f"condition {'true' if matched else 'false'} -> {branch}",
                                        tuple(txs), tuple(skipped)))
        return outcomes


def _unit_roll(seed: str) -> float:
    """Deterministic pseudo-random float in [0, 1) derived from ``seed``."""
    digest = hashlib.sha256(seed.encode("utf-8")).digest()
    return int.from_bytes(digest[:7], "big") / float(1 << 56)


_MISSING = object()


def evaluate_condition(cond: Any, ctx: Mapping[str, Any]) -> bool:
    if cond is None:
        return True
    if "all" in cond:
        return all(evaluate_condition(c, ctx) for c in cond["all"])
    if "any" in cond:
        return any(evaluate_condition(c, ctx) for c in cond["any"])
    if "not" in cond:
        return not evaluate_condition(cond["not"], ctx)
    value = ctx.get(cond["var"], _MISSING)
    op = next(k for k in cond if k != "var")
    expected = cond[op]
    if op == "exists":
        return (value is not _MISSING and value is not None) == expected
    if value is _MISSING or value is None:
        return False  # fail closed, including 'ne'
    if op == "eq":
        return value == expected
    if op == "ne":
        return value != expected
    if op == "in":
        return value in expected
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    if op == "gt":
        return value > expected
    if op == "gte":
        return value >= expected
    if op == "lt":
        return value < expected
    if op == "lte":
        return value <= expected
    return False
