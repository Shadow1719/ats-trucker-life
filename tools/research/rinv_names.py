"""0.74.23: the render inventory's capture with the shaders NAMED (shader_table.py's table).

    python tools/research/rinv_names.py <render_inventory_*.txt> [--table docs/research/shader_table.json]

Every "PS <id>" / "CS <id>" the probe wrote (the DXBC checksum of a shader it saw the game make) becomes
"PS <id> = <effect> (<semantics>/<profile>)"; the file's summary lists the passes of the frame by effect family and
the ids the table does not know (shaders made before the hooks show as "PS ?xxxxxx" and cannot be named).
Writes <capture>.named.txt next to the capture and prints the summary.
"""
from __future__ import annotations

import argparse
import collections
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parents[2]


def names_of(table: dict, kind: str, sid: str) -> str:
    uses = table.get(kind, {}).get(sid)
    if not uses:
        for full, u in table.get(kind, {}).items():          # the probe prints the first 16 hex digits of 32
            if full.startswith(sid):
                uses = u
                break
    if not uses:
        return ""
    seen, out = set(), []
    for u in uses:
        tag = f"{u['effect']} ({u['semantics']}/{u['profile']})"
        if tag not in seen:
            seen.add(tag)
            out.append(tag)
    return " | ".join(out[:4]) + (f" | +{len(out) - 4} more" if len(out) > 4 else "")


def annotate(text: str, table: dict) -> tuple[str, dict]:
    known, unknown, families = {}, collections.Counter(), collections.Counter()

    def one(m):
        kind, sid = m.group(1), m.group(2)
        n = names_of(table, "ps" if kind == "PS" else "vs", sid)
        if not n:
            unknown[sid] += 1
            return m.group(0)
        known[sid] = n
        families[n.split(".")[0]] += 1
        return f"{kind} {sid} = {n}"

    out = re.sub(r"\b(PS|CS) ([0-9a-f]{16})\b", one, text)
    unnamed = len(re.findall(r"\bPS \?[0-9a-f]{6}\b", text))
    return out, {"named": known, "unknown_ids": dict(unknown), "families": dict(families), "made_before_hooks": unnamed}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("capture")
    ap.add_argument("--table", default=str(HERE / "docs" / "research" / "shader_table.json"))
    a = ap.parse_args()
    table = json.loads(Path(a.table).read_text(encoding="utf-8"))
    src = Path(a.capture)
    text, rep = annotate(src.read_text(encoding="utf-8", errors="replace"), table)
    out = src.with_suffix(".named.txt")
    out.write_text(text, encoding="utf-8")
    print(f"{out}: {len(rep['named'])} shaders named, {len(rep['unknown_ids'])} ids not in the table, "
          f"{rep['made_before_hooks']} mentions of shaders made before the hooks; families {rep['families']}")
    for sid, n in sorted(rep["named"].items(), key=lambda kv: kv[1]):
        print(f"  {sid}  {n}")
    # the interfaces of the named deferred passes (b0 constants, texture slots), appended to the named file
    lay = table.get("layout") or {}
    lines = ["", "INTERFACES OF THE NAMED PASSES (the engine's own reflection, effect.scs)"]
    for sid, n in sorted(rep["named"].items(), key=lambda kv: kv[1]):
        full = next((k for k in lay if k.startswith(sid)), None)
        if not full or not n.startswith(("def.", "post_scene_fx.")):
            continue
        lines.append(f"  PS {sid} = {n}")
        for rec in lay[full]:
            if rec["kind"] == "const":
                lines.append(f"      b0 @{rec['offset']:>4}  x{rec['count']:<3d} {rec['name']}")
            elif rec["kind"] != "cbuffer":
                lines.append(f"      t{rec['slot']:<3d}       {rec['name']}  ({rec['kind']})")
    if len(lines) > 2:
        out.write_text(text + "\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
