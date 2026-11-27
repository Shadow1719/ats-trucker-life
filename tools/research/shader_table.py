"""0.74.23: the game's shaders by name - F0 of the volumetric light plan, the offline half.

effect.scs holds every render effect as text (effect/<family>/<group>/<name>.rfx: techniques per shader path - glsl,
sm4x, sm5x, sm51, sm60, spv - each pass naming its precompiled blobs in effect/<family>/_shd/<md5>.<path>.fso / .vso).
A .sm5x.fso is an "SHDO" container with the D3D11 bytecode (DXBC) inside; the DXBC header carries the compiler's
checksum - the same 16 bytes the probe's render inventory prints as a shader's id ("PS 2752b509faaa81dd" = its first
8). So: every id the inventory sees in game maps to an effect name here, without hooking the engine's effect loader
(Snowymoon finds the names at run time through the engine's own functions; we read the archive the engine reads).

    python tools/research/shader_table.py [--ats <game folder>] [--out docs/research/shader_table.json]

Output: {"path": "sm5x", "game": "...", "effects": N, "ps": {id16: [{"effect", "semantics", "profile", "blob"}...]},
"vs": {...}}. An id can belong to several effects (blobs are shared: the same fog shader under two names).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from companion.economy_mod import ATS, HashFS  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shdo_reflect import reflect  # noqa: E402 - the engine's own reflection of a blob (SHDO header)

TECH = re.compile(r"technique\s*\{\s*predicate\s*\{\s*path:\s*(\w+)\s*\}(.*?)\n\t\t\}", re.S)
PASS = re.compile(r"pass\s*\{(.*?)\n\t\t\t\}", re.S)
KEY = re.compile(r'(\w+):\s*"([^"]*)"')


def dxbc_id(blob: bytes) -> str | None:
    i = blob.find(b"DXBC")
    return blob[i + 4:i + 20].hex() if i >= 0 and len(blob) >= i + 20 else None


def build(ats: Path = ATS, path: str = "sm5x") -> dict:
    h = HashFS(str(Path(ats) / "effect.scs"))
    tree = {d: (subs, files) for d, subs, files in h.walk("effect")}
    out = {"path": path, "game": str(ats), "effects": 0, "ps": {}, "vs": {}, "layout": {}, "blobs_missing": []}
    cache: dict[str, str | None] = {}

    def ident(blob_path: str) -> str | None:
        if blob_path in cache:
            return cache[blob_path]
        try:
            b = h.read(blob_path.lstrip("/"))
            if isinstance(b, str):
                b = b.encode("latin-1", "replace")
            cache[blob_path] = sid = dxbc_id(b)
            if sid and sid not in out["layout"]:
                try:                                   # the interface: constants of b0 (offset, type, count) + texture slots
                    r = reflect(b)
                    out["layout"][sid] = [{k: v for k, v in rec.items() if k != "raw8"} for rec in r["records"]]
                except Exception:  # noqa: BLE001 - an SHDO we cannot read: no layout for it
                    pass
        except Exception:  # noqa: BLE001 - a blob the archive lacks
            cache[blob_path] = None
        if cache[blob_path] is None:
            out["blobs_missing"].append(blob_path)
        return cache[blob_path]

    for d, (_subs, files) in sorted(tree.items()):
        for f in files:
            if not f.endswith(".rfx"):
                continue
            text = h.read(f"{d}/{f}")
            if isinstance(text, bytes):
                text = text.decode("latin-1", "replace")
            m = re.search(r'effect\s+"([^"]+)"', text)
            name = m.group(1) if m else f[:-4]
            out["effects"] += 1
            for tpath, body in TECH.findall(text):
                if tpath != path:
                    continue
                for k, pbody in enumerate(PASS.findall(body)):
                    kv = dict(KEY.findall(pbody))
                    for kind, key in (("ps", "fragment_setup"), ("vs", "vertex_setup")):
                        blob = kv.get(key)
                        if not blob:
                            continue
                        sid = ident(blob)
                        if not sid:
                            continue
                        out[kind].setdefault(sid, []).append({"effect": name, "pass": k, "semantics": kv.get("semantics", ""),
                                                             "profile": kv.get("profile", ""), "blob": blob.rsplit("/", 1)[-1]})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ats", default=str(ATS))
    ap.add_argument("--path", default="sm5x", help="the shader path the game uses (game.log: 'Using SM5X rendering path')")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[2] / "docs" / "research" / "shader_table.json"))
    a = ap.parse_args()
    t = build(Path(a.ats), a.path)
    Path(a.out).write_text(json.dumps(t, indent=0, sort_keys=True), encoding="utf-8")
    shared = sum(1 for v in t["ps"].values() if len(v) > 1)
    print(f"{t['effects']} effects; {len(t['ps'])} pixel shader ids ({shared} shared by several effects), {len(t['vs'])} vertex;"
          f" {len(t['layout'])} interfaces read; {len(t['blobs_missing'])} blobs missing -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
