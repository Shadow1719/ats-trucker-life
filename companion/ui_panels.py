"""0.69: the three settings parts that are not plain values - the price list (rules), the accessory tags and the cab
type of the truck you drive - for the web looks, in their own window like the map (v6 / v7 never send you back to
v5 for them). The app builds the data on the Tk thread and runs the saves there, like every other web request."""
from __future__ import annotations

PANELS = ("prices", "tags", "truck")


def panel_data(app, name: str) -> dict:
    t = app.t
    if name == "prices":
        from .rules_form import describe, fields_for, numeric_leaves, trigger_name
        rules = getattr(app, "rules", None)
        if rules is None:
            return {"name": name, "title": t("prices"), "loading": True}
        fields = fields_for(rules, None, None)
        out = []
        for i, rule in enumerate(rules.get("rules", [])):
            charges = [c for b in ("then", "else") for c in (rule.get(b) if isinstance(rule.get(b), list) else [rule.get(b)]) if c]
            label = (charges[0].get("charge") or {}).get("label") if charges else None
            rows, cur = [], None
            for n, f in enumerate(fields):
                if f.rule != i:
                    continue
                if f.kind in ("enabled", "later"):
                    rows.append({"id": n, "kind": "bool", "label": t(f.kind), "value": bool(f.value)})
                elif f.kind == "threshold":
                    leaf, op = numeric_leaves(rule.get("if"))[f.index]
                    rows.append({"id": n, "kind": "num", "label": describe({"var": leaf["var"], op: 0}, app.lang).rsplit(" ", 1)[0],
                                 "value": f.value})
                else:
                    if (f.branch, f.index) != cur:
                        cur = (f.branch, f.index)
                        rows.append({"kind": "head", "label": {"then": t("if_yes") if rule.get("else") else t("cost"),
                                                               "else": t("else")}[f.branch]})
                    lab = {"label": t("name"), "amount": t("amount_usd"), "min": t("min_usd"), "max": t("max_usd"),
                           "chance": t("chance")}.get(f.key, f.label)
                    if f.key in ("amount", "min", "max") and "/ each" in f.label:
                        lab += " " + t("per_unit")
                    rows.append({"id": n, "kind": "text" if f.key == "label" else "num", "label": lab, "value": f.value})
            out.append({"title": trigger_name(rule, app.lang).upper() + (f"  ·  {label}" if label else ""),
                        "cond": t("condition", c=describe(rule.get("if"), app.lang)), "rows": rows})
        return {"name": name, "title": t("prices"), "hint": t("prices_hint"), "rules": out,
                "save": t("save_prices"), "restore": t("restore"), "status": app.feature_status("prices")}
    if name == "tags":
        from .accessories import load_tags
        tags = load_tags(app.data_dir / "accessory_tags.json")
        return {"name": name, "title": t("supplies_card"), "hint": t("supplies_hint"),
                "rows": [[k, ", ".join(v)] for k, v in tags.items()], "save": t("save_tags"),
                "status": app.feature_status("supplies")}
    if name == "truck":
        from .rules_form import labels
        _, _, cabs, _ = labels(app.lang)
        key = (getattr(app, "cab", None) or {}).get("key")
        rules = getattr(app, "rules", None) or {}
        chosen = ((rules.get("cabs") or {}).get("by_cabin_key") or {}).get(key) or (app.cab or {}).get("cab") or "unknown"
        return {"name": name, "title": t("current_truck"), "key": key, "label": t("cab_type", key=key) if key else t("waiting_save"),
                "chosen": chosen, "options": [[k, v] for k, v in cabs.items()], "status": app.feature_status("truck")}
    return {"name": name}


def panel_save(app, name: str, req: dict) -> None:
    """A Save from the panel window; errors go to the feature's status line."""
    if name == "prices":
        from .rules_form import FormError, apply_values, fields_for
        rules = getattr(app, "rules", None)
        vals = req.get("values")
        if rules is None or not isinstance(vals, dict):
            return
        fields = fields_for(rules, None, None)
        pairs = []
        for k, v in vals.items():
            try:
                n = int(k)
            except ValueError:
                continue
            if 0 <= n < len(fields) and fields[n].kind not in ("cab", "cabkey"):
                pairs.append((fields[n], v))
        try:
            edited = apply_values(rules, pairs)
        except FormError as exc:
            app.feature_status("prices", str(exc))
            return
        app._save_rules_dict(edited)
    elif name == "prices_restore":
        app.restore_rules()
    elif name == "tags":
        from .accessories import save_tags
        rows = req.get("rows")
        if not isinstance(rows, list):
            return
        tags = {str(r[0]): str(r[1]).replace(";", ",").split(",") for r in rows
                if isinstance(r, list) and len(r) == 2}
        clean = save_tags(app.data_dir / "accessory_tags.json", tags)
        app.cab["seen"] = None
        app.feature_status("supplies", app.t("tags_saved", n=len(clean)))
    elif name == "truck":
        from .rules_form import apply_values, fields_for
        key = (getattr(app, "cab", None) or {}).get("key")
        rules = getattr(app, "rules", None)
        if not key or rules is None:
            return
        field = next((f for f in fields_for(rules, None, key) if f.kind == "cabkey" and f.key == key), None)
        if field is not None and isinstance(req.get("value"), str):
            app._save_rules_dict(apply_values(rules, [(field, req["value"])]))
            app.feature_status("truck", app.t("saved"))
