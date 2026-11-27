"""Trucker Life Core JSON -> trigger-runtime adapter.

Trucker Life Core (tools/spf-probe/probe_plugin.cpp) sends one nested JSON object per
line, e.g. ``{"game_time": 812, "fuel": {"amount": 310.5}, "event": "heartbeat"}``.
The trigger runtime was written against TruckTel, which uses flat SCS SDK
channel names (``game.time``, ``truck.fuel.amount``) and delivers gameplay
events as objects keyed by ``"_"``. Without this adapter the SPF path never
fires a single trigger.

This module is a pure translation layer: no I/O, no ATS mutation.

Output keys are the exact SCS SDK channel / attribute ids, so SPF and TruckTel
captures share one vocabulary:

- channels: ``game.time``, ``rest.stop``, ``truck.fuel.amount``,
  ``truck.speed``, ``truck.brake.parking``, ``truck.engine.enabled``,
  ``truck.electric.enabled``, ``truck.world.placement``
- gameplay attributes: ``fine.amount``, ``fine.offence``, ``pay.amount``,
  ``revenue``, ``earned.xp``, ``cargo.damage``, ``distance.km``,
  ``delivery.time``, ``auto.park.used``, ``auto.load.used``,
  ``cancel.penalty``, ``source.name``, ``target.name``, ``source.id``,
  ``target.id``

Probe schema 1 (current dev probe) has no gameplay attributes; events still
come through, with attributes simply absent. Schema 2 adds them.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

# SCS SDK gameplay event ids (scssdk_telemetry_common_gameplay_events.h).
GAMEPLAY_EVENTS = frozenset({
    "job.delivered",
    "job.cancelled",
    "player.fined",
    "player.tollgate.paid",
    "player.use.ferry",
    "player.use.train",
})

# Probe-generated lifecycle markers. They are forwarded as events with an
# ``spf.`` prefix so they can never be mistaken for SCS gameplay events.
LIFECYCLE_EVENTS = frozenset({
    "connected",
    "world_reload",
    "world_unloaded",
    "world_ready",
})

# 0.73.72: the probe's overlay answers (a click / pick in the game) - forwarded as ``spf.<reason>`` with their data.
# the maintainer 2026-10-24: the radial menus, the pump terminal, the inventory did "nothing" - these were dropped here as
# "unrecognised", so the app never heard the pick. Every new overlay event must be listed here.
APP_EVENTS = frozenset({"foot_pick", "foot_put", "foot_fail", "foot_zone", "foot_fill", "inv", "fleet", "bank", "sleepm", "slept", "radial", "pump", "inspect", "hold", "radio3d", "spawn_result", "walk_info",
                        # 0.74.25.6 (the maintainer: "F does nothing"): the cab points, Get up / Sit down and the kitchen's
                        # pop-ups were sent by the core but dropped here - the app never knew you looked at a point
                        "kitchen", "kitchen_pick", "kitchen_mark", "windtype", "cab_state", "dialog", "quiz", "adr", "inspect_clip", "pt_wheel", "wash_aim", "walk_state", "wq_result", "phys_result",
                        "tyre_result", "fuel_result", "world_result", "rinv", "radio3d",
                        "screen_input",             # 0.74.25.32: the app page over the game - its mouse
                        "shop_door",                # 0.74.25.55: [F] Shop at a gas station shop door
                        "shop"})                    # 0.74.25.58: the shop menu's clicks

# Probe snapshot reasons that carry state only (no event semantics).
STATE_ONLY_EVENTS = frozenset({"heartbeat", "poll", "truck_constants"})

# schema-2 probe "event_data" keys -> SCS SDK attribute ids.
_EVENT_ATTRIBUTE_MAP = {
    "revenue": "revenue",
    "earned_xp": "earned.xp",
    "cargo_damage": "cargo.damage",
    "distance_km": "distance.km",
    "delivery_time": "delivery.time",
    "auto_park_used": "auto.park.used",
    "auto_load_used": "auto.load.used",
    "penalty": "cancel.penalty",
    "fine_amount": "fine.amount",
    "fine_offence": "fine.offence",
    "pay_amount": "pay.amount",
    "source_name": "source.name",
    "target_name": "target.name",
    "source_id": "source.id",
    "target_id": "target.id",
}


@dataclass(frozen=True)
class AdaptedMessage:
    """One probe line translated for the trigger runtime.

    ``telemetry`` is a flat delta suitable for ``TriggerRuntime.ingest_telemetry``
    (a ``None`` value means "channel unavailable" and removes the key).
    ``event`` is ``None`` or a TruckTel-shaped event dict with ``"_"`` = id.
    """

    telemetry: dict[str, Any]
    event: dict[str, Any] | None
    reason: str
    schema: int
    warnings: tuple[str, ...] = field(default_factory=tuple)


def _num(value: Any) -> float | int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    return None


def _flag(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value != "" else None


def adapt(payload: Mapping[str, Any]) -> AdaptedMessage:
    """Translate one decoded Trucker Life Core JSON object.

    Raises ``TypeError`` for non-mapping input; everything else degrades to
    "value unavailable" rather than guessing.
    """
    if not isinstance(payload, Mapping):
        raise TypeError("SPF payload must be a JSON object")

    warnings: list[str] = []
    schema_raw = payload.get("schema", 1)
    schema = schema_raw if isinstance(schema_raw, int) and not isinstance(schema_raw, bool) else 1

    tel: dict[str, Any] = {}
    tel["game.time"] = _num(payload.get("game_time"))

    truck = payload.get("truck") if isinstance(payload.get("truck"), Mapping) else {}
    tel["truck.id"] = _text(truck.get("id"))
    tel["truck.brand"] = _text(truck.get("brand"))
    tel["truck.name"] = _text(truck.get("name"))

    fuel = payload.get("fuel") if isinstance(payload.get("fuel"), Mapping) else {}
    tel["truck.fuel.amount"] = _num(fuel.get("amount"))
    tel["truck.fuel.capacity"] = _num(fuel.get("capacity"))

    tel["truck.odometer"] = _num(payload.get("odometer"))

    pos = payload.get("position") if isinstance(payload.get("position"), Mapping) else {}
    xyz = [_num(pos.get(axis)) for axis in ("x", "y", "z")]
    tel["truck.world.placement"] = xyz if all(v is not None for v in xyz) else None
    if "h" in pos:  # probe 0.7.3+: the heading (0..1, counter-clockwise from the game's north)
        tel["truck.heading"] = _num(pos.get("h"))

    # Schema-2 additions. Absent in schema 1 -> left out of the delta entirely
    # (not set to None), so a schema-1 probe never erases values.
    if "rest_stop" in payload:
        tel["rest.stop"] = _num(payload.get("rest_stop"))
    if "speed" in payload:
        tel["truck.speed"] = _num(payload.get("speed"))
    if "parking_brake" in payload:
        tel["truck.brake.parking"] = _flag(payload.get("parking_brake"))
    if "engine_enabled" in payload:
        tel["truck.engine.enabled"] = _flag(payload.get("engine_enabled"))
    if "electric_enabled" in payload:
        tel["truck.electric.enabled"] = _flag(payload.get("electric_enabled"))
    if "lights" in payload:  # probe 0.5.3+: high beams / blinkers (CB road rage)
        lights = payload.get("lights") if isinstance(payload.get("lights"), Mapping) else {}
        for key in ("high", "low", "left", "right"):
            tel["truck.lights." + key] = _flag(lights.get(key))
    if "wipers" in payload:  # probe 0.4.6+: wipers on, used as a rain hint by the CB radio
        tel["truck.wipers"] = _flag(payload.get("wipers"))
    world = payload.get("world")
    if isinstance(world, Mapping):  # probe 0.4.9+: temperature, weather, traffic around, day of week
        for key, target in (("temp", "world.temperature"), ("weather", "world.weather_bad"), ("bad", "world.bad_factor"),
                            ("rain", "world.rain"), ("vehicles", "world.vehicles"), ("slow", "world.vehicles_slow"),
                            ("avg_speed", "world.traffic_speed"), ("dow", "world.day_of_week"),
                            ("city_dist", "world.city_dist"), ("hard_brakes", "world.hard_brakes"),
                            ("skyvar", "world.skyvar"),            # probe 0.7.5+: the active sky variation
                            ("with_us", "world.vehicles_with_us"),    # probe 0.8.46+: traffic moving at our speed
                            # core 2026-11-10: the last counted hard brake (m/s, m/s2) - road rage's evidence
                            ("hb_from", "world.hb_from"), ("hb_to", "world.hb_to"), ("hb_acc", "world.hb_acc"),
                            ("hb_me", "world.hb_me"),
                            ("wnd_l", "cab.window_left"), ("wnd_r", "cab.window_right"),   # probe 0.8.57+: 0 shut .. 1 down
                            ("cab_out", "cab.camera_out")):           # the game's own sound parameters
            tel[target] = _num(world.get(key))
        tel["world.city"] = _text(world.get("city"))      # probe 0.5.2+: nearest city (region)
    if "cruise" in payload:  # probe 0.4.7+: cruise control speed (m/s, 0 = off)
        tel["truck.cruise"] = _num(payload.get("cruise"))
    if "input" in payload:   # probe 0.4.7+: the driver's own steering (-1..1) / throttle / brake (0..1)
        inp = payload.get("input") if isinstance(payload.get("input"), Mapping) else {}
        for k in ("steering", "throttle", "brake"):
            tel[f"truck.input.{k}"] = _num(inp.get(k))
    wear = payload.get("wear")
    if isinstance(wear, Mapping):
        for part in ("engine", "transmission", "cabin", "chassis", "wheels"):
            tel[f"truck.wear.{part}"] = _num(wear.get(part))
    if "trailer" in payload:  # probe 0.4.4+: first trailer wear + cargo damage, null without a trailer
        trl = payload.get("trailer") if isinstance(payload.get("trailer"), Mapping) else {}
        for part in ("body", "chassis", "wheels"):
            tel[f"trailer.wear.{part}"] = _num(trl.get(part))
        tel["trailer.cargo.damage"] = _num(trl.get("cargo"))
    if "job" in payload:  # probe 0.5.3+: a job in progress? (false = "Free as a wind"), null if unknown
        job = payload.get("job") if isinstance(payload.get("job"), Mapping) else {}
        tel["job.on"] = _flag(job.get("on")) if "on" in job else None
        for key in ("market", "cargo", "from", "to"):
            tel["job." + key] = job.get(key) if isinstance(job.get(key), str) else None
        tel["job.income"] = _num(job.get("income"))
        tel["job.km"] = _num(job.get("km"))
        tel["job.left"] = _num(job.get("left"))      # 0.5.4: minutes left to deliver
        tel["job.mass"] = _num(job.get("mass"))      # 0.5.14: cargo mass (kg) and id, for the bridge formula
        tel["job.cargo_id"] = job.get("cargo_id") if isinstance(job.get("cargo_id"), str) else None
    axles = payload.get("axles")
    if isinstance(axles, Mapping):  # probe 0.5.14+: axle positions (m) of the truck and the first trailer + hooks
        nums = lambda v: [float(x) for x in v if isinstance(x, (int, float))] if isinstance(v, list) else None  # noqa: E731
        tel["axles.truck"] = nums(axles.get("truck"))
        tel["axles.trailer"] = nums(axles.get("trailer"))
        tel["axles.truck_hook"] = _num(axles.get("truck_hook"))
        tel["axles.trailer_hook"] = _num(axles.get("trailer_hook"))
        tel["axles.trailers"] = _num(axles.get("trailers"))
        tel["trailer.body_type"] = axles.get("body") if isinstance(axles.get("body"), str) else None
    if "speed_limit" in payload:
        tel["truck.navigation.speed.limit"] = _num(payload.get("speed_limit"))
    road = payload.get("road")                            # 0.8.7: jolts from the road (bump_detector.hpp)
    if isinstance(road, dict):
        tel["world.bumps"] = _num(road.get("bumps"))
        tel["world.bumps_hard"] = _num(road.get("hard"))
        tel["world.bump_last"] = _num(road.get("last"))
    if "nav_distance" in payload:                         # 0.8.6: GPS to the destination (m / game s)
        tel["truck.navigation.distance"] = _num(payload.get("nav_distance"))
    if "nav_time" in payload:
        tel["truck.navigation.time"] = _num(payload.get("nav_time"))
    if "paused" in payload:
        tel["game.paused"] = _flag(payload.get("paused"))
    if "mp" in payload:  # probe 0.5.9+: "None" / "Convoy" / "TruckersMP" / "unknown" (anything but None = no writes)
        tel["game.multiplayer"] = _text(payload.get("mp"))

    bank = payload.get("bank")
    if isinstance(bank, Mapping):  # probe 0.3+: read-only bank finder (live money, phase A)
        cands = bank.get("candidates") if isinstance(bank.get("candidates"), list) else []
        tel["bank.status"] = _text(bank.get("status"))
        tel["bank.candidates"] = [
            {"addr": c.get("addr"), "money": c.get("money")} for c in cands
            if isinstance(c, Mapping) and isinstance(c.get("money"), int) and not isinstance(c.get("money"), bool)
        ]
        tel["bank.log"] = _text(bank.get("log"))
        tel["bank.count"] = bank.get("count") if isinstance(bank.get("count"), int) else len(tel["bank.candidates"])
        tel["bank.diag"] = (f"{bank.get('scanned_mb')} MB in {bank.get('scan_ms')} ms; {bank.get('filter', '')}; "
                            f"candidates={tel['bank.count']}; "
                            f"offset money_account={(bank.get('offsets') or {}).get('money_account')}")

    player = payload.get("player")
    if isinstance(player, Mapping):  # probe 0.5.9+: read-only player finder (sleep / driving time from the engine)
        tel["player.status"] = _text(player.get("status"))
        tel["player.detail"] = _text(player.get("detail"))
        for key in ("driving_time", "last_sleep_time", "since_break", "on_break"):
            tel["player." + key] = _num(player.get(key))

    paint = payload.get("paint")
    if isinstance(paint, Mapping):  # probe 0.5.12+: read-only paint finder (the truck's paint job colors)
        tel["paint.status"] = _text(paint.get("status"))
        tel["paint.detail"] = _text(paint.get("detail"))
        for key in ("base_color", "mask_r_color", "mask_g_color", "mask_b_color"):
            v = paint.get(key)
            ok = isinstance(v, list) and len(v) == 3 and all(isinstance(x, (int, float)) for x in v)
            tel["paint." + key] = [round(float(x), 3) for x in v] if ok else None

    reason_raw = payload.get("event")
    reason = reason_raw if isinstance(reason_raw, str) and reason_raw else "heartbeat"

    event: dict[str, Any] | None = None
    if reason in GAMEPLAY_EVENTS:
        event = {"_": reason}
        data = payload.get("event_data")
        if isinstance(data, Mapping):
            for key, value in data.items():
                target = _EVENT_ATTRIBUTE_MAP.get(str(key))
                if target is None:
                    warnings.append(f"unknown event_data key {key!r} for {reason}")
                    continue
                if value is not None:
                    event[target] = value
        elif data is not None:
            warnings.append(f"event_data for {reason} is not an object")
    elif reason in ("charge_result", "credit_result"):   # 0.5.14: credit_result = money into the bank
        data = payload.get("event_data")
        event = {"_": f"spf.{reason}", **(dict(data) if isinstance(data, Mapping) else {})}
    elif reason in ("cb_report", "game_action", "shop", "weigh"):  # probe 0.5.0+: a CB report key / a game trigger (weigh station); 0.5.14 weigh key
        data = payload.get("event_data")
        event = {"_": f"spf.{reason}", **(dict(data) if isinstance(data, Mapping) else {})}
    elif reason == "skip_result":  # probe 0.4.9+: the clock was (or could not be) moved forward
        data = payload.get("event_data")
        event = {"_": "spf.skip_result", **(dict(data) if isinstance(data, Mapping) else {})}
    elif reason == "traffic_result":  # probe 0.4.8+: g_traffic was (or could not be) run
        data = payload.get("event_data")
        event = {"_": "spf.traffic_result", **(dict(data) if isinstance(data, Mapping) else {})}
    elif reason == "weather_result":  # probe 0.6.0+: a WEATHER / WEATHER_RELEASE was applied or refused
        data = payload.get("event_data")
        event = {"_": "spf.weather_result", **(dict(data) if isinstance(data, Mapping) else {})}
    elif reason == "mp_status":  # probe 0.5.9+: multiplayer status changed (kill-switch on/off)
        data = payload.get("event_data")
        event = {"_": "spf.mp_status", **(dict(data) if isinstance(data, Mapping) else {})}
    elif reason in APP_EVENTS:
        data = payload.get("event_data")
        event = {"_": f"spf.{reason}", **(dict(data) if isinstance(data, Mapping) else {})}
    elif reason in LIFECYCLE_EVENTS:
        event = {"_": f"spf.{reason}"}
    elif reason not in STATE_ONLY_EVENTS:
        warnings.append(f"unrecognised probe event {reason!r}")

    return AdaptedMessage(
        telemetry=tel,
        event=event,
        reason=reason,
        schema=schema,
        warnings=tuple(warnings),
    )
