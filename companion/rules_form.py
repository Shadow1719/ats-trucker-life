"""Editable-field model for the rules file, independent of any UI toolkit.

``fields_for(rules)`` lists every value a user may change (price, range,
chance, condition threshold, enabled flag, cab type per truck) as plain
``Field`` records. ``apply_values(rules, values)`` returns a new rules dict
with the edited values; it never mutates its input, and it raises
``FormError`` with a message naming the field for anything that is not a
valid number. Final validation is still ``RuleSet.from_mapping``.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any

TRIGGERS = {
    "sleep": "Somn", "refuel": "Alimentare", "shop": "Cumpărături", "time_skip": "Salt de timp",
    "job.delivered": "Livrare", "job.cancelled": "Cursă anulată", "player.fined": "Amendă",
    "player.tollgate.paid": "Taxă de drum", "player.use.ferry": "Feribot", "player.use.train": "Tren",
}
VARS = {"meal.minutes_since": "minute de la ultima masă", 
    "truck.cab": "cabina", "event.delivery.time": "durata cursei (minute)",
    "sleep.minutes": "durata somnului (minute)", "refuel.liters": "litri alimentați",
    "event.revenue": "venitul cursei", "event.pay.amount": "suma plătită",
}
CABS = {
    "daycab": "Daycab (fără pat)", "small_sleeper": "Cabină cu pat mică/medie",
    "big_sleeper": "Cabină cu pat mare", "unknown": "Necunoscută",
}
OPS = {"eq": "este", "ne": "nu este", "gt": "peste", "gte": "cel puțin", "lt": "sub",
       "lte": "cel mult", "in": "este una din", "exists": "există"}
_NUM_OPS = ("gt", "gte", "lt", "lte")

TRIGGERS_EN = {"sleep": "Sleep", "refuel": "Refuel", "shop": "Shopping", "time_skip": "Time skip", "job.delivered": "Delivery",
               "job.cancelled": "Job cancelled", "player.fined": "Fine", "player.tollgate.paid": "Toll",
               "player.use.ferry": "Ferry", "player.use.train": "Train"}
VARS_EN = {"meal.minutes_since": "minutes since the last meal", "truck.cab": "cabin", "event.delivery.time": "trip duration (minutes)", "sleep.minutes": "sleep length (minutes)",
           "refuel.liters": "litres refuelled", "event.revenue": "trip income", "event.pay.amount": "amount paid"}
CABS_EN = {"daycab": "Day cab (no bunk)", "small_sleeper": "Small / mid sleeper", "big_sleeper": "Large sleeper",
           "unknown": "Unknown"}
OPS_EN = {"eq": "is", "ne": "is not", "gt": "over", "gte": "at least", "lt": "under", "lte": "at most", "in": "is one of", "exists": "exists"}


def labels(lang: str = "en"):            # 0.64.2: English only in the app (the Romanian stays, hidden)
    if lang == "en":
        return TRIGGERS_EN, VARS_EN, CABS_EN, OPS_EN
    return TRIGGERS, VARS, CABS, OPS


class FormError(ValueError):
    pass


@dataclass(frozen=True)
class Field:
    kind: str          # enabled | threshold | charge | cab
    label: str
    value: Any
    rule: int = -1
    branch: str = ""   # then | else
    index: int = 0     # charge index within the branch, or threshold index
    key: str = ""      # label | amount | min | max | chance ; truck id for cab


def trigger_name(rule: dict, lang: str = "en") -> str:
    on = rule.get("on")
    first = on[0] if isinstance(on, list) else on
    return labels(lang)[0].get(first, str(first))


def describe(cond: Any, lang: str = "en") -> str:
    _, vars_, cabs, ops = labels(lang)
    always, never, and_, or_, not_ = (("always", "never", " and ", " or ", "not") if lang == "en"
                                      else ("mereu", "niciodată", " și ", " sau ", "nu"))
    if not cond:
        return always
    if "all" in cond:
        return and_.join(describe(c, lang) for c in cond["all"]) or always
    if "any" in cond:
        # "stock X or (stock off and ...)": the cab-stock fallback reads better as a note
        def stock_off(c):
            return isinstance(c, dict) and "not" in c and isinstance(c["not"], dict) and c["not"].get("exists") is True
        main = [c for c in cond["any"] if not (stock_off(c) or ("all" in c and any(stock_off(x) for x in c["all"])))]
        rest = [c for c in cond["any"] if c not in main]
        if main and rest:
            fallback = [x for c in rest if "all" in c for x in c["all"] if not stock_off(x)]
            note = (" (cab stock off: " if lang == "en" else " (stoc în cabină oprit: ") +                    (and_.join(describe(x, lang) for x in fallback) if fallback else always) + ")"
            return or_.join(describe(c, lang) for c in main) + note
        return or_.join(describe(c, lang) for c in cond["any"]) or never
    if "not" in cond:
        return f"{not_} ({describe(cond['not'], lang)})"
    op = next(k for k in cond if k != "var")
    value = cond[op]
    var = cond["var"]
    if var.startswith("acc."):
        tag = var[4:]
        return (f"truck has a {tag} accessory" if lang == "en" else f"camionul are accesoriu de {tag}") if value is True else \
               (f"no {tag} accessory" if lang == "en" else f"fără accesoriu de {tag}")
    if var.startswith(("stock.", "stock_missing.", "need.")):
        kind, name = var.split(".", 1)
        what = {"stock": ("cab stock of", "stoc în cabină:"), "stock_missing": ("missing from the cab:", "lipsă din cabină:"),
                "need": ("need", "nevoie:")}[kind][0 if lang == "en" else 1]
        if op == "exists":
            return (f"{what} {name} {'tracked' if value else 'not tracked'}" if lang == "en"
                    else f"{what} {name} {'urmărit' if value else 'neurmărit'}")
        return f"{what} {name} {ops.get(op, op)} {value}" + ("%" if kind == "need" else "")
    if var.startswith("since."):
        return (f"minutes since the last purchase {ops.get(op, op)} {value}" if lang == "en"
                else f"minute de la ultima cumpărare {ops.get(op, op)} {value}")
    if cond["var"] == "truck.cab":
        value = ", ".join(cabs.get(v, v) for v in value) if isinstance(value, list) else cabs.get(value, value)
    elif isinstance(value, list):
        value = ", ".join(map(str, value))
    return f"{vars_.get(cond['var'], cond['var'])} {ops.get(op, op)} {value}"


def numeric_leaves(cond: Any, out: list | None = None) -> list[tuple[dict, str]]:
    out = [] if out is None else out
    if not isinstance(cond, dict):
        return out
    for sub in cond.get("all", []) + cond.get("any", []):
        numeric_leaves(sub, out)
    if "not" in cond:
        numeric_leaves(cond["not"], out)
    op = next((k for k in cond if k in _NUM_OPS), None)
    if op:
        out.append((cond, op))
    return out


def _branch(rule: dict, name: str) -> list[dict]:
    value = rule.get(name)
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def fields_for(rules: dict, current_truck: str | None = None, cabin_key: str | None = None) -> list[Field]:
    fields: list[Field] = []
    by_key = (rules.get("cabs") or {}).get("by_cabin_key") or {}
    keys = list(by_key)
    if cabin_key and cabin_key not in by_key:
        keys.append(cabin_key)
    for key in keys:
        fields.append(Field("cabkey", key, by_key.get(key, "unknown"), key=key))
    by_truck = (rules.get("cabs") or {}).get("by_truck_id") or {}
    trucks = list(by_truck)
    if current_truck and current_truck not in by_truck:
        trucks.append(current_truck)
    for truck in trucks:
        fields.append(Field("cab", truck, by_truck.get(truck, "unknown"), key=truck))
    for i, rule in enumerate(rules.get("rules", [])):
        fields.append(Field("enabled", "Enabled", rule.get("enabled", True) is not False, rule=i))
        fields.append(Field("later", "Charge later if it cannot be charged now", bool(rule.get("charge_later", False)), rule=i))
        for k, (leaf, op) in enumerate(numeric_leaves(rule.get("if"))):
            fields.append(Field("threshold", f"{VARS_EN.get(leaf['var'], leaf['var'])} {OPS_EN[op]}",
                                leaf[op], rule=i, index=k, key=op))
        for branch in ("then", "else"):
            for j, item in enumerate(_branch(rule, branch)):
                charge = item["charge"]
                fields.append(Field("charge", "Name", charge.get("label", charge["category"]),
                                    rule=i, branch=branch, index=j, key="label"))
                for key in (("amount",) if "amount" in charge else ("min", "max")):
                    unit = " / each" if charge.get("per") else ""
                    fields.append(Field("charge", {"amount": "Amount $", "min": "Min $", "max": "Max $"}[key] + unit,
                                        charge[key], rule=i, branch=branch, index=j, key=key))
                fields.append(Field("charge", "Chance %", round(float(charge.get("chance", 1.0)) * 100),
                                    rule=i, branch=branch, index=j, key="chance"))
    return fields


def _number(text: Any, what: str) -> float:
    try:
        value = float(str(text).strip().replace(",", "."))
    except ValueError:
        raise FormError(f"'{what}' must be a number (you wrote '{text}').") from None
    if value < 0:
        raise FormError(f"'{what}' cannot be negative.")
    return value


def apply_values(rules: dict, values: list[tuple[Field, Any]]) -> dict:
    out = copy.deepcopy(rules)
    cabs = out.setdefault("cabs", {}).setdefault("by_truck_id", {})
    by_key = out["cabs"].setdefault("by_cabin_key", {})
    for field, raw in values:
        if field.kind == "cabkey":
            if raw == "unknown":
                by_key.pop(field.key, None)
            elif raw in CABS:
                by_key[field.key] = raw
            else:
                raise FormError(f"Unknown cabin type: {raw}")
            continue
        if field.kind == "cab":
            if raw == "unknown":
                cabs.pop(field.key, None)
            elif raw in CABS:
                cabs[field.key] = raw
            else:
                raise FormError(f"Unknown cabin type: {raw}")
            continue
        rule = out["rules"][field.rule]
        where = f"{trigger_name(rule)} / {field.label}"
        if field.kind == "enabled":
            rule["enabled"] = bool(raw)
        elif field.kind == "later":
            rule["charge_later"] = bool(raw)
        elif field.kind == "threshold":
            leaf, op = numeric_leaves(rule.get("if"))[field.index]
            number = _number(raw, where)
            leaf[op] = int(number) if number.is_integer() else number
        elif field.kind == "charge":
            item = _branch(rule, field.branch)[field.index]["charge"]
            if field.key == "label":
                text = str(raw).strip()
                if not text:
                    raise FormError(f"'{where}' cannot be empty.")
                item["label"] = text
            elif field.key == "chance":
                pct = _number(raw, where)
                if pct > 100:
                    raise FormError(f"'{where}' must be between 0 and 100.")
                item["chance"] = pct / 100
            else:
                number = _number(raw, where)
                item[field.key] = int(number) if number.is_integer() else number
    return out
