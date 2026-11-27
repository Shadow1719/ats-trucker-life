"""Pick the Base driver lines (~10 % of the ElevenLabs driver pack) to be re-voiced locally with Vocalis.

Every situation keeps at least one line, so Base is never silent where the full pack speaks; the needs (the most
heard) keep three. Within a category the clean takes (transcript score) of typical length win, spread over the list
for variety. Lines addressed to a person by name are left out.

    python tools/voices/pick_base_driver_lines.py [--pack <driver_voices/elevenlabs>]

Writes companion/data/base_driver_lines.json (the app's list) and tools/voices/out/base_driver_lines_vocalis.csv
(asset_id, text, tags - the input for the Vocalis batch, male and female).
"""
import argparse
import csv
import json
import os
import re
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT_JSON = ROOT / "companion" / "data" / "base_driver_lines.json"
OUT_CSV = ROOT / "tools" / "voices" / "out" / "base_driver_lines_vocalis.csv"
NEEDS = ("need_hungry", "need_thirsty", "need_sleepy", "need_stretch")
PERSONAL = re.compile(r"bogdan", re.I)


def category(key: str, entry: dict, in_cb: bool) -> str:
    if in_cb and not key.startswith("APP_DRIVER_REPORT"):
        return "cb:" + Path(entry.get("source") or key).stem          # the CB chatter batches
    return re.sub(r"_\d+$", "", key)


def quota(cat: str, n: int) -> int:
    if cat in NEEDS:
        return 3
    if cat.endswith("_max") or cat.startswith("cb:"):
        return min(n, 2)
    return max(1, round(n * 0.08))


def pick(rows: list[tuple[str, dict]], k: int) -> list[tuple[str, dict]]:
    med = statistics.median(e.get("seconds", 2.5) for _, e in rows)
    ranked = sorted(rows, key=lambda r: (-round(r[1].get("score", 0), 1), abs(r[1].get("seconds", med) - med), r[0]))
    good = ranked[:max(k, len(ranked) // 2)]                         # the better half, then spread over it
    good.sort(key=lambda r: [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", r[0])])
    step = len(good) / k
    return [good[int(i * step)] for i in range(k)]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", default=os.path.join(os.environ.get("LOCALAPPDATA", ""), "ATSDriverExpenses",
                                                   "driver_voices", "elevenlabs"))
    a = ap.parse_args()
    pack = Path(a.pack)
    man = json.loads((pack / "manifest.json").read_text(encoding="utf-8"))
    top = {p.stem for p in pack.iterdir() if p.suffix in (".wav", ".mp3")}
    cb = {p.stem for p in (pack / "cb").iterdir() if p.suffix in (".wav", ".mp3")}
    cats: dict[str, list] = {}
    for key, e in man.items():
        if key not in top and key not in cb:
            continue                                                   # in the manifest, not shipped
        if not e.get("ok", True) or PERSONAL.search(key + " " + e.get("text", "")):
            continue
        cats.setdefault(category(key, e, key in cb), []).append((key, e))
    lines = []
    for cat in sorted(cats):
        for key, e in pick(cats[cat], min(quota(cat, len(cats[cat])), len(cats[cat]))):
            lines.append({"id": key, "category": cat, "text": e["text"], "tags": e.get("tags", ""),
                          "folder": "cb" if key in cb else ""})
    total = len(top | cb)
    OUT_JSON.write_text(json.dumps({"version": 1, "of": total, "lines": lines}, indent=1, ensure_ascii=False) + "\n",
                        encoding="utf-8")
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["asset_id", "category", "text", "tags"])
        for ln in lines:
            w.writerow([ln["id"], ln["category"], ln["text"], ln["tags"]])
    print(f"{len(lines)} of {total} lines ({100 * len(lines) / total:.1f} %) in {len(cats)} categories")


if __name__ == "__main__":
    main()
