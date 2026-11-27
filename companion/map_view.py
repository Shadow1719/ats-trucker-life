"""Validated map viewport saved with the application, independent of browser ports."""
import math


def clean_view(value):
    if not isinstance(value, dict):
        return None
    lat, lon, zoom = (value.get(k) for k in ("lat", "lon", "zoom"))
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in (lat, lon, zoom)):
        return None
    if not (-85.051129 <= lat <= 85.051129 and -180 <= lon <= 180 and 3 <= zoom <= 10 and int(zoom) == zoom):
        return None
    return {"lat": lat, "lon": lon, "zoom": int(zoom)}


def clean_window(value):
    if not isinstance(value, dict):
        return None
    values = [value.get(k) for k in ("x", "y", "width", "height")]
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in values):
        return None
    x, y, w, h = map(round, values)
    if not (-50000 <= x <= 50000 and -50000 <= y <= 50000 and 500 <= w <= 16000 and 400 <= h <= 16000):
        return None
    return {"x": x, "y": y, "width": w, "height": h}
