"""Import the NAS CB pipeline (cbtts / Vocalis) into the app's CB library, next to the classic cast.

    python -m companion.cb_nas [--src \\\\192.0.2.1\\AI\\cb] [--lib <data>/cb_library]   (the app also runs sync at start)

Reads <src>/inbox/characters.jsonl, <src>/inbox/lines/*.jsonl and the clean recordings <src>/out/raw/<line id>.wav
(the app adds its own CB radio filter). Writes, re-runnable (new recordings are added, nothing else is touched):
  <lib>/characters_nas.csv   the characters that have at least one recorded line
  <lib>/lines_nas.csv        their recorded lines in the app's format (requires / provides / when)
  <lib>/audio_nas/<id>.wav   the recordings
Mapping: starter -> question / statement / joke / story / warning / complaint (provides t.<topic>, i.<intent>, said);
standalone -> statement; reply -> answer requiring t.<one of reply_topics> (provides "answered"); ack -> ack;
closer -> signoff (both require "answered": no thanks or goodbye before somebody actually answered). OR-lists (time, context, region, reply topic) become one row per alternative,
"<id>~<n>", sharing the recording. Lines without a recording are left out (no Windows voice for the new cast).
0.74.18: kind "app" = a line the app calls itself, with its "event": react.cutoff / react.highbeam
(road rage, optional "brand": the player's truck make), ack.report (thanks for the player's CB report),
answer.weather_remark (an answer to the driver's weather remark), warn.wx_rain / warn.wx_storm / warn.wx_snow (the CB
weather warning).
"""
from __future__ import annotations

import argparse
import csv
import itertools
import json
import os
import shutil
import time
from pathlib import Path

from .cb_library import on_cb

DEFAULT_SRC = r"\\192.0.2.1\AI\cb"
SYNC_VERSION = 3          # 0.68: bump when the CSV output changes - the next start re-syncs once
#                           (3, 2026-11-10: the in-cab device voices left out, the archetype column added)
DEFAULT_LIB = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ATSDriverExpenses" / "cb_library"

STARTER_KIND = {"ask": "question", "joke": "joke", "story": "story", "warn": "warning", "complain": "complaint",
                "greet": "greeting", "banter": "banter"}
TIME = {"dawn": "morning", "morning": "morning", "day": "day", "evening": "evening", "night": "night",
        "late_night": "late_night"}
CONTEXT = {"open_road": "moving", "parked": "stopped", "stopped_traffic": "jam", "slow_traffic": "jam",
           "rural": "remote", "near_city": "in_city", "city": "in_city", "truck_stop": "stopped", "scale": "scale"}
WEATHER = {"rain": "rain", "storm": "rain", "snow": "winter", "fog": "fog", "wind": "wind", "overcast": "overcast",
           "heat": "hot", "hot": "hot", "cold": "cold"}
REGION = {"midwest": "midwest", "central_plains": "plains", "northern_plains": "plains", "texas_gulf": "texas",
          "east": "northeast", "northeast": "northeast", "south": "south", "southeast": "south", "mountain": "rockies",
          "rockies": "rockies", "southwest": "southwest", "west_coast": "california", "california": "california",
          "pacific_northwest": "pacific_northwest", "canada": "canada", "alaska": "alaska"}
PACE = {"slow": "slow", "fast": "quick", "quick": "quick"}


def alts(values, table) -> list[str | None]:
    """An OR-list mapped to app tags; None = no condition. Unknown values drop out."""
    out = []
    for v in values or ["any"]:
        if v in ("any", "", None):
            return [None]
        t = table.get(str(v).lower())
        if t and t not in out:
            out.append(t)
    return out or [None]


APP_EVENTS = {   # event -> (kind, requires, provides, response_probability)
    "react.cutoff": ("cutoff", [], ["cut_off"], 0.1), "react.highbeam": ("highbeam", [], ["high_beams"], 0.1),
    "ack.report": ("ack", ["driver_report"], [], 0.0), "answer.weather_remark": ("answer", ["weather_remark"], [], 0.1),
    "warn.wx_rain": ("wx_warn", [], [], 0.0), "warn.wx_storm": ("wx_warn", [], [], 0.0),
    "warn.wx_snow": ("wx_warn", [], [], 0.0),
}
BRANDS = {"volvo", "peterbilt", "kenworth", "freightliner", "mack", "international", "westernstar"}


def app_rows(x: dict) -> list[dict]:
    spec = APP_EVENTS.get(str(x.get("event") or "").lower())
    if spec is None:
        return []
    kind, req, prov, p = spec
    brand = str(x.get("brand") or "").lower().replace(" ", "")
    out = []
    for i, t in enumerate(alts(x.get("time"), TIME)):
        when = [w for w in (t, "brand_" + brand if brand in BRANDS else None) if w]
        out.append({"asset_id": x["id"] if i == 0 else f"{x['id']}~{i}", "character_id": x["char"],
                    "semantic_event": x["event"].lower(), "kind": kind, "text": x["text"], "requires": "|".join(req),
                    "provides": "|".join(prov), "response_probability": p, "when": "|".join(when),
                    "mood": x.get("emotion") or "", "nsfw": 1 if int(x.get("swear") or 0) >= 3 else 0})
    return out


def rows_for(x: dict) -> list[dict]:
    kind_src, intent, topic = x.get("kind"), x.get("intent") or "", x.get("topic") or "general"
    if kind_src == "app":
        return app_rows(x)
    if kind_src == "starter":
        kind, req, prov = STARTER_KIND.get(intent, "statement"), [], [f"t.{topic}", f"i.{intent}", "said"]
        p = 0.75 if x.get("expects_reply") else 0.25
    elif kind_src == "standalone":
        kind, req, prov, p = "statement", [], [f"t.{topic}", "said"], 0.15
    elif kind_src == "reply":
        kind, req, prov = "answer", None, [f"t.{topic}", f"i.{intent}", "answered"]
        p = 0.4 if x.get("expects_reply") else 0.15
    elif kind_src == "ack":                       # thanks / sign-offs only after a real answer
        kind, req, prov, p = "ack", ["answered"], [], 0.0
    elif kind_src == "closer":
        kind, req, prov, p = "signoff", ["answered"], [], 0.0
    else:
        return []
    reqs = [[f"t.{t}"] for t in (x.get("reply_topics") or [topic])] if req is None else [req]
    when_alts = list(itertools.product(alts(x.get("time"), TIME), alts(x.get("context"), CONTEXT),
                                       alts(x.get("weather"), WEATHER), alts(x.get("regions"), REGION)))
    combos = list(itertools.product(reqs, when_alts))
    out = []
    for i, (r, w) in enumerate(combos):
        out.append({"asset_id": x["id"] if i == 0 else f"{x['id']}~{i}", "character_id": x["char"],
                    "semantic_event": f"{kind}.{topic}", "kind": kind, "text": x["text"],
                    "requires": "|".join(r), "provides": "|".join(prov), "response_probability": p,
                    "when": "|".join(t for t in w if t), "mood": x.get("emotion") or "",
                    "nsfw": 1 if int(x.get("swear") or 0) >= 3 else 0})
    return out


def _write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    tmp = path.with_suffix(".tmp")                # the running app must never read half a file
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fields)
        w.writeheader()
        w.writerows(rows)
    tmp.replace(path)


def sync(src: Path | str = DEFAULT_SRC, lib: Path | str = DEFAULT_LIB) -> dict:
    """Bring the NAS cast's recorded lines into ``lib``. Raises OSError when the NAS cannot be read."""
    src, lib = Path(src), Path(lib)
    raw = src / "out" / "raw"
    fresh = time.time() - 60                      # still being written on the NAS: next sync
    # 0.68: one directory listing (it carries size + mtime on Windows) instead of 2-3 network stat() per line - the
    # sync took about a minute at every start and starved the UI; and nothing at all when the NAS did not change
    raw_files = {e.name[:-4]: (e.stat().st_size, e.stat().st_mtime) for e in os.scandir(raw)
                 if e.name.lower().endswith(".wav") and e.is_file()}
    inbox = [src / "inbox" / "characters.jsonl"] + sorted((src / "inbox" / "lines").glob("*.jsonl"))
    sig = json.dumps([SYNC_VERSION, len(raw_files), sum(s for s, _ in raw_files.values()),
                      max((m for _, m in raw_files.values()), default=0)]
                     + [[p.name, p.stat().st_size, p.stat().st_mtime] for p in inbox])
    state_file = lib / "nas_sync.json"
    try:
        state = json.loads(state_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    if state.get("sig") == sig and (lib / "lines_nas.csv").is_file() and (lib / "characters_nas.csv").is_file():
        return {**state.get("result", {}), "copied": 0, "unchanged": True}
    voiced = {k for k, (_s, m) in raw_files.items() if m < fresh}
    chars = {}
    with open(src / "inbox" / "characters.jsonl", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                c = json.loads(line)
                if on_cb(c):                      # 2026-11-10: tachograph / navigator / dispatch / the player's
                    chars[c["id"]] = c            # driver are in the NAS cast too - never voices on channel 19
    lines = []
    for lf in sorted((src / "inbox" / "lines").glob("*.jsonl")):
        with open(lf, encoding="utf-8") as f:
            lines += [json.loads(l) for l in f if l.strip()]
    lines = [x for x in lines if x.get("id") in voiced and x.get("char") in chars]
    cast = sorted({x["char"] for x in lines})
    (lib / "audio_nas").mkdir(parents=True, exist_ok=True)
    have = {e.name[:-4]: e.stat().st_size for e in os.scandir(lib / "audio_nas") if e.name.lower().endswith(".wav")}
    copied = 0
    for x in lines:
        if have.get(x["id"]) != raw_files[x["id"]][0]:
            shutil.copyfile(raw / f"{x['id']}.wav", lib / "audio_nas" / f"{x['id']}.wav")
            copied += 1
    crow = []
    for cid in cast:
        c = chars[cid]
        v = c.get("voice") or {}
        crow.append({"character_id": cid, "name": c.get("handle") or c.get("name") or cid,
                     "sex": {"m": "male", "f": "female"}.get(str(c.get("gender")).lower(), c.get("gender") or ""),
                     "age": c.get("age") or 40, "pace": PACE.get(str(v.get("pace")).lower(), "steady"),
                     "voice_description": v.get("prompt") or "", "region": "any", "full_name": c.get("name") or "",
                     # 0.63.7: where this driver runs - the CB hears them more often there
                     "presence": "|".join(f"{k}:{float(w):g}" for k, w in (c.get("presence") or {}).items()),
                     "archetype": c.get("archetype") or ""})
    out_rows = [r for x in lines for r in rows_for(x)]
    _write_csv(lib / "characters_nas.csv",
               ["character_id", "name", "sex", "age", "pace", "voice_description", "region", "full_name", "presence",
                "archetype"], crow)
    _write_csv(lib / "lines_nas.csv", ["asset_id", "character_id", "semantic_event", "kind", "text", "requires",
                                       "provides", "response_probability", "when", "mood", "nsfw"], out_rows)
    result = {"characters": [chars[c].get("handle") or c for c in cast], "lines": len(lines), "rows": len(out_rows),
              "copied": copied}
    try:
        state_file.write_text(json.dumps({"sig": sig, "result": {k: v for k, v in result.items() if k != "copied"}}),
                              encoding="utf-8")
    except OSError:
        pass
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=DEFAULT_SRC)
    ap.add_argument("--lib", default=str(DEFAULT_LIB))
    a = ap.parse_args()
    r = sync(a.src, a.lib)
    print(f"characters: {len(r['characters'])} ({', '.join(r['characters'])})")
    print(f"recorded lines: {r['lines']} -> {r['rows']} rows; audio copied: {r['copied']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
