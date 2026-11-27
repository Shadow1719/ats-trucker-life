"""Weekly diesel prices from the EIA API (retail No.2 diesel by PADD region + California), cached.

The key is read from <data>/eia_api_key.txt (never stored in code). Fetched at most once a week (EIA publishes
weekly); offline or without a key the last cache is used. economy_mod uses the per-state result for fuel_price.
"""
from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path

DATA = Path(os.environ.get("LOCALAPPDATA", ".")) / "ATSDriverExpenses"
CACHE = DATA / "fuel_prices.json"
KEY_FILE = DATA / "eia_api_key.txt"
SERIES = {"1": "EMD_EPD2D_PTE_R10_DPG", "2": "EMD_EPD2D_PTE_R20_DPG", "3": "EMD_EPD2D_PTE_R30_DPG",
          "4": "EMD_EPD2D_PTE_R40_DPG", "5": "EMD_EPD2D_PTE_R50_DPG", "CA": "EMD_EPD2D_PTE_SCA_DPG"}
MAX_AGE = 7 * 24 * 3600


def cached() -> dict | None:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def fetch() -> dict:
    key = KEY_FILE.read_text(encoding="utf-8").strip()
    q = [("api_key", key), ("frequency", "weekly"), ("data[0]", "value"), ("sort[0][column]", "period"),
         ("sort[0][direction]", "desc"), ("length", "60")] + [("facets[series][]", s) for s in SERIES.values()]
    url = "https://api.eia.gov/v2/petroleum/pri/gnd/data/?" + urllib.parse.urlencode(q)
    with urllib.request.urlopen(url, timeout=20) as r:
        rows = json.loads(r.read().decode("utf-8"))["response"]["data"]
    latest = {}
    for row in rows:                                   # newest first: keep the first value of each series
        latest.setdefault(row["series"], (row["period"], float(row["value"])))
    padd = {k: latest[s][1] for k, s in SERIES.items() if s in latest}
    week = max(v[0] for v in latest.values())
    return {"fetched": time.time(), "week": week, "padd_usd_gal": padd}


def get(force: bool = False) -> dict | None:
    """The weekly prices: refreshed when older than a week (or forced), else the cache."""
    c = cached()
    if not force and c and time.time() - c.get("fetched", 0) < MAX_AGE:
        return c
    try:
        fresh = fetch()
    except Exception:  # noqa: BLE001 - offline / no key / API change: keep the last values
        return c
    CACHE.write_text(json.dumps(fresh, indent=1), encoding="utf-8")
    return fresh


def per_state(prices: dict | None, state_padd: dict) -> dict:
    """US state code -> $/gal, from the PADD values (California has its own series)."""
    if not prices:
        return {}
    padd = prices.get("padd_usd_gal") or {}
    return {code: padd[p] for code, p in state_padd.items() if p in padd}
