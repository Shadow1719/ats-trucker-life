# Trigger Engine / IF-THEN pipeline

The live companion uses TruckTel's event stream for authoritative gameplay
events and its flat delta websocket for telemetry-derived conditions.

## Confirmed TruckTel inputs

| Signal | Key | Unit | Use |
|---|---|---:|---|
| fuel | truck.fuel.amount | L | refuel candidate |
| fuel capacity | truck.fuel.capacity | L | context |
| game time | game.time | in-game min | time-skip/reload candidate |
| truck id | truck.id | ID | truck continuity |
| speed | truck.local.velocity.linear | m/s vector | refuel stationary gate |
| event id | _ | string | gameplay event discriminator |

TruckTel documents player.fined with fine.offence and fine.amount, and
job.delivered with revenue, earned.xp, cargo.damage, distance.km,
delivery.time, auto.park.used, and auto.load.used.

## IF -> THEN rules

- EVENT player.fined -> record_fine
  - authoritative event
  - amount/offence are copied exactly when present
  - local ExpenseLedger record only
  - never edits ATS money
- EVENT job.delivered -> record_job_delivery
  - authoritative event
  - evidence only; no expense is created
- truck.fuel.amount rises by at least the configured threshold while the
  truck is stationary/unknown-speed -> confirm_refuel_payment
  - candidate only
  - no money mutation
- game.time jumps by at least the configured threshold -> classify_time_skip
  - candidate for sleep/rest classification, not sleep by itself
- game.time moves backwards -> reset_session_state
  - candidate for world/save transition handling
- fuel candidate followed by truck.engine.enabled false -> true ->
  fuel.payment_boundary.experimental
  - inspired by older SCS telemetry implementations
  - explicitly experimental, not a native TruckTel payment event
  - still no fuel charge

## Capability boundary

TriggerRuntime emits evidence and action proposals. TriggerActionDispatcher
only writes the local expense ledger. ATS save editing and gameplay input are
not reachable from this path.

Live sessions write:

- telemetry.ndjson
- events.ndjson
- triggers.ndjson
- expense_ledger.json
- session.json
- summary.json

Offline companion/evidence_inspector.py reproduces the trigger decisions and
exports triggers.ndjson for regression/audit.
