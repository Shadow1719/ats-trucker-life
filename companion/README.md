# Companion

Discovery and domain-engine layer for ATS Driver Expenses.

## Live pipeline (SPF → IF/THEN/ELSE rules → save)

`ade.py` is the single entry point built as `ATSDriverExpensesCompanion.exe`
(`listen`, `pending`, `apply`, `diagnose`, `list-saves`, `replay`, …).
Architecture, rules format, verification status and the first real-test plan:
[`docs/live-pipeline.md`](../docs/live-pipeline.md).

    python -m companion.ade listen          # from the repository root
    python -m companion.ade apply --save "<slot>\game.sii" --dry-run

## Discovery recorder

The original recorder connects to the local TruckTel WebSocket bridge and records:
1. telemetry deltas
2. gameplay events
3. errors
4. discovered keys and value types

Sniff mode is read-only with respect to the game:
- no input commands
- no save access
- no game-file modification

Default TruckTel endpoint: http://127.0.0.1:8080

Telemetry WebSocket:
 /api/ws/delta/flat?throttle=0

Event WebSocket:
 /api/ws/event

## First domain-engine iteration

`expense_engine.py` is the first runtime-independent business-logic iteration. It deliberately does not talk to ATS, save files, TruckTel, or map archives. It does not mutate any ATS save; actual money mutation is expected to live behind a separate, proven save-editor actuator that only ever applies `ExpenseLedger` totals.

It proves the accommodation state machine:

- sleeper -> rest allowed, no hotel charge
- daycab + nearby hotel/motel -> rest command allowed, charge remains pending
- daycab + no nearby accommodation -> rest denied
- unknown sleeper capability -> fail closed by default
- hotel expense is committed only after confirmed rest completion
- duplicate completion cannot duplicate the ledger transaction
- failed rest clears the pending hotel transaction

The game-control boundary is the `GameController` protocol. A later adapter can implement it with TruckTel or a project-owned SCS plugin.

### Ledger design

- **Integer-cent accounting.** `ExpenseTransaction.amount_cents` and `POI.price_cents` are always `int` cents; `dollars_to_cents()` is the one conversion point at the config/UI edge, so totals can't drift from float rounding.
- **Categories.** `ExpenseCategory` covers `fuel`, `food`, `hotel`, `motel`, `shower`, `fines`, `misc`.
- **Idempotency.** `make_transaction_id(category, game_time, poi_id, discriminator)` is a pure function of the logical event, so replaying/retrying the same event (a duplicated telemetry frame, a repeated command) always produces the same id and `ExpenseLedger.commit` collapses it into a single entry instead of erroring or double-booking.
- **Detection/ledger separation.** Detectors (e.g. `FuelPurchaseDetector`) only ever decide "did this happen"; they never write to the ledger. The only way an expense reaches the ledger is through an explicit `ExpenseEngine` method (`request_sleep`/`on_rest_completed`, `evaluate_fuel_purchase`, `charge_confirmed_expense`) that owns pricing, confirmation, and idempotency.
- **Confirmed-payment gating.** Hotel/motel charges stage as pending on `request_sleep` and only commit on `on_rest_completed`; `charge_confirmed_expense` assumes the caller has already confirmed the purchase happened (it is not itself a detector).
- **Native-economy boundary.** ATS's native economy already deducts money for fuel at the pump, so `ExpensePolicy.fuel_charged_by_companion` defaults to `False` and `evaluate_fuel_purchase` is a no-op (no ledger write) unless a setup explicitly hands fuel pricing to the companion. This is what prevents duplicate fuel charging.
- **Deterministic export.** `ExpenseLedger.export()` returns transactions sorted by `(game_time, transaction_id)`, independent of commit order, for reproducible audit output.

### Run tests

```powershell
python -m unittest companion.test_expense_engine -v
```

Run from the repository root (not from inside `companion/`) so the `companion` package resolves.

### Run the offline demo

```powershell
python -m companion.demo
```

## Design rule

Keep game-side primitives and business rules separate:

`ATS -> telemetry/control adapter -> semantic events -> expense engine -> money gateway`

The expense engine must not assume how ATS money or sleep control is implemented.
