"""2026-11-09: companion/data/truck_fillers.json from the research table (C:/ade/research/pumps/filler_table.json, docs/research/pumps_2026-11-09): per truck its diesel filler,
LEFT only (the maintainer: "dreapta oricum NU ne intereseaza"), in the truck's space: a value for the truck (for when the save does not say what is mounted) and one per accessory.
His dots first; "daca ai gasit pentru x sasiu cu y dimensiuni, cam toate cu aceleasi dimensiuni au cam in acelasi loc rezervorul"; checked in game with the marker (Settings).
    python tools/map/truck_fillers.py"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = Path(r"C:\ade\research\pumps\filler_table.json")
OUT = ROOT / "companion" / "data" / "truck_fillers.json"


def median(v):
    v = sorted(v)
    return v[len(v) // 2]


def main() -> int:
    table = json.loads(SRC.read_text(encoding="utf-8"))
    out = {}
    for tr, t in table.items():
        if "acc" not in t:
            continue
        acc = {k: r["diesel"]["at"] for k, r in t["acc"].items() if r["diesel"]["at"]}
        if not acc:
            continue
        pts = list(acc.values())
        marks = [r["diesel"]["at"] for r in t["acc"].values() if r["diesel"]["src"] == "mark" and r["diesel"]["at"]]
        base = marks or pts
        z = median([p[2] for p in base])
        d = min(base, key=lambda p: abs(p[2] - z))
        zs = [p[2] for p in pts]
        # the truck's value covers its whole spread, the accessories' are sharper
        zone = round(min(2.4, max(1.6, (max(zs) - min(zs)) / 2 + 1.0)), 2)
        out[tr] = {"d": [round(v, 2) for v in d], "r": zone, "acc": {k: [round(v, 2) for v in p] for k, p in acc.items()}}
    OUT.write_text(json.dumps({"version": 1, "source": "vanilla models + DLC on the sandbox, his marks, 2026-11-09", "trucks": out}, separators=(",", ":")), encoding="utf-8")
    print(len(out), "trucks ->", OUT, OUT.stat().st_size, "bytes")
    for k, v in out.items():
        print(" ", k, v["d"], "zone", v["r"], "acc", len(v["acc"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
