"""Derived triggers that ATS does not emit as gameplay events.

ATS has no "slept" or "refuel paid" gameplay event that SPF exposes, so these
are inferred from consecutive telemetry states. Every derived trigger is
marked EXPERIMENTAL in its evidence until a real capture confirms the
heuristics.

- ``time_skip``: ``game.time`` jumped forward by at least ``time_skip_min_jump``
  minutes. Always emitted (with ``recent_world_reload`` in the evidence) so a
  capture shows every jump, including ones caused by loading a save.
- ``sleep``: a ``time_skip`` of at least ``sleep_min_jump`` minutes where
  ``rest.stop`` (minutes until the next mandatory rest) went *up*, no
  ferry/train trip was reported in the last ``travel_grace`` messages
  (ferries and trains also advance game time), and no world reload/unload was
  reported in the last ``reload_grace`` messages (loading a save also moves
  the clock). Whether ATS itself fires a world reload around sleeping is
  unknown until a real capture exists; if it does, ``reload_grace`` must be
  revisited.
- ``refuel``: one trigger per refuel *episode* - fuel rising while the truck
  is stationary, closed after ``refuel_idle_messages`` messages without a rise
  or as soon as the truck moves. The existing runtime emits a candidate per
  fuel delta; rules need one trigger per stop, not one per heartbeat.

Counting is in probe messages (Trucker Life Core heartbeats at ~1 Hz), not wall-clock,
so replaying a recorded session gives identical results.

Save loading (real ATS 1.60 capture, 2026-09-30): SPF sends ``world_ready``
with game time 0, fuel 0 and rest timer 0, and the loaded values arrive about
nine heartbeats later. A fixed message window after the lifecycle event was
too short and turned the 0 -> loaded jump into a fake sleep and a fake refuel.
Now every lifecycle event (and any state with game time 0) puts the detector
into a settling state: no trigger is evaluated until a non-zero game time is
seen, and that first real state becomes the new baseline.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping


@dataclass(frozen=True)
class DerivedTrigger:
    name: str
    extra: dict[str, Any]
    evidence: dict[str, Any]


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


@dataclass
class DerivedTriggerDetector:
    time_skip_min_jump: float = 120.0
    sleep_min_jump: float = 120.0  # real sleep seen: 240 min with the rest timer reset
    travel_grace: int = 180
    reload_grace: int = 5
    refuel_noise_l: float = 0.5
    refuel_min_liters: float = 5.0
    refuel_max_speed_mps: float = 1.0
    refuel_idle_messages: int = 3

    _message_index: int = 0
    _last_travel_at: int | None = None
    _last_reload_at: int | None = None
    _refuel: dict[str, Any] | None = field(default=None)
    _settling: bool = False

    def on_event(self, event_type: str) -> None:
        if event_type in ("player.use.ferry", "player.use.train"):
            self._last_travel_at = self._message_index
        elif event_type in ("spf.world_reload", "spf.world_unloaded", "spf.world_ready"):
            self._last_reload_at = self._message_index
            self._refuel = None
            self._settling = True
        elif event_type == "spf.connected":
            # A (re)connect is not a world change, but nothing seen across a
            # telemetry gap can be trusted as a before/after pair.
            self._refuel = None
            self._settling = True

    def _recent(self, mark: int | None, window: int) -> bool:
        return mark is not None and self._message_index - mark <= window

    def on_state(self, before: Mapping[str, Any], after: Mapping[str, Any]) -> list[DerivedTrigger]:
        self._message_index += 1
        t_after = _num(after.get("game.time"))
        if self._settling or not t_after or not _num(before.get("game.time")):
            # Waiting for real values after a load/connect, or a zeroed state:
            # adopt the first state with a non-zero game time as the baseline.
            if t_after:
                self._settling = False
            return []
        out: list[DerivedTrigger] = []
        out.extend(self._time_triggers(before, after))
        out.extend(self._refuel_trigger(before, after))
        return out

    # -- time skip / sleep -------------------------------------------------

    def _time_triggers(self, before: Mapping[str, Any], after: Mapping[str, Any]) -> list[DerivedTrigger]:
        t0 = _num(before.get("game.time"))
        t1 = _num(after.get("game.time"))
        if t0 is None or t1 is None:
            return []
        jump = t1 - t0
        if jump < self.time_skip_min_jump:
            return []

        travel = self._recent(self._last_travel_at, self.travel_grace)
        reload = self._recent(self._last_reload_at, self.reload_grace)
        base = {
            "status": "EXPERIMENTAL",
            "game_time_before": t0,
            "game_time_after": t1,
            "jump_minutes": jump,
            "recent_ferry_or_train": travel,
            "recent_world_reload": reload,
        }
        out = [DerivedTrigger("time_skip", {"time_skip.minutes": jump}, dict(base))]

        r0 = _num(before.get("rest.stop"))
        r1 = _num(after.get("rest.stop"))
        evidence = dict(base, rest_stop_before=r0, rest_stop_after=r1)
        if jump < self.sleep_min_jump:
            return out
        if travel or reload:
            return out
        if r0 is None or r1 is None:
            return out  # schema-1 probe: cannot tell sleep from other skips
        if r1 <= r0:
            return out
        out.append(DerivedTrigger("sleep", {"sleep.minutes": jump}, evidence))
        return out

    # -- refuel episodes --------------------------------------------------

    def _refuel_trigger(self, before: Mapping[str, Any], after: Mapping[str, Any]) -> list[DerivedTrigger]:
        f0 = _num(before.get("truck.fuel.amount"))
        f1 = _num(after.get("truck.fuel.amount"))
        speed = _num(after.get("truck.speed"))
        moving = speed is not None and abs(speed) > self.refuel_max_speed_mps
        rising = f0 is not None and f1 is not None and (f1 - f0) > self.refuel_noise_l

        if rising and not moving:
            if self._refuel is None:
                self._refuel = {"start_fuel": f0, "liters": 0.0, "idle": 0,
                                "start_game_time": after.get("game.time")}
            self._refuel["liters"] += f1 - f0  # type: ignore[operator]
            self._refuel["idle"] = 0
            self._refuel["end_fuel"] = f1
            return []

        if self._refuel is None:
            return []
        self._refuel["idle"] += 1
        if not moving and self._refuel["idle"] < self.refuel_idle_messages:
            return []

        episode, self._refuel = self._refuel, None
        liters = float(episode["liters"])
        if liters < self.refuel_min_liters:
            return []
        evidence = {
            "status": "EXPERIMENTAL",
            "liters": liters,
            "fuel_before": episode["start_fuel"],
            "fuel_after": episode.get("end_fuel"),
            "closed_by": "movement" if moving else "idle",
            "start_game_time": episode["start_game_time"],
        }
        return [DerivedTrigger("refuel", {"refuel.liters": liters}, evidence)]
