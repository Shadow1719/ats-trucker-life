"""2026-11-07 (the maintainer: "Vreau sa nu mai ajungem in situatia asta" - the addon split lost features silently): one card
per addon, docs/addons/<id>.md.

Each card has a GENERATED block (what the addon holds right now, read from companion/modules.py + settings_schema:
cards, their switches, files, mixins, ring items, core parts, assets, data) and hand-written sections (what it does,
confirmed in game, open bugs, decisions, removed, notes).

    python tools/audit/addon_cards.py            # write / refresh every card
    python tools/audit/addon_cards.py --check    # exit 1 when a card is missing or stale, or a removal has no reason

When an item disappears from an addon, the refresh moves it to "## Removed (why)": "moved to <addon>" when another
addon holds it now, else "REASON NEEDED" - and --check (test_addon_cards, so the suite and every ship) fails until a
reason is written there. Nothing leaves an addon without a written why."""
from __future__ import annotations

import argparse
import datetime as _dt
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CARDS = ROOT / "docs" / "addons"
BEGIN = "<!-- GENERATED:BEGIN (tools/audit/addon_cards.py - do not edit by hand) -->"
END = "<!-- GENERATED:END -->"
NEED = "REASON NEEDED"
ITEM = re.compile(r"^- (\w+): `([^`]+)`")
HAND = """## What it does
(fill in)

## Confirmed in game (the maintainer)
- none recorded yet

## Open bugs
- none recorded

## Decisions
(his words verbatim + date; the full list is docs/DECISIONS.md)

## Removed (why)
(the refresh adds every item that leaves this addon; replace the placeholder with the real reason)

## Notes
"""


def _items(mod, feats) -> list[tuple[str, str, str]]:
    from companion import i18n
    out = []

    def title(key):
        try:
            t = i18n.tr(key)
            return "" if not t or t == key else t
        except Exception:  # noqa: BLE001
            return ""

    for fid in mod.features:
        f = feats.get(fid)
        out.append(("card", fid, title(f.title) if f else "(no such card in settings_schema)"))
        if f is not None and f.on:
            out.append(("switch", f.on, f"turns '{fid}' on/off"))
    for kind, attr in (("requires", "requires"), ("file", "files"), ("mixin", "mixins"), ("ring", "radial"),
                       ("core", "core"), ("core_off", "core_off"), ("asset", "assets"), ("data", "data")):
        for v in getattr(mod, attr, ()) or ():
            out.append((kind, str(v), ""))
    return out


def _block(mod, items) -> str:
    head = [BEGIN,
            f"**{mod.name or mod.id}** - id `{mod.id}`, tier `{mod.tier}`"
            + (", removable" if mod.removable else ""), ""]
    for kind, key, note in items:
        head.append(f"- {kind}: `{key}`" + (f" - {note}" if note else ""))
    head.append(END)
    return "\n".join(head)


def _old_items(text: str) -> set[tuple[str, str]]:
    if BEGIN not in text or END not in text:
        return set()
    blk = text.split(BEGIN, 1)[1].split(END, 1)[0]
    return {(m.group(1), m.group(2)) for m in map(ITEM.match, blk.splitlines()) if m}


def build() -> dict[str, tuple[str, str]]:
    """{id: (new card text, old card text)}"""
    sys.path.insert(0, str(ROOT))
    from companion import modules, settings_schema
    feats = {f.id: f for f in settings_schema.features()}
    now = {m.id: _items(m, feats) for m in modules.MODULES}
    holder = {}
    for mid, items in now.items():
        for kind, key, _ in items:
            holder.setdefault((kind, key), mid)
    today = _dt.date.today().isoformat()
    out = {}
    for m in modules.MODULES:
        p = CARDS / f"{m.id}.md"
        old = p.read_text(encoding="utf-8") if p.is_file() else ""
        blk = _block(m, now[m.id])
        if old and BEGIN in old and END in old:
            pre, rest = old.split(BEGIN, 1)
            post = rest.split(END, 1)[1]
            text = pre + blk + post
        else:
            text = f"# Addon: {m.name or m.id}\n\n{blk}\n\n{HAND}"
        gone = _old_items(old) - {(k, v) for k, v, _ in now[m.id]}
        if gone:
            lines = []
            for kind, key in sorted(gone):
                to = holder.get((kind, key))
                why = f"moved to `{to}`" if to else NEED
                lines.append(f"- {kind} `{key}` left this addon {today}: {why}")
            if "## Removed (why)" in text:
                a, b = text.split("## Removed (why)", 1)
                nl = b.find("\n")
                text = a + "## Removed (why)" + b[:nl + 1] + "\n".join(lines) + "\n" + b[nl + 1:]
            else:
                text += "\n## Removed (why)\n" + "\n".join(lines) + "\n"
        out[m.id] = (text, old)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    cards = build()
    bad = []
    for mid, (text, old) in cards.items():
        if a.check:
            if not old:
                bad.append(f"{mid}: no card docs/addons/{mid}.md")
            elif text != old:
                bad.append(f"{mid}: card is stale - run tools/audit/addon_cards.py and write why for anything removed")
            elif NEED in old:
                bad.append(f"{mid}: an item left the addon without a reason ({NEED})")
        elif text != old:
            CARDS.mkdir(parents=True, exist_ok=True)
            (CARDS / f"{mid}.md").write_text(text, encoding="utf-8", newline="\n")
            print(f"written {mid}.md")
    for f in sorted(CARDS.glob("*.md")) if CARDS.is_dir() else ():
        if f.stem not in cards and f.stem != "README":
            bad.append(f"{f.name}: card for an addon that is not in modules.py (removed? say why in it and README)")
    for b in bad:
        print("BAD  " + b)
    if a.check and not bad:
        print(f"ADDON-CARDS-OK {len(cards)}")
    return 1 if (a.check and bad) else 0


if __name__ == "__main__":
    raise SystemExit(main())
