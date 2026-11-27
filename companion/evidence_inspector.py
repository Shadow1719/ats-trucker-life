#!/usr/bin/env python3
"""Offline Event Evidence Inspector.

Reads a recorded TruckTel session and exports evidence windows plus the same
deterministic trigger decisions used by the live sniffer.
"""
from __future__ import annotations
import argparse, json
from pathlib import Path
from companion.event_evidence import build_evidence_record
from companion.trigger_runtime import TriggerEvidence, TriggerRuntime

def load_ndjson(path: Path) -> list[dict]:
    if not path.exists(): return []
    records=[]
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line=line.strip()
            if line: records.append(json.loads(line))
    return records

def nearest_telemetry(telemetry, event_ts):
    before=None; after=None
    for record in telemetry:
        if record["ts"] <= event_ts: before=record
        elif after is None:
            after=record; break
    return before, after

def inspect_session(session_dir: Path, *, type_key="_", fuel_field=None,
                    game_time_field=None, time_skip_min_jump=None):
    events=load_ndjson(session_dir/"events.ndjson")
    telemetry=load_ndjson(session_dir/"telemetry.ndjson")
    records=[]
    for entry in events:
        before, after=nearest_telemetry(telemetry, entry["ts"])
        record=build_evidence_record(
            entry.get("event", {}),
            captured_at_utc=entry["ts"],
            before_telemetry=before.get("data") if before else None,
            after_telemetry=after.get("data") if after else None,
            type_key=type_key, fuel_field=fuel_field,
            game_time_field=game_time_field,
            time_skip_min_jump=time_skip_min_jump,
        )
        records.append(record.export())
    return records

def inspect_triggers(session_dir: Path, *, refuel_min_gain_l=5.0, time_skip_min_jump=120.0):
    telemetry=load_ndjson(session_dir/"telemetry.ndjson")
    events=load_ndjson(session_dir/"events.ndjson")
    stream=([(entry.get("ts",""),"telemetry",entry.get("data",{})) for entry in telemetry] +
            [(entry.get("ts",""),"event",entry.get("event",{})) for entry in events])
    stream.sort(key=lambda item:item[0])
    output=[]
    current_ts=""

    def capture(evidence: TriggerEvidence):
        output.append({
            "trigger_ts": current_ts, "trigger_id": evidence.trigger_id,
            "source": evidence.source, "predicate": evidence.predicate,
            "result": evidence.result, "action": evidence.action,
            "capability": evidence.capability, "evidence": evidence.evidence,
            "outcome": evidence.outcome,
        })

    runtime=TriggerRuntime(
        on_trigger=capture,
        config={
            "fuel_field":"truck.fuel.amount", "game_time_field":"game.time",
            "refuel_min_gain":refuel_min_gain_l, "refuel_min_gain_l":refuel_min_gain_l,
            "time_skip_min_jump":time_skip_min_jump, "refuel_cooldown_s":0,
        },
    )
    for current_ts, source, payload in stream:
        if source=="telemetry": runtime.ingest_telemetry(payload)
        else: runtime.ingest_event(payload)
    return output

def write_ndjson(records, out: Path):
    with out.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, separators=(",", ":"), ensure_ascii=False))
            handle.write("\n")

def write_evidence(records, out: Path):
    """Backward-compatible name used by EVENT-001 callers/tests."""
    write_ndjson(records, out)

def main():
    parser=argparse.ArgumentParser(description="Offline ATS Driver Expenses evidence/trigger inspector")
    parser.add_argument("session", type=Path)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--trigger-out", type=Path, default=None)
    parser.add_argument("--type-key", default="_")
    parser.add_argument("--fuel-field", default="truck.fuel.amount")
    parser.add_argument("--game-time-field", default="game.time")
    parser.add_argument("--time-skip-min-jump", type=float, default=120.0)
    parser.add_argument("--refuel-min-gain-l", type=float, default=5.0)
    args=parser.parse_args()
    evidence_out=args.out or (args.session/"evidence.ndjson")
    trigger_out=args.trigger_out or (args.session/"triggers.ndjson")
    records=inspect_session(
        args.session, type_key=args.type_key, fuel_field=args.fuel_field,
        game_time_field=args.game_time_field, time_skip_min_jump=args.time_skip_min_jump,
    )
    triggers=inspect_triggers(
        args.session, refuel_min_gain_l=args.refuel_min_gain_l,
        time_skip_min_jump=args.time_skip_min_jump,
    )
    write_evidence(records, evidence_out)
    write_ndjson(triggers, trigger_out)
    print(f"Wrote {len(records)} evidence record(s) to {evidence_out}")
    print(f"Wrote {len(triggers)} trigger/action record(s) to {trigger_out}")

if __name__=="__main__": main()
