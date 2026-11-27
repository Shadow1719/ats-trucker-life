"""Deterministic fixture payloads for the Event/Evidence pipeline (EVENT-001).

None of these payload shapes are confirmed against a real ATS/TruckTel
capture. They exist to exercise companion/event_evidence.py offline. Field
names (event-type key, "amount", "truck.fuel", "game.time", ...) must be
revalidated against a real recorded session (see docs/telemetry-sniffer.md)
before being treated as the production schema.
"""

from __future__ import annotations


def player_fined_event(amount: float = 250.0, reason: str = "speeding") -> dict:
    # SCS telemetry SDK gameplay event attributes (what classify_player_fined reads)
    return {"_": "player.fined", "fine.amount": amount, "fine.offence": reason}


def player_fined_event_missing_amount() -> dict:
    """A fine event whose payload never mentions an amount."""
    return {"_": "player.fined", "fine.offence": "unspecified"}


def player_fined_event_missing_all_fields() -> dict:
    """A fine event with no amount or reason field at all."""
    return {"_": "player.fined"}


def job_delivered_event(job_id: str = "job-1", income: float = 1500.0) -> dict:
    # the SDK's job.delivered carries "revenue" (no job id); job_id stays as an extra field the classifier ignores
    return {"_": "job.delivered", "job_id": job_id, "revenue": income}


def job_delivered_event_missing_income(job_id: str = "job-1") -> dict:
    return {"_": "job.delivered", "job_id": job_id}


def unrelated_event() -> dict:
    """An event that is neither player.fined nor job.delivered."""
    return {"_": "job.cancelled", "job_id": "job-2"}


def telemetry_snapshot(*, fuel: float, game_time: float, extra: dict | None = None) -> dict:
    data = {"truck.fuel": fuel, "game.time": game_time}
    if extra:
        data.update(extra)
    return data


def fuel_increase_pair(
    before_fuel: float = 40.0,
    after_fuel: float = 200.0,
    game_time: float = 1_000.0,
) -> tuple[dict, dict]:
    return (
        telemetry_snapshot(fuel=before_fuel, game_time=game_time),
        telemetry_snapshot(fuel=after_fuel, game_time=game_time + 1),
    )


def fuel_decrease_pair(
    before_fuel: float = 200.0,
    after_fuel: float = 150.0,
    game_time: float = 1_000.0,
) -> tuple[dict, dict]:
    return (
        telemetry_snapshot(fuel=before_fuel, game_time=game_time),
        telemetry_snapshot(fuel=after_fuel, game_time=game_time + 1),
    )


def time_skip_pair(
    before_time: float = 1_000.0,
    after_time: float = 1_000.0 + 8 * 3_600,
) -> tuple[dict, dict]:
    return (
        telemetry_snapshot(fuel=100.0, game_time=before_time),
        telemetry_snapshot(fuel=100.0, game_time=after_time),
    )


def world_reload_pair(
    before_time: float = 5_000.0,
    after_time: float = 120.0,
) -> tuple[dict, dict]:
    return (
        telemetry_snapshot(fuel=100.0, game_time=before_time),
        telemetry_snapshot(fuel=100.0, game_time=after_time),
    )


def normal_driving_pair(
    before_time: float = 1_000.0,
    after_time: float = 1_010.0,
    fuel: float = 100.0,
) -> tuple[dict, dict]:
    """A quiet window: small forward time delta, no fuel change."""
    return (
        telemetry_snapshot(fuel=fuel, game_time=before_time),
        telemetry_snapshot(fuel=fuel, game_time=after_time),
    )
