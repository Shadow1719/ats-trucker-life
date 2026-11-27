# Status

## VERIFIED

- Generic SII unit detection with brace-balanced blocks.
- Current player vehicle resolution through `assigned_vehicles -> player_vehicles -> vehicle`.
- Truck accessory collection from `accessories[N]` fields.
- Accessory `data_path` extraction from `vehicle_accessory` units.
- Path-based accessory classification for engine, transmission, cabin, chassis, interior, wheels and generic accessory.
- Current trailer resolution through the player's vehicle.
- Trailer definition and trailer accessory resolution.
- Read-only JSON reporting.
- Save container format detection (`SiiNunit`/`BSII`/`ScsC` magic bytes) and profile.sii-vs-game.sii path classification.
- Synthetic parser/resolver tests.
- DEBUG-ONLY, explicitly opt-in `debug/` money-setter for local test-profile setup (explicit input/output paths, no implicit in-place mutation, optional pre-write backup). Isolated from the inspector and never used by production/runtime code.
- Synthetic save-editor tests covering attribute replace/insert, ambiguous-unit rejection, in-place-overwrite refusal/opt-in, and backup creation.
- **SAVE-001 actuator** (`debug/money_actuator.py`): read, set (absolute), and delta (`+/- X`) operations on `money_account`, with format auto-detection, profile.sii rejection, mandatory backup, dry-run diff, atomic write (temp file + `os.replace`), post-write round-trip verification, and a `--json` service-API output mode for non-Python callers (all against synthetic plaintext fixtures — see PARTIAL below for the real-save gap).

## PARTIAL

- Real-world coverage across every ATS/ETS2 save variant.
- Definition-file parsing after following `data_path`.
- Multi-trailer/slave-trailer handling beyond the current primary trailer relationship.
- The money actuator's default `economy` unit type / `money_account` attribute names match the architecture issue's own wording but are not yet confirmed against a real ATS/ETS2 save's actual unit layout; use `--unit-type`/`--attribute`/`--unit-id` to target the actual unit in your save if the defaults don't match.
- Real-install validation of the money actuator against an actual ATS 1.60.1.8s `save/autosave/game.sii` — not run in this repository's automated environment (no ATS install reachable here). See `docs/save-controls.md` for the exact commands and current blocker.

## NOT EXPOSED

- Encrypted/compressed (`BSII`/`ScsC`) save decoding in this branch — detected and clearly refused, never guessed at. See `THIRD_PARTY_NOTICES.md` at the repository root for candidate upstream implementations and exactly what's blocking a port (no outbound network access this session to fetch/license-audit them, no real fixture to validate a from-scratch implementation against).
- Live game telemetry.
- SPF Framework integration.
- RenCloud shared-memory integration.
- Runtime memory access.
- SCS trigger interception.
- Expense-category/pricing rules wired to the money actuator (explicitly out of scope for this round — actuator POC only).

## Safety

The inspector (`sii_parser.py`, `inspector.py`, `__main__.py`) is read-only. It does not modify saves, money, vehicles, fuel, trailers, memory, or game input.

The `debug/` module is the sole exception, and only when explicitly invoked:

- `debug/money_setter.py` sets a save's money balance for local test-profile setup (optional backup, explicit input/output required, in-place overwrite refused by default).
- `debug/money_actuator.py` is the hardened real-save write POC: mandatory backup, dry-run diff mode that never touches disk, profile.sii rejection, and mandatory post-write round-trip verification before reporting success.

Neither is imported by the inspector, the production companion, or the runtime, and neither touches a save unless invoked directly.
