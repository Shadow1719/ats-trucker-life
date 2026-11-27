"""0.74.26 (docs/MODULAR_BASE.md): which companion modules a Base build really needs - the import graph read from the
source (every `import companion.x`, `from . import x`, `from .x import y`, also inside functions), walked from the
entry points. What is not reached is not shipped.

  python tools/deploy/base_closure.py companion.base_main            the closure, one module a line
  python tools/deploy/base_closure.py companion.radio_ui --why companion.needs   the import chain that pulls it in
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PKG = "companion"


def module_file(name: str, root: Path = ROOT) -> Path | None:
    parts = name.split(".")
    p = root.joinpath(*parts)
    if (p / "__init__.py").is_file():
        return p / "__init__.py"
    f = p.with_suffix(".py")
    return f if f.is_file() else None


def imports_of(name: str, root: Path = ROOT) -> set[str]:
    """The companion modules this module imports (anywhere in its body)."""
    f = module_file(name, root)
    if f is None:
        return set()
    try:
        tree = ast.parse(f.read_text(encoding="utf-8"), str(f))
    except SyntaxError:
        return set()
    is_pkg = f.name == "__init__.py"
    base = name.split(".") if is_pkg else name.split(".")[:-1]
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name == PKG or a.name.startswith(PKG + "."):
                    out.add(a.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                anchor = base[: len(base) - (node.level - 1)] if node.level > 1 else base
                mod = ".".join(anchor + ([node.module] if node.module else []))
            else:
                mod = node.module or ""
            if not (mod == PKG or mod.startswith(PKG + ".")):
                continue
            if module_file(mod, root) is not None and mod != PKG:
                out.add(mod)
            for a in node.names:                       # from . import x / from .pkg import sub
                sub = f"{mod}.{a.name}"
                if module_file(sub, root) is not None:
                    out.add(sub)
    out.discard(name)
    return {m for m in out if module_file(m, root) is not None}


def closure(entries, root: Path = ROOT, skip=lambda m: m.rsplit(".", 1)[-1].startswith("test_")) -> dict[str, str | None]:
    """{module: the module that first pulled it in (None = an entry)}."""
    seen: dict[str, str | None] = {}
    todo = [(e, None) for e in entries]
    while todo:
        m, parent = todo.pop()
        if m in seen or skip(m):
            continue
        seen[m] = parent
        for d in sorted(imports_of(m, root)):
            if d not in seen:
                todo.append((d, m))
    return seen


def chain(seen: dict, m: str) -> list[str]:
    out = []
    while m is not None:
        out.append(m)
        m = seen.get(m)
    return out[::-1]


def main(argv) -> int:
    args = list(argv)
    why = None
    if "--why" in args:
        i = args.index("--why")
        why = args[i + 1]
        del args[i:i + 2]
    seen = closure(args or [f"{PKG}.base_main"])
    if why:
        print(" -> ".join(chain(seen, why)) if why in seen else f"{why}: not reached")
        return 0
    for m in sorted(seen):
        print(m)
    print(f"# {len(seen)} modules", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
