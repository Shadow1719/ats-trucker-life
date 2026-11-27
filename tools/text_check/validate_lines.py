"""Check a voice-line CSV (filename,tags,line with group header rows) before anybody pays ElevenLabs for it.

    python validate_lines.py <file.csv> [--strict]

ERRORS (must be 0): wrong columns, rows outside a group, filename not <group>_<n>.mp3, numbering gaps or repeats,
empty lines, banned content (brands, highway numbers, mile markers, strong swearing), exact duplicates.
WARNINGS (fix or explain): length outside the range for the group type, tags not starting with [pause] or not 3-6
tags, one tag set used for too many lines (rotation), template lines (same sentence shape with a word swapped)
inside a group or across groups, two lines in a group starting with the same 3 words.
Exit code 1 when there are errors (or warnings with --strict).
"""
from __future__ import annotations

import argparse
import collections
import csv
import difflib
import re
import sys

LENGTH = [("think_", 15, 45), ("react_", 3, 10), ("need_", 3, 12), ("wake_", 4, 14), ("pain_", 4, 14),
          ("stretch_", 4, 14), ("", 2, 40)]                                    # words, by group prefix
BANNED = [r"\b(i|interstate|route|us|highway|hwy)[- ]?\d{1,3}\b", r"\bmile ?marker\b", r"\bexit \d+\b",
          r"\b(peterbilt|kenworth|volvo|freightliner|mack|international|western star|navistar|walmart|amazon|"
          r"love'?s|pilot|flying j|petro|ta travel|buc-?ee'?s|mcdonald'?s|starbucks|red bull|monster energy|"
          r"coca-?cola|pepsi|ford|chevy|chevrolet|dodge|ram|toyota)\b",
          r"\b(fuck\w*|shit\w*|bitch\w*|asshole|motherf\w*|cunt|dick)\b"]
TEMPLATE = 0.72            # token similarity of the skeleton above this = same sentence shape


def words(t: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", t.lower().replace("’", "'"))


def length_range(group: str) -> tuple[int, int]:
    return next((lo, hi) for p, lo, hi in LENGTH if group.startswith(p))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("csv")
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args()
    errors, warns = [], []
    with open(a.csv, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != ["filename", "tags", "line"]:
            print(f"ERROR columns must be exactly filename,tags,line (got {reader.fieldnames})")
            return 1
        rows = list(reader)
    groups: dict[str, list[tuple[int, str, str, int]]] = collections.OrderedDict()
    g = None
    for i, r in enumerate(rows, start=2):
        fn, tags, line = (r["filename"] or "").strip(), (r["tags"] or "").strip(), (r["line"] or "").strip()
        if not line and not tags and not fn.lower().endswith(".mp3"):
            if fn in groups:
                errors.append(f"row {i}: group {fn} appears twice")
            g = fn
            groups[g] = []
            continue
        if g is None:
            errors.append(f"row {i}: line before any group header")
            continue
        m = re.fullmatch(r"(.+?)_(\d+)\.mp3", fn)
        if not m or m.group(1) != g:
            errors.append(f"row {i}: filename {fn!r} must be {g}_<n>.mp3")
            continue
        if not line:
            errors.append(f"row {i}: {fn} has no line")
            continue
        groups[g].append((int(m.group(2)), tags, line, i))
    all_lines = []
    for g, items in groups.items():
        nums = [n for n, *_ in items]
        if not items:
            warns.append(f"{g}: empty group")
            continue
        if sorted(nums) != list(range(min(nums), min(nums) + len(nums))):
            errors.append(f"{g}: numbering must be continuous without repeats (got {sorted(nums)})")
        lo, hi = length_range(g)
        starts = collections.defaultdict(list)
        for n, tags, line, i in items:
            w = words(line)
            if not lo <= len(w) <= hi:
                warns.append(f"{g}_{n}: {len(w)} words (wanted {lo}-{hi}): {line}")
            t = re.findall(r"\[[^\]]+\]", tags)
            if not t or t[0].lower() != "[pause]" or not 3 <= len(t) <= 6 or "".join(t) != tags.replace(" ", ""):
                warns.append(f"{g}_{n}: tags should be 3-6 [bracketed] tags starting with [pause]: {tags!r}")
            for pat in BANNED:
                if re.search(pat, line, re.I):
                    errors.append(f"{g}_{n}: banned content ({re.search(pat, line, re.I).group(0)}): {line}")
            starts[" ".join(w[:3])].append(n)
            all_lines.append((g, n, line, w))
        for s, ns in starts.items():
            if len(ns) > 1 and len(s.split()) == 3:
                warns.append(f"{g}: lines {ns} all start with '{s}'")
    seen = collections.defaultdict(list)
    for g, n, line, w in all_lines:
        seen[" ".join(w)].append(f"{g}_{n}")
    for t, where in seen.items():
        if len(where) > 1:
            errors.append(f"duplicate text in {where}: {t}")
    # template detection: same sentence with one or two words swapped
    shapes = 0
    for x in range(len(all_lines)):
        g1, n1, l1, w1 = all_lines[x]
        for y in range(x + 1, len(all_lines)):
            g2, n2, l2, w2 = all_lines[y]
            if abs(len(w1) - len(w2)) > 3 or min(len(w1), len(w2)) < 4:
                continue
            r = difflib.SequenceMatcher(None, w1, w2).ratio()
            if r >= TEMPLATE and " ".join(w1) != " ".join(w2):
                shapes += 1
                if shapes <= 40:
                    warns.append(f"template ({r:.2f}): {g1}_{n1} '{l1}'  ~  {g2}_{n2} '{l2}'")
    if shapes > 40:
        warns.append(f"... {shapes - 40} more template pairs")
    tagsets = collections.Counter(tags for items in groups.values() for _, tags, _, _ in items)
    total = sum(tagsets.values())
    for t, c in tagsets.most_common(3):
        if total >= 20 and c / total > 0.15:
            warns.append(f"tag set used for {c}/{total} lines ({c * 100 // total}%) - choose tags per line: {t}")
    print(f"{a.csv}: {len(groups)} groups, {total} lines")
    for e in errors:
        print("ERROR", e)
    for w in warns:
        print("WARN ", w)
    print(f"\n{len(errors)} errors, {len(warns)} warnings")
    return 1 if errors or (a.strict and warns) else 0


if __name__ == "__main__":
    sys.exit(main())
