#!/usr/bin/env python3
"""ATS Driver Expenses telemetry discovery recorder.

Sniff-only. It records TruckTel telemetry/events and runs the deterministic
trigger engine in observation mode. Local expense bookkeeping is allowed;
ATS input/save mutation remains disabled.
"""
from __future__ import annotations
import argparse, asyncio, json, signal
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import websockets
from websockets.exceptions import ConnectionClosed

from companion.trigger_actions import TriggerActionDispatcher
from companion.trigger_runtime import TriggerEvidence, TriggerRuntime

try:
    import orjson
    def encode(value): return orjson.dumps(value)
except ImportError:
    def encode(value): return json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode()

def utc_now(): return datetime.now(timezone.utc).isoformat()

class Recorder:
    def __init__(self, root, *, refuel_min_gain_l=5.0, time_skip_min_jump=120.0):
        self.root = Path(root); self.root.mkdir(parents=True, exist_ok=True)
        self.session = self.root / datetime.now().strftime("%Y%m%d-%H%M%S")
        self.session.mkdir()
        self.stop_event = asyncio.Event()
        self.counts = Counter(); self.keys = Counter(); self.types = Counter(); self.events = Counter()
        self.telemetry = (self.session / "telemetry.ndjson").open("ab", buffering=0)
        self.event_file = (self.session / "events.ndjson").open("ab", buffering=0)
        self.trigger_file = (self.session / "triggers.ndjson").open("ab", buffering=0)
        self.errors = (self.session / "errors.log").open("a", encoding="utf-8")
        self.dispatcher = TriggerActionDispatcher()
        self.runtime = TriggerRuntime(
            on_trigger=self.trigger_evidence,
            on_action=self.dispatch_action,
            config={
                "fuel_field": "truck.fuel.amount",
                "game_time_field": "game.time",
                "refuel_min_gain": refuel_min_gain_l,
                "refuel_min_gain_l": refuel_min_gain_l,
                "time_skip_min_jump": time_skip_min_jump,
            },
        )
        metadata = {
            "schema": 3, "started_utc": utc_now(), "mode": "sniff-only",
            "input_enabled": False, "save_access": False,
            "trigger_engine": "observation + local-ledger actions",
            "ats_mutation": False,
            "trucktel_schema": {
                "fuel": "truck.fuel.amount", "game_time": "game.time",
                "truck_id": "truck.id", "velocity": "truck.local.velocity.linear",
                "event_type": "_",
            },
        }
        (self.session / "session.json").write_bytes(encode(metadata) + b"\n")

    def error(self, source, exc):
        self.errors.write(f"{utc_now()} [{source}] {type(exc).__name__}: {exc}\n"); self.errors.flush()

    def dispatch_action(self, request, state):
        result = self.dispatcher.dispatch(request.action, request.evidence, state)
        return {"status": result.status, "detail": result.detail, "transaction_id": result.transaction_id}

    def trigger_evidence(self, evidence: TriggerEvidence):
        self.counts["trigger_actions"] += 1
        self.trigger_file.write(encode({
            "ts": utc_now(), "trigger_id": evidence.trigger_id, "source": evidence.source,
            "predicate": evidence.predicate, "result": evidence.result,
            "action": evidence.action, "capability": evidence.capability,
            "evidence": evidence.evidence, "outcome": evidence.outcome,
        }) + b"\n")

    def telemetry_message(self, payload):
        self.counts["telemetry_messages"] += 1
        if isinstance(payload, dict):
            for key, value in payload.items():
                self.keys[str(key)] += 1; self.types[f"{key}:{type(value).__name__}"] += 1
            self.runtime.ingest_telemetry(payload)
        self.telemetry.write(encode({"ts": utc_now(), "data": payload}) + b"\n")

    def event_message(self, payload):
        self.counts["event_messages"] += 1
        if isinstance(payload, dict):
            self.events[str(payload.get("_", "<unknown>"))] += 1
            self.runtime.ingest_event(payload)
        self.event_file.write(encode({"ts": utc_now(), "event": payload}) + b"\n")

    def close(self):
        self.telemetry.close(); self.event_file.close(); self.trigger_file.close(); self.errors.close()
        (self.session / "expense_ledger.json").write_text(
            json.dumps(self.dispatcher.ledger.export(), separators=(",", ":"), ensure_ascii=False),
            encoding="utf-8",
        )
        summary = {
            "schema": 3, "ended_utc": utc_now(), "counts": dict(self.counts),
            "events": dict(self.events), "keys": dict(self.keys), "types": dict(self.types),
            "trigger_capabilities": self.runtime.capability,
            "expense_ledger_transactions": len(self.dispatcher.ledger.transactions),
        }
        (self.session / "summary.json").write_bytes(encode(summary) + b"\n")

async def sleep_or_stop(delay, stop_event):
    try: await asyncio.wait_for(stop_event.wait(), timeout=delay)
    except asyncio.TimeoutError: return

async def consume(uri, recorder, kind, reconnect_delay):
    while not recorder.stop_event.is_set():
        try:
            async with websockets.connect(uri, ping_interval=20, ping_timeout=20, max_size=None) as ws:
                recorder.counts[f"{kind}_connections"] += 1
                async for message in ws:
                    if recorder.stop_event.is_set(): break
                    try: payload = json.loads(message)
                    except Exception as exc: recorder.error(kind, exc); continue
                    if kind == "telemetry": recorder.telemetry_message(payload)
                    else: recorder.event_message(payload)
        except asyncio.CancelledError: raise
        except ConnectionClosed as exc:
            recorder.counts[f"{kind}_disconnects"] += 1; recorder.error(kind, exc)
            await sleep_or_stop(reconnect_delay, recorder.stop_event)
        except Exception as exc:
            recorder.counts[f"{kind}_errors"] += 1; recorder.error(kind, exc)
            await sleep_or_stop(reconnect_delay, recorder.stop_event)
        if not recorder.stop_event.is_set(): await sleep_or_stop(reconnect_delay, recorder.stop_event)

async def run(args):
    base = args.url.rstrip("/")
    ws_base = base.replace("https://", "wss://").replace("http://", "ws://")
    recorder = Recorder(args.output, refuel_min_gain_l=args.refuel_min_gain_l, time_skip_min_jump=args.time_skip_min_jump)
    telemetry = ws_base + "/api/ws/delta/flat?throttle=0"
    events = ws_base + "/api/ws/event"
    print("ATS Driver Expenses - SNIFF MODE")
    print("Telemetry:", telemetry); print("Events:   ", events); print("Output:   ", recorder.session)
    print("Input:    DISABLED"); print("Save:     DISABLED"); print("ATS mutation: DISABLED")
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try: loop.add_signal_handler(sig, recorder.stop_event.set)
        except NotImplementedError: pass
    tasks = [
        asyncio.create_task(consume(telemetry, recorder, "telemetry", args.reconnect_delay)),
        asyncio.create_task(consume(events, recorder, "events", args.reconnect_delay)),
    ]
    try: await recorder.stop_event.wait()
    finally:
        for task in tasks: task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        recorder.close()
    print("Session saved:", recorder.session)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument("--output", default="./sessions")
    parser.add_argument("--reconnect-delay", type=float, default=1.0)
    parser.add_argument("--refuel-min-gain-l", type=float, default=5.0)
    parser.add_argument("--time-skip-min-jump", type=float, default=120.0)
    args = parser.parse_args()
    try: asyncio.run(run(args))
    except KeyboardInterrupt: pass

if __name__ == "__main__": main()
