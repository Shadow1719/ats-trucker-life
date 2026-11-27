"""OSS-02: the public / Framework string table - English only, only the keys the public tree can reach.

    python tools/deploy/i18n_cut.py --out <file>        # writes the pruned companion/i18n.py

companion/i18n.py (the dev source) keeps every key and both columns; the dev app reads it as it is. The public export
(oss_export.py) and the Framework build (base_build.py) write this generated table in its place, so neither ships the
paid addons' texts, the unreachable second language, or another mod maker's name.

A key is kept when the public tree can reach it:
* a string constant equal to the key in a public module (t("..."), tr("..."), dict values, tuples...);
* the labels of the Settings cards the Framework and its free addons show (settings_schema), and their switch texts;
* a key a format pattern can build: f"rin_{x}", "ra_" + w, "%s_hint" % k, a constant prefix handed to C() / O();
* a quoted literal in the public web pages or data files.
Then the deny rules drop the texts that name another maker's mod or a closed interop feature (or give them a neutral
text, NEUTRAL), and the ones that are notes about how the game was studied. Dropped = tr() answers the key itself."""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

# another maker's mod, a closed interop feature or a reverse-engineering note: never in the public table
DENY_TEXT = re.compile(r"\b(Zeemods?|Snowymoon|MODGuard|ats-interop|"
                       r"CanaMania|Coast to Coast|More American Cities|Canada Expansion|Alaska Expansion|"
                       r"American Open Spaces|Ghidra|amtrucks\.exe)\b", re.I)
DENY_KEY = re.compile(r"^(zaf_|mm_|interop_c$|ms_hint$|mf_hint$|"
                      r"dfuel_hint$)")
# keys the public tree does reach, whose dev text names another mod: the public text says it generically
NEUTRAL = {
    "phys_hint": None,            # filled from the dev text by _neutral_phys (keeps the rest of the hint)
    # the private test channel (OSS-09): the public app updates from its GitHub releases
    "upd_hint": "Version {v}. New versions come from the project's GitHub releases. Installing backs up the app folder "
                "first, never touches your data, and puts the new Trucker Life Core in the game only while ATS is closed.",
    "upd_ch_test": "Test builds (a local folder)",
}
# wording of the maintainer's own process, scrubbed from every public text (the meaning stays)
SCRUB = (
    (re.compile(r"\s*\(GPT REQ_\d+(?:/\d+)*\)"), ""),          # ""
    (re.compile(r"GPT REQ_\d+(?:/\d+)*:\s*"), ""),               # ": by region..."
    (re.compile(r",?\s*GPT REQ_\d+(?:/\d+)*"), ""),
    (re.compile(r"\bTM and other plugins\b"), "other plugins"),
    (re.compile(r"\b(?:on )?the NAS share\b"), "a network folder"),
    (re.compile(r"\bthe NAS\b"), "a network folder"),
    (re.compile(r"\ba NAS share\b"), "a network folder"),
    (re.compile(r"\bNAS\b"), "network"),
)
SCRUB_CHECK = re.compile(r"GPT REQ|\bNAS\b|\bBogdan\b|C:[/\\]ade|\\\\192\.168")
_STR_TESTS = {"startswith", "endswith", "lstrip", "rstrip", "strip", "removeprefix", "removesuffix", "split",
              "partition", "replace", "count", "find"}
_KEY_CHARS = re.compile(r"^[a-z][a-z0-9_]*$")


def dev_strings() -> dict:
    sys.path.insert(0, str(ROOT))
    from companion.i18n import STRINGS
    return STRINGS


def _english(v) -> str:
    return v[0] if isinstance(v, (tuple, list)) else str(v)


# ---- what the public tree references -------------------------------------------------------------------------
def _pattern(parts: list) -> re.Pattern | None:
    """parts: str (constant) or None (any expression). A regex for the keys it can build, or None when it has too
    little constant text to say anything (f"{a}_{b}")."""
    const = "".join(p for p in parts if p)
    if len(re.sub(r"[^a-z0-9]", "", const)) < 2 or "_" not in const or all(p is None for p in parts):
        return None
    rx = "".join(re.escape(p) if p is not None else r"[a-z0-9_]*" for p in parts)
    return re.compile("^" + rx + "$")


def _concat_parts(node) -> list | None:
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        a, b = _concat_parts(node.left), _concat_parts(node.right)
        return (a or [None]) + (b or [None])
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.JoinedStr):
        return [v.value if isinstance(v, ast.Constant) else None for v in node.values]
    return None


def py_refs(text: str, keys: set) -> tuple[set, list]:
    """(keys equal to a string constant, patterns of built keys) of one module."""
    lits, pats = set(), []
    tree = ast.parse(text)
    tests = set()                       # a.startswith("cb_"): a test on a name, not a key being built
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in _STR_TESTS:
            tests.update(id(x) for x in n.args)
            for x in n.args:
                if isinstance(x, ast.Tuple):
                    tests.update(id(e) for e in x.elts)
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            v = n.value
            if v in keys:
                lits.add(v)
            elif id(n) in tests:
                continue
            elif v.endswith("_") and _KEY_CHARS.match(v) and len(v) >= 3:
                pats.append(_pattern([v, None]))                  # a prefix handed on: C(..., "upd_ch_")
            elif "%s" in v or "{" in v:                           # "%s_hint" % k, "cat_{}".format(c)
                parts = [p if p else None for p in re.split(r"(%s|\{[^}]*\})", v)]
                parts = [None if p and (p == "%s" or p.startswith("{")) else p for p in parts]
                pats.append(_pattern([p for p in parts if p != ""]))
        elif isinstance(n, (ast.JoinedStr, ast.BinOp)):
            parts = _concat_parts(n)
            if parts and None in parts:
                pats.append(_pattern(parts))
    return lits, [p for p in pats if p is not None]


def web_refs(text: str, keys: set) -> tuple[set, list]:
    lits = {m.group(1) for m in re.finditer(r"[\"'`]([a-z][a-z0-9_]+)[\"'`]", text) if m.group(1) in keys}
    pats = []
    for m in re.finditer(r"`([^`]*\$\{[^`]*)`", text):           # `rin_${id}`
        parts = re.split(r"(\$\{[^}]*\})", m.group(1))
        pats.append(_pattern([None if p.startswith("${") else p for p in parts if p != ""]))
    for m in re.finditer(r"[\"']([a-z][a-z0-9_]*_)[\"']\s*\+", text):   # "rin_" + id
        pats.append(_pattern([m.group(1), None]))
    return lits, [p for p in pats if p is not None]


def json_refs(text: str, keys: set) -> set:
    out = set()

    def walk(o):
        if isinstance(o, str):
            if o in keys:
                out.add(o)
        elif isinstance(o, dict):
            for k, v in o.items():
                walk(k)
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    try:
        walk(json.loads(text))
    except ValueError:
        pass
    return out


def schema_keys(public_mods: set, keys: set) -> tuple[set, set]:
    """(keys of the cards the public tree shows, keys of every other card) - read from settings_schema with only the
    public card modules loaded. A card module that does not import here (tkinter missing on a Linux box) adds no
    card, but its file is still scanned for literals by used_keys."""
    sys.path.insert(0, str(ROOT))
    from companion import modules as mm
    from companion import settings_schema as ss
    pub_ids = set(mm.HOST.features) | set().union(*(m.features for m in mm.MODULES if m.tier == "base"))

    def keys_of(f) -> set:
        ks = {f.title, f.hint, f.on_label, ss.ON_LABEL.get(f.id)}
        for x in f.fields:
            ks.add(x.label)
            ks.update(c[1] for c in x.choices if isinstance(c, tuple) and len(c) > 1 and isinstance(c[1], str))
        ks.update(a[1] for a in f.actions)
        return {k for k in ks if k in keys}

    saved = ss.ADDON_CARDS
    try:
        ss.ADDON_CARDS = tuple(n for n in saved if f"companion.{n}" in public_mods)
        ss.all_features.cache_clear()
        feats = ss.all_features()
    finally:
        ss.ADDON_CARDS = saved
        ss.all_features.cache_clear()
    pub, other = set(), set()
    for f in feats:
        (pub if f.id in pub_ids else other).update(keys_of(f))
    pub |= {v for v in mm.BASE_HINT.values() if v in keys}
    # the switch texts of the cards that are not public (their card module may not even import here)
    other |= {v for fid, v in ss.ON_LABEL.items() if fid not in pub_ids and v in keys}
    # every card's keys (the closed ones too), to tell which settings_schema.py literals belong only to hidden cards
    ss.all_features.cache_clear()
    try:
        allk = set().union(*(keys_of(f) for f in ss.all_features()))
    finally:
        ss.all_features.cache_clear()
    return pub, (other | allk) - pub


def used_keys(files: list[Path], public_mods: set, strings: dict) -> dict:
    """{"keys": the kept keys, "direct": keys of t()/tr() calls with a literal, "schema": the public cards' keys}."""
    keys = set(strings)
    schema_pub, schema_hidden = schema_keys(public_mods, keys)
    lits, pats, direct = set(), [], set()
    for f in files:
        if f.name == "i18n.py":
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        if f.suffix == ".py":
            ls, ps = py_refs(text, keys)
            if f.name == "settings_schema.py":
                ls -= schema_hidden                           # a hidden card's labels are not shown
            lits |= ls
            pats += ps
            for n in ast.walk(ast.parse(text)):
                if (isinstance(n, ast.Call) and n.args and isinstance(n.args[0], ast.Constant)
                        and isinstance(n.args[0].value, str)
                        and ((isinstance(n.func, ast.Name) and n.func.id in ("t", "tr"))
                             or (isinstance(n.func, ast.Attribute) and n.func.attr in ("t", "tr")))):
                    direct.add(n.args[0].value)
        elif f.suffix in (".js", ".html"):
            ls, ps = web_refs(text, keys)
            lits |= ls
            pats += ps
        elif f.suffix == ".json":
            lits |= json_refs(text, keys)
    built = {k for k in keys for p in pats if p.match(k)}
    return {"keys": lits | built | schema_pub, "direct": direct, "schema": schema_pub}


def denied(key: str, text: str) -> bool:
    return bool(DENY_KEY.match(key) or DENY_TEXT.search(text))


def _neutral_phys(text: str) -> str:
    """phys_hint: the dev text names one physics mod as the example base; the public one says it generally."""
    return re.sub(r"\s*\((?:e\.g\.|for example|like)[^)]*\)", "", DENY_TEXT.sub("a physics mod", text)) \
        if DENY_TEXT.search(text) else text


def public_table(keys: set, strings: dict) -> dict:
    out = {}
    for k in sorted(keys):
        if k not in strings:
            continue
        text = _english(strings[k])
        if k in NEUTRAL:
            text = _neutral_phys(text) if NEUTRAL[k] is None else NEUTRAL[k]
            if DENY_TEXT.search(text):
                continue
        elif denied(k, text):
            continue
        for rx, rep in SCRUB:
            text = rx.sub(rep, text)
        out[k] = text
    return out


HEADER = '''"""UI strings (English). Generated by tools/deploy/i18n_cut.py from the full table: only the keys this tree uses.

A module that brings its own texts adds them with register({...}); a key without a text shows as the key itself."""
from __future__ import annotations

'''
FOOTER = '''LANGS = ("en",)


def register(table: dict) -> None:
    """Texts of a module that brings its own (an addon): {key: "English"} (or {key: ("English", ...)})."""
    for k, v in table.items():
        STRINGS.setdefault(k, v[0] if isinstance(v, (tuple, list)) else str(v))


def tr(_name: str, lang: str = "en", **kw) -> str:
    text = STRINGS.get(_name)
    if text is None:
        return _name
    if isinstance(text, (tuple, list)):
        text = text[0]
    return text.format(**kw) if kw else text
'''


def render(table: dict) -> str:
    body = "STRINGS = {\n" + "".join(f"    {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)},\n"
                                     for k, v in sorted(table.items())) + "}\n"
    return HEADER + body + FOOTER


def public_sources() -> tuple[list[Path], set]:
    """The files the public tree holds (the same lists as base_build / oss_export) and its module names."""
    sys.path.insert(0, str(HERE))
    import base_build
    import base_closure as bc
    fw = base_build.modules()
    adds = base_build.addon_modules(fw)
    mods = set(fw) | {m for a in adds.values() for m in a}
    files = [bc.module_file(m) for m in sorted(mods)]
    comp = ROOT / "companion"
    for w in base_build.WEB:
        files += [f for f in (comp / w).rglob("*") if f.is_file() and f.suffix in (".js", ".html", ".json")
                  and f.name not in base_build.WEB_SKIP]
    files += [comp / "data" / d for d in base_build.DATA if (comp / "data" / d).suffix == ".json"]
    return files, mods


def build_text() -> tuple[str, dict]:
    files, mods = public_sources()
    strings = dev_strings()
    used = used_keys(files, mods, strings)
    table = public_table(used["keys"], strings)
    return render(table), {"table": table, **used}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Write the public (pruned, English-only) companion/i18n.py")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    text, info = build_text()
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(text, encoding="utf-8")
    print(f"{len(info['table'])} of {len(dev_strings())} keys -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
