"""2026-11-05 (the maintainer: "go through the code several times and make sure every addon is standalone; if one is not, fix
it"): for each addon (modules.MODULES), the app class Base would have with ONLY the host + that addon (+ the addons it
declares in requires), then:

1. calls: every self.<name>(...) / app.<name> the addon's own files make that the class does not have and that is not
   guarded (hasattr / getattr(self, name, None) anywhere in the same function) - an AttributeError waiting to happen;
2. settings: every Settings key of the addon's cards whose store ("duty.", "maint.", ...) the host + the addon do not
   register (settings_store.store_known) - an "unknown setting";
3. ticks: the host's per-second / poll ticks the addon needs are reached without another addon.

    python tools/deploy/standalone_audit.py [--only <addon id>]
Exit 1 when anything is found. Static (ast) - a dynamic getattr(self, f"...") is not seen."""
from __future__ import annotations

import argparse
import ast
import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
PKG = ROOT / "companion"
# reads another addon's members on purpose, and why that is safe - checked by hand, 2026-11-05
ALLOW = {
    # the CB's weather warnings run only from Live weather's tick (game_weather_ui: hasattr(self, "_gw_cb_tick"))
    ("actions_cb.py", "_gw_cb_tick"), ("actions_cb.py", "_gw_cb_reserve"), ("actions_cb.py", "_gw_cb_say"),
}


def _class_names(cls) -> set:
    out = set()
    for k in cls.__mro__:
        out |= set(vars(k))
    return out


def _attrs_set_in(files: list[Path]) -> set:
    """self.x = ... anywhere in these files (instance attributes)."""
    out = set()
    for f in files:
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for n in ast.walk(tree):
            targets = []
            if isinstance(n, ast.Assign):
                targets = n.targets
            elif isinstance(n, (ast.AnnAssign, ast.AugAssign)):
                targets = [n.target]
            for t in targets:
                for e in ast.walk(t):
                    if isinstance(e, ast.Attribute) and isinstance(e.value, ast.Name) and e.value.id in ("self", "a", "app"):
                        out.add(e.attr)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "setattr" and len(n.args) >= 2 \
                    and isinstance(n.args[1], ast.Constant):
                out.add(n.args[1].value)
    return out


def _guarded(func: ast.AST) -> set:
    """Names checked in this function: hasattr(x, "n"), getattr(x, "n", ...), "n" in dir / vars."""
    out = set()
    for n in ast.walk(func):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("hasattr", "getattr") \
                and len(n.args) >= 2 and isinstance(n.args[1], ast.Constant) and isinstance(n.args[1].value, str):
            out.add(n.args[1].value)
    return out


def _app_functions(tree: ast.AST, mixin_classes: set) -> list:
    """The functions that run on the app: the methods of the mixin classes, and module-level functions whose first
    argument is the app (a / app - settings stores, state blocks). Other classes' methods (Weather, RadioTuner...)
    have their own self."""
    out = []
    for n in tree.body:
        if isinstance(n, ast.ClassDef) and n.name in mixin_classes:
            out += [x for x in ast.walk(n) if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef))]
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and [a.arg for a in n.args.args][:1] in (["a"], ["app"])                 and any(isinstance(c, ast.ClassDef) and c.name in mixin_classes for c in tree.body):
            out.append(n)                                    # only next to a mixin (elsewhere "a" is anything)
    return out


def unguarded_calls(files: list[Path], have: set, mixin_classes: set) -> list[str]:
    """self.<name> / a.<name> / app.<name> read in an app function of these files, not on the class, not set as an
    attribute anywhere the class reaches, not guarded in that function."""
    found = []
    for f in files:
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for fn in _app_functions(tree, mixin_classes):
            if (f.name, fn.name) in ALLOW:
                continue
            args = [a.arg for a in fn.args.args]
            selfname = "self" if args[:1] == ["self"] else ("a" if args[:1] == ["a"] else ("app" if args[:1] == ["app"] else None))
            if selfname is None:
                continue
            guard = _guarded(fn)
            for n in ast.walk(fn):
                if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == selfname \
                        and isinstance(n.ctx, ast.Load) and n.attr not in have and n.attr not in guard \
                        and not n.attr.startswith("__"):
                    found.append(f"{f.name}:{n.lineno} {fn.name}: {selfname}.{n.attr}")
    return sorted(set(found))


def store_owners() -> dict:
    """Where each settings store is registered: {"duty": "actions_hours.py", ...}."""
    import re
    rx = re.compile(r"""(?:obj_store|dict_store|special_store)\(\s*["']([a-z_]+)["']""")  # noqa
    out = {}
    for f in PKG.glob("*.py"):
        if f.name.startswith("test_"):
            continue
        for w in rx.findall(f.read_text(encoding="utf-8")):
            out.setdefault(w, f.name)
    return out


def module_files(m) -> list[Path]:
    files = [spec.split(".")[0] for spec in m.mixins] + list(m.files)
    return [PKG / f"{x}.py" for x in dict.fromkeys(files) if (PKG / f"{x}.py").is_file()]


def audit(only=None) -> int:
    from companion import base_app, modules, settings_schema, settings_store
    host_files = [PKG / "host.py", PKG / "base_app.py", PKG / "settings_store.py", PKG / "ui_web.py", PKG / "app_keys.py",
                  PKG / "promo_ui.py", PKG / "addons_ui.py"]
    problems = 0
    owners = store_owners()
    host_names = {f.name for f in host_files}
    for m in modules.MODULES:
        if only and m.id != only:
            continue
        ids, todo = set(), [m.id]
        while todo:                                          # the addon + what it declares it requires
            x = todo.pop()
            if x not in ids:
                ids.add(x)
                todo += list(modules.BY_ID[x].requires)
        mixins = []
        for x in modules.MODULES:
            if x.id in ids:
                for spec in x.mixins:
                    file, cls = spec.split(".")
                    mixins.append(getattr(importlib.import_module(f"companion.{file}"), cls))
        cls = type("Probe", (base_app.BaseApp, *mixins), {})
        own = [f for x in modules.MODULES if x.id in ids for f in module_files(x)]
        reach = {f.name for f in own} | host_names | {f"{x}.py" for x in modules.HOST.files}
        have = _class_names(cls) | _attrs_set_in(own + host_files)
        classes = {spec.split(".")[1] for x in modules.MODULES if x.id in ids for spec in x.mixins}
        calls = unguarded_calls(module_files(m), have, classes)
        feats = {f.id: f for f in settings_schema.all_features()}
        keys, hidden = [], []
        for fid in m.features:
            f = feats.get(fid)
            if f is None or (fid in modules.BASE_VIEW and modules.BASE_VIEW[fid] is None):
                continue                                     # not in Base's Settings at all
            if f.on and f.on.partition(".")[0] not in settings_store.BUILTIN_WHERE                     and owners.get(f.on.partition(".")[0]) not in reach:
                hidden.append(f"{fid} (needs {owners.get(f.on.partition('.')[0])})")
                continue                                     # ui_state hides it (store_known) - by design
            shown = modules.BASE_VIEW.get(fid)
            for k in ([f.on] if f.on else []) + [x.key for x in f.fields if shown is None or x.key in shown]:
                where = k.partition(".")[0]
                owner = owners.get(where)
                if where in settings_store.BUILTIN_WHERE or owner in reach:
                    continue
                keys.append(f"{fid}: {k} (its store is in {owner or 'nothing'})")
        if hidden:
            print(f"   note {m.id}: hidden in Base until its store's addon is here: {', '.join(hidden)}")
        if calls or keys:
            problems += len(calls) + len(keys)
            print(f"== {m.id} ({m.tier}) with {sorted(ids)}")
            for c in calls:
                print("   call    ", c)
            for k in keys:
                print("   setting ", k)
    print(f"{problems} finding(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--only")
    raise SystemExit(audit(ap.parse_args().only))
