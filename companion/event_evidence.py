"""Event evidence helpers.

Raw payloads are preserved. Direct gameplay events are authoritative event
observations; telemetry-derived changes remain candidates.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Mapping, Sequence

class _Missing:
    __slots__ = ()
    def __repr__(self): return "<missing>"
    def __eq__(self, other): return isinstance(other, _Missing)
    def __hash__(self): return hash("companion.event_evidence.MISSING")

MISSING = _Missing()
MISSING_MARKER = "<missing>"

def freeze(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType({key: freeze(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(freeze(item) for item in value)
    return value

def _to_plain(value: Any) -> Any:
    if value is MISSING: return MISSING_MARKER
    if isinstance(value, MappingProxyType): return {key: _to_plain(item) for key, item in value.items()}
    if isinstance(value, Mapping): return {key: _to_plain(item) for key, item in value.items()}
    if isinstance(value, tuple): return [_to_plain(item) for item in value]
    return value

@dataclass(frozen=True)
class StateDelta:
    key: str
    before: Any
    after: Any

def compute_state_deltas(before, after) -> tuple[StateDelta, ...]:
    if before is None or after is None: return ()
    return tuple(
        StateDelta(key=key, before=before.get(key, MISSING), after=after.get(key, MISSING))
        for key in sorted(set(before) | set(after))
        if before.get(key, MISSING) != after.get(key, MISSING)
    )

def find_delta(deltas: Sequence[StateDelta], key: str) -> StateDelta | None:
    return next((delta for delta in deltas if delta.key == key), None)

@dataclass(frozen=True)
class EvidenceWindow:
    event_type: str
    captured_at_utc: str
    raw_event: Any
    before_telemetry: Any = None
    after_telemetry: Any = None
    state_deltas: tuple[StateDelta, ...] = field(default_factory=tuple, repr=False)
    def __post_init__(self):
        object.__setattr__(self, "raw_event", freeze(self.raw_event))
        object.__setattr__(self, "before_telemetry", freeze(self.before_telemetry))
        object.__setattr__(self, "after_telemetry", freeze(self.after_telemetry))
        object.__setattr__(self, "state_deltas", compute_state_deltas(self.before_telemetry, self.after_telemetry))

def export_evidence(window: EvidenceWindow) -> dict:
    return {
        "event_type": window.event_type,
        "captured_at_utc": window.captured_at_utc,
        "raw_event": _to_plain(window.raw_event),
        "before_telemetry": _to_plain(window.before_telemetry),
        "after_telemetry": _to_plain(window.after_telemetry),
        "state_deltas": [{"key": d.key, "before": _to_plain(d.before), "after": _to_plain(d.after)} for d in window.state_deltas],
    }

@dataclass(frozen=True)
class Classification:
    label: str
    is_candidate: bool
    basis: str
    evidence: Any

def export_classification(classification: Classification) -> dict:
    return {
        "label": classification.label,
        "is_candidate": classification.is_candidate,
        "basis": classification.basis,
        "evidence": _to_plain(classification.evidence),
    }

def detect_event_type(raw_event: Mapping[str, Any], *, type_key: str = "_") -> str | None:
    for key in (type_key, "_", "event", "event.id", "event_id", "type"):
        value = raw_event.get(key, MISSING)
        if value is not MISSING and value not in (None, ""):
            return str(value)
    return None

def classify_declared_event(window: EvidenceWindow, expected_type: str, fields: Sequence[str]) -> Classification | None:
    if window.event_type != expected_type: return None
    raw = window.raw_event if isinstance(window.raw_event, Mapping) else {}
    evidence = {}
    for name in fields:
        value = raw.get(name, MISSING)
        evidence[name] = MISSING_MARKER if value is MISSING else value
        evidence[f"{name}_present"] = value is not MISSING
    return Classification(
        label=expected_type.replace(".", "_"),
        is_candidate=False,
        basis=f"raw event payload declared type {expected_type!r}",
        evidence=freeze(evidence),
    )

def classify_player_fined(window):
    return classify_declared_event(window, "player.fined", ("fine.offence", "fine.amount"))

def classify_job_delivered(window):
    return classify_declared_event(
        window, "job.delivered",
        ("revenue", "earned.xp", "cargo.damage", "distance.km", "delivery.time", "auto.park.used", "auto.load.used"),
    )

def detect_fuel_change_candidate(window, *, fuel_field):
    delta = find_delta(window.state_deltas, fuel_field)
    if delta is None or delta.before is MISSING or delta.after is MISSING: return None
    if not isinstance(delta.before, (int, float)) or not isinstance(delta.after, (int, float)): return None
    change = delta.after - delta.before
    if change == 0: return None
    return Classification(
        "fuel_change_candidate", True,
        f"telemetry field {fuel_field!r} changed; cause not asserted",
        freeze({"field": fuel_field, "before": delta.before, "after": delta.after,
                "change": change, "direction": "increase" if change > 0 else "decrease"}),
    )

def detect_time_skip_candidate(window, *, game_time_field, min_jump):
    delta = find_delta(window.state_deltas, game_time_field)
    if delta is None or delta.before is MISSING or delta.after is MISSING: return None
    if not isinstance(delta.before, (int, float)) or not isinstance(delta.after, (int, float)): return None
    jump = delta.after - delta.before
    if abs(jump) < min_jump: return None
    return Classification(
        "time_skip_candidate", True,
        f"telemetry field {game_time_field!r} jumped by {jump}, meeting/exceeding {min_jump}",
        freeze({"field": game_time_field, "before": delta.before, "after": delta.after, "jump": jump}),
    )

def detect_world_reload_candidate(window, *, game_time_field):
    delta = find_delta(window.state_deltas, game_time_field)
    if delta is None or delta.before is MISSING or delta.after is MISSING: return None
    if not isinstance(delta.before, (int, float)) or not isinstance(delta.after, (int, float)): return None
    if delta.after >= delta.before: return None
    return Classification(
        "world_reload_candidate", True,
        f"{game_time_field!r} decreased; consistent with session/save transition, not definitive",
        freeze({"field": game_time_field, "before": delta.before, "after": delta.after}),
    )

@dataclass(frozen=True)
class EvidenceRecord:
    window: EvidenceWindow
    classifications: tuple[Classification, ...]
    def export(self):
        return {"window": export_evidence(self.window),
                "classifications": [export_classification(c) for c in self.classifications]}

def build_evidence_record(raw_event, *, captured_at_utc, before_telemetry=None, after_telemetry=None,
                          type_key="_", fuel_field=None, game_time_field=None, time_skip_min_jump=None):
    event_type = detect_event_type(raw_event, type_key=type_key) or "<unknown>"
    window = EvidenceWindow(event_type, captured_at_utc, raw_event, before_telemetry, after_telemetry)
    classifications = []
    for classifier in (classify_player_fined, classify_job_delivered):
        result = classifier(window)
        if result: classifications.append(result)
    if fuel_field:
        result = detect_fuel_change_candidate(window, fuel_field=fuel_field)
        if result: classifications.append(result)
    if game_time_field:
        result = detect_world_reload_candidate(window, game_time_field=game_time_field)
        if result: classifications.append(result)
        if time_skip_min_jump is not None:
            result = detect_time_skip_candidate(window, game_time_field=game_time_field, min_jump=time_skip_min_jump)
            if result: classifications.append(result)
    return EvidenceRecord(window, tuple(classifications))
