""" (from_gpt/_weather) -> companion/data/weather_hourly.json, the compact part the app uses.

Per region x month: for each event kind the start-hour weights (24) and the duration weights, plus what decides its
look (fog type / dense share / burn-off, rain intensity shares, drizzle share of wet days, mist chance), the temperature
curve and its amplitude factors; and the zone -> region map. Everything else (sources, occupancy checks) stays in the
delivery. Run: py -3 tools/weather/build_hourly_json.py <path to _weather>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[2] / "companion" / "data" / "weather_hourly.json"
KINDS = ("fog", "mist", "drizzle", "rain", "thunder", "snow", "freezing_precip")


def r4(xs):
    return [round(float(x), 4) for x in xs]


def main(argv=None) -> int:
    src = Path((argv or sys.argv[1:] or [r"C:\Users\Administrator\Desktop\Claude-GPT\from_gpt\REQ_047_weather"])[0])
    hourly = json.loads((src / "hourly.json").read_text(encoding="utf-8"))
    regions = json.loads((src / "regions.json").read_text(encoding="utf-8"))
    out = {"source": "GPT REQ_047 (2026-10-21): E = estimated timing model on REQ_017 climate normals",
           "zone_to_region": regions["zone_to_region"], "regions": {}}
    for rid, months in hourly["regions"].items():
        rows = []
        for m in months:
            row = {}
            for k in KINDS:
                e = m[k]
                d = {"p": round(float(e["day_p"]), 5), "on": r4(e["onset_pmf"]),
                     "dur": [[float(h), round(float(w), 4)] for h, w in e["duration_hours_pmf"]]}
                if k == "fog":
                    b = e.get("burnoff_E") or {}
                    d.update(type=e.get("type"), dense=float(e.get("dense_share_of_fog_events_E") or 0.25),
                             burn=r4(b.get("usual_hours_after_sunrise") or [1, 4]),
                             keep=float(b.get("persistent_event_share") or 0), sunrise=float(b.get("sunrise_reference_hour") or 6.5))
                elif k == "rain":
                    ic = e["intensity_classes_E"]
                    d.update(cls=[round(float(ic[c]["share_of_rain_hours"]), 4) for c in ("light", "moderate", "heavy")],
                             conv=round(float(e.get("convective_fraction_E") or 0), 4))
                elif k == "drizzle":
                    d.update(wet_share=float(e.get("share_of_wet_days_E") or 0), fog=float(e.get("fog_same_day_conditional_p_E") or 0))
                elif k == "thunder":
                    d.update(none=bool(e.get("practically_none_E")), severe=float(e.get("severe_share_of_thunder_events_E") or 0))
                elif k == "snow":
                    ic = e["intensity_classes_E"]
                    d.update(cls=[round(float(ic[c]["share_of_snow_hours"]), 4) for c in ("light", "moderate", "heavy")])
                row[k] = d
            t = m["temperature"]
            row["temp"] = {"min_h": round(float(t["time_of_min_hour"]), 2), "max_h": round(float(t["time_of_max_hour"]), 2),
                           "curve": r4(t["normalized_curve"]),
                           "amp": {k: float(v) for k, v in t["amplitude_factors"].items()}}
            rows.append(row)
        out["regions"][rid] = rows
    OUT.write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    print(f"{OUT}: {len(out['regions'])} regions, {len(out['zone_to_region'])} zones, {OUT.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
