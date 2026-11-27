"""0.59: severe weather alerts, like a phone emergency alert - a loud two-tone signal, a red banner in the app, the message in game.

The alert follows the weather source the player chose (Settings > Live weather and radar map):
* live -> the official NWS alerts (api.weather.gov, free) for the truck's real place;
* app  -> what the app's climate model has coming in the next hours where the truck is: a thunderstorm, heavy snow
          or a heavy rain event, at the in-game hour (the same model that would set the game's weather);
* off  -> no alerts.
Every alert is shown once (by its id). Everything is switchable and editable, with Restore defaults.
"""
from __future__ import annotations

import io
import math
import struct
import wave
from dataclasses import dataclass, field

NWS_POINT = "https://api.weather.gov/alerts/active?point={lat},{lon}"
SEVERITY = {"Minor": 1, "Moderate": 2, "Severe": 3, "Extreme": 4, "Unknown": 0}
KINDS = ("thunderstorm", "tornado", "winter", "flood", "wind", "other")


def kind_of(event: str) -> str:
    e = (event or "").lower()
    if "tornado" in e:
        return "tornado"
    if "thunderstorm" in e:
        return "thunderstorm"
    if any(w in e for w in ("blizzard", "winter", "snow", "ice", "freez")):
        return "winter"
    if "flood" in e:
        return "flood"
    if any(w in e for w in ("wind", "fire", "red flag", "dust")):
        return "wind"
    return "other"


@dataclass
class AlertConfig:
    enabled: bool = True
    min_severity: str = "Severe"          # Moderate / Severe / Extreme (NWS); app alerts count as Severe
    warnings_only: bool = True            # NWS: warnings, not watches / advisories
    kinds: list = field(default_factory=lambda: list(KINDS))
    sound: bool = True
    volume: int = 70                      # % of the tone
    tone_seconds: float = 4.0
    banner: bool = True                   # the red banner in the app
    ingame: bool = True                   # the message as an in-game notification
    ahead_hours: float = 3.0              # app source: how far ahead (game hours)
    poll_min: float = 5.0                 # live source: real minutes between checks

    def clean(self) -> "AlertConfig":
        self.min_severity = self.min_severity if self.min_severity in ("Moderate", "Severe", "Extreme") else "Severe"
        self.kinds = [k for k in (self.kinds or []) if k in KINDS]
        self.volume = max(0, min(100, int(self.volume)))
        self.tone_seconds = max(1.0, min(10.0, float(self.tone_seconds)))
        self.ahead_hours = max(0.5, min(12.0, float(self.ahead_hours)))
        self.poll_min = max(2.0, min(60.0, float(self.poll_min)))
        return self


def from_nws(data: dict, cfg: AlertConfig) -> list[dict]:
    """NWS GeoJSON -> the alerts that pass the filters: {id, kind, event, headline, severity, ends, source}."""
    out = []
    for f in (data or {}).get("features") or []:
        p = f.get("properties") or {}
        ev = p.get("event") or ""
        if cfg.warnings_only and not ev.endswith("Warning"):
            continue
        if SEVERITY.get(p.get("severity"), 0) < SEVERITY[cfg.min_severity]:
            continue
        k = kind_of(ev)
        if k not in cfg.kinds:
            continue
        out.append({"id": p.get("id") or f.get("id") or p.get("headline"), "kind": k, "event": ev,
                    "headline": p.get("headline") or ev, "severity": p.get("severity"),
                    "ends": p.get("ends") or p.get("expires"), "area": p.get("areaDesc"), "source": "nws"})
    return out


def from_model(model, zone: str, day, hour: float, cfg: AlertConfig) -> list[dict]:
    """The app's climate model: a storm, heavy snow or heavy rain starting within ``ahead_hours`` game hours."""
    out = []
    for d, e in model.ahead(zone, day, hour, cfg.ahead_hours):
        if e.kind == "storm":
            k, ev = "thunderstorm", "Severe Thunderstorm"
        elif e.kind == "snow" and e.heavy:
            k, ev = "winter", "Heavy Snow"
        elif e.kind == "rain" and e.heavy:
            k, ev = "flood", "Heavy Rain"
        else:
            continue
        if k not in cfg.kinds or SEVERITY["Severe"] < SEVERITY[cfg.min_severity]:
            continue
        start = int(e.start) % 24
        out.append({"id": f"app/{zone}/{d.isoformat()}/{e.start:.2f}/{e.kind}", "kind": k, "event": ev,
                    "start_h": f"{start:02d}:{int(round((e.start % 1) * 60)) % 60:02d}",
                    "headline": ev, "severity": "Severe", "source": "app"})
    return out


class Watch:
    """Only what was not shown yet."""

    def __init__(self):
        self.seen: set[str] = set()

    def new(self, alerts: list[dict]) -> list[dict]:
        out = [a for a in alerts if a.get("id") and a["id"] not in self.seen]
        self.seen.update(a["id"] for a in out)
        if len(self.seen) > 500:
            self.seen = set(list(self.seen)[-200:])
        return out


def tone(seconds: float = 4.0, volume: int = 70, rate: int = 22050) -> bytes:
    """The two-tone attention signal (853 + 960 Hz together, like the US EAS / WEA), pulsing 0.5 s on / 0.1 s off."""
    n = int(seconds * rate)
    amp = 32767 * max(0, min(100, volume)) / 100 * 0.45
    frames = bytearray()
    for i in range(n):
        t = i / rate
        on = (t % 0.6) < 0.5
        fade = min(1.0, (t % 0.6) / 0.01, (0.5 - (t % 0.6)) / 0.01) if on else 0.0
        v = (math.sin(2 * math.pi * 853 * t) + math.sin(2 * math.pi * 960 * t)) * amp * max(0.0, fade)
        frames += struct.pack("<h", int(max(-32767, min(32767, v))))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    return buf.getvalue()
