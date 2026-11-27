"""Turn 's climate CSV into companion/data/climate.json (what the app's weather model reads).

    python tools/weather/build_climate_json.py [CSV] [SOURCES_CSV] [OUT]

Per zone: country, state/province, the representative station, and 12 months of
[wet, rain, snow, thunder, fog, heavy, high_c, low_c, cloudy, clear, rho] (percent / degrees C). ``wet`` is the
authoritative wet-day union from the note (rain + snow overlap - never add them), ``rho`` the persistence prior.
"""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "docs/gpt/responses/REQ_017_weather"
FIELDS = ("wet", "rain", "snow", "thunder", "fog", "heavy", "high_c", "low_c", "cloudy", "clear", "rho")


def build(csv_path: Path, sources_path: Path) -> dict:
    zones: dict[str, dict] = {}
    for r in csv.DictReader(open(sources_path, encoding="utf-8")):
        zones[r["region"]] = {"country": r["country"], "state": r["state_province"], "scope": r["scope"],
                              "station": r["station_names"].split(";")[0].strip().title(), "months": [None] * 12}
    for r in csv.DictReader(open(csv_path, encoding="utf-8")):
        z = zones[r["region"]]
        note = r["note"]
        wet = float(re.search(r"wet_days_pct=([\d.]+)", note).group(1))
        rho = float(re.search(r"rho=([\d.]+)", note).group(1))
        z["family"] = re.search(r"family=(\w+)", note).group(1)
        row = [wet, float(r["rain_days_pct"]), float(r["snow_days_pct"]), float(r["thunder_days_pct"]),
               float(r["fog_days_pct"]), float(r["heavy_precip_days_pct"]), float(r["avg_high_c"]),
               float(r["avg_low_c"]), float(r["cloudy_days_pct"]), float(r["clear_days_pct"]), rho]
        z["months"][int(r["month"]) - 1] = row
    missing = [k for k, z in zones.items() if any(m is None for m in z["months"])]
    if missing:
        raise SystemExit(f"zones without 12 months: {missing}")
    return {"source": "GPT REQ_017 (NOAA / ECCC 1991-2020 normals + marked estimates)", "fields": FIELDS,
            "zones": zones}


def main() -> int:
    a = sys.argv[1:]
    csv_path = Path(a[0]) if a else SRC / "climate_by_region_month.csv"
    sources = Path(a[1]) if len(a) > 1 else SRC / "region_sources.csv"
    out = Path(a[2]) if len(a) > 2 else ROOT / "companion/data/climate.json"
    data = build(csv_path, sources)
    out.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    print(f"{out}: {len(data['zones'])} zones")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
