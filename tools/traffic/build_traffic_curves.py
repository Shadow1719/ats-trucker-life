""" (from_gpt/_traffic) -> companion/data/traffic_curves.json: the hourly shapes the app uses.

Per road kind (urban = urban_freeway, road = rural_freeway, also the E two-lane / arterial adaptations) and day kind
(weekday / saturday / sunday): 24 mean-one indices and the day factor; plus the weather demand ratios (E, from the
FHWA weather synthesis ranges); plus the trucks' weekday count curve (E). Run: py -3 tools/traffic/build_traffic_curves.py [path to _traffic]
"""
import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[2] / "companion" / "data" / "traffic_curves.json"
ROADS = {"urban": "urban_freeway", "road": "rural_freeway", "two_lane": "two_lane_rural",
         "city": "city_arterial_street", "highway": "us_state_highway"}


def main(argv=None):
    src = Path((argv or sys.argv[1:] or [r"C:\Users\Administrator\Desktop\Claude-GPT\from_gpt\REQ_048_traffic"])[0])
    v = json.loads((src / "volume.json").read_text(encoding="utf-8"))
    w = json.loads((src / "weather_effects.json").read_text(encoding="utf-8"))
    out = {"source": "GPT REQ_048 (2026-10-21): FHWA 2023 national interstate hourly shares (M) for weekday "
                     "urban / rural; weekend shapes, other roads, day and weather factors are E",
           "roads": {}, "weather": {}}
    for key, name in ROADS.items():
        r = v["road_profiles"][name]
        out["roads"][key] = {d: {"index": [round(24 * x, 4) for x in r[d]["hour_fraction"]],
                                 "day": float(r[d].get("day_factor_E") or 1.0), "status": r[d]["status"]}
                             for d in ("weekday", "saturday", "sunday")}
    for k, c in w["conditions"].items():
        out["weather"][k] = {"demand": float(c.get("demand_ratio_E") or 1.0),
                             "speed": float(c.get("target_speed_ratio_E") or 1.0)}
    # the trucks' own weekday COUNT curve (mean one): the E hourly truck share x the rural interstate traffic. The
    # share rises at night only because the cars go home - the trucks themselves are fewer at night (0.53-0.58 at
    # 00-04, 1.34-1.39 at 08-14). The research's synthetic truck curve is the same on every road class.
    r = v["road_profiles"]["rural_freeway"]["weekday"]["hour_fraction"]
    share = v["truck_share"]["hourly_by_road"]["rural_freeway"]["weekday"]["hourly_fraction"]
    count = [s * t for s, t in zip(share, r)]
    out["trucks"] = {"weekday": {"index": [round(24 * c / sum(count), 4) for c in count], "status": "E"}}
    OUT.write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    print(OUT, OUT.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
