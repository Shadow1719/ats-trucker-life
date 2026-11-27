# SCS Save Inspector

Standalone, read-only SCS/ATS/ETS2 save-structure inspector derived from the Truck Tools source audit, but implemented independently.

## Purpose

This tool extracts the parts of the Truck Tools architecture that are useful for our project:

- current player vehicle resolution;
- truck identity;
- truck accessory IDs;
- accessory `data_path` resolution;
- accessory classification by SCS definition path;
- current trailer resolution;
- trailer definition/accessory resolution;
- machine-readable JSON output for later catalog/generator work.

The inspector itself deliberately does **not** include Truck Tools' unrelated features such as fuel mutation, teleportation, license-plate editing, UI, or account logic. A minimal, explicitly opt-in money editor is preserved under `debug/` for local test-profile setup only, and a separate, hardened `debug/money_actuator.py` implements the real-save "SAVE WRITE POC" — see [Debug-only save editor](#debug-only-save-editor) and [SAVE WRITE POC: money actuator](#save-write-poc-money-actuator) below. Nothing under `debug/` is imported by the inspector, the production companion, or the runtime.

## Important licensing boundary

Truck Tools is GPL-3.0. This implementation is a clean-room reimplementation of the documented data relationships and behavior needed by ATS Driver Expenses; it does not copy Truck Tools source code or bundle its UI/binaries.

No third-party decryptor DLL is bundled here. The current reader accepts decoded/plain SII text. Encrypted-save support is a separate adapter and must be added only after the relevant dependency/license/ABI is verified.

## Layout

This package lives under `src/scs_save_inspector/` (not directly under this
hyphenated `tools/scs-save-inspector/` directory) because Python's `-m`
module invocation requires a dotted path made of valid identifiers, and
`scs-save-inspector` (with a hyphen) is not one.

## Usage

From the repository root, with `tools/scs-save-inspector/src` on `PYTHONPATH`:

```powershell
$env:PYTHONPATH = "tools/scs-save-inspector/src"
python -m scs_save_inspector path\to\game.sii --pretty
```

For a JSON file:

```powershell
python -m scs_save_inspector save.sii --output inspection.json
```

The input may be a plaintext/decoded SII save. The inspector never writes to the input.

`companion/save_inspector.py` wires the same read-only `SiiInspector` into the companion dashboard (`GET /api/save/inspect?path=...`) without needing `PYTHONPATH` set manually.

## Container format detection (SiiN / BSII / ScsC)

`save_format.py` classifies a file's container by magic bytes before anything tries to parse it as text:

- `SiiNunit` — plaintext, human-readable. The only format actually parsed today.
- `BSII` — binary (tokenized) SII.
- `ScsC` — SCS's compressed/encrypted save container.

`SiiInspector.from_file()` and every `debug/` write path raise a clear `UnsupportedSaveFormatError` (a `ValueError` subclass) for `BSII`/`ScsC` input instead of silently misparsing it or producing an opaque `UnicodeDecodeError`. `save_format.classify_save_path()` also distinguishes a profile-level `profile.sii` from a save-slot's `game.sii` (`profiles/<id>/save/<slot>/game.sii`) from the path shape alone — money and other in-progress save state live only in `game.sii`.

Decoding `BSII`/`ScsC` payloads is still not implemented; see the "SAVE WRITE POC" section below for exactly what that blocks.

## Output

The result contains:

- parser metadata;
- current player vehicle;
- resolved truck unit;
- accessory list with IDs, category and `data_path`;
- trailer and trailer definition when present;
- warnings when the save does not expose enough information.

Example:

```json
{
  "vehicle": {
    "id": "_nameless.123",
    "unit_type": "vehicle",
    "truck_id": "...",
    "accessories": [
      {
        "id": "...",
        "category": "cabin",
        "data_path": "/def/vehicle/truck/volvo.vnl/cabin/..."
      }
    ]
  }
}
```

## Debug-only save editor

`debug/save_editor.py` and `debug/money_setter.py` are **DEBUG ONLY** utilities for local test workflows: creating a disposable test profile / save with enough money to buy a truck, so cabin/truck/accessory/runtime discovery work doesn't require manual save editing outside the repo. They are not part of the production companion/runtime and are never imported by the read-only inspector.

Safety rules:

- an explicit `--input` save and an explicit `--output` path are always required; there is **no implicit in-place mutation**;
- writing `--output` back over `--input` is refused unless `--allow-overwrite-input` is also passed;
- pass `--backup` to write a `<input>.bak` copy before any write;
- every run prints a `DEBUG ONLY` warning to stderr.

Example, from the repository root:

```powershell
$env:PYTHONPATH = "tools/scs-save-inspector/src"
python -m scs_save_inspector.debug.money_setter `
  --input test-profile\save\game.sii `
  --output test-profile\save\game.debug.sii `
  --amount 500000 `
  --backup
```

Never point this at your real profile's save unless you explicitly intend to overwrite it and have a backup.

## SAVE-001: money actuator (read / set / add / subtract)

`debug/money_actuator.py` is the primary, hardened actuator for issue #16's "SAVE WRITE POC" and issue #17's "SAVE-001": reading `money_account` from a real save slot's `game.sii`, and applying either a signed delta (`--delta`, add when positive / subtract when negative) or an absolute amount (`--set`), and proving the write actually landed. It reuses `save_editor.py`'s attribute primitives and adds:

- **auto format detection** — refuses anything but plaintext `SiiNunit` (see above);
- **profile.sii rejection** — refuses to touch a path `save_format.classify_save_path()` recognizes as a profile-level `profile.sii`;
- **read, set, add, subtract, all from the real current value** — reads the current `money_account` from the file itself; `--delta N` computes `current + N` (negative `N` subtracts), `--set N` sets the absolute amount; both refuse a result that would go negative. Passing neither flag is a pure read: prints the current balance and touches nothing on disk;
- **mandatory backup** — every write takes a `<input>.bak` copy first; there is no flag to skip it (unlike `money_setter.py`'s optional `--backup`);
- **dry-run diff** — `--dry-run` computes and prints the exact unified diff and old/new balance without writing or backing up anything;
- **atomic write** — the output file is written via a temp-file-then-`os.replace` (`save_editor.atomic_write_text`), so a crash mid-write can never leave a truncated/corrupt file at `--output`;
- **post-write round-trip verification** — after writing, the *output file* is re-read from disk through the same parser and the new value is asserted to match the plan; a mismatch raises instead of reporting a false success;
- **`--json`** — emit a single JSON object to stdout instead of human-readable text, for a service/UI caller to parse (see below).

```powershell
$env:PYTHONPATH = "tools/scs-save-inspector/src"

# Read-only: prints the current balance, touches nothing on disk.
python -m scs_save_inspector.debug.money_actuator `
  --input profiles\PID\save\autosave\game.sii

# Preview a delta — no write, no backup:
python -m scs_save_inspector.debug.money_actuator `
  --input profiles\PID\save\autosave\game.sii `
  --delta -1500 `
  --dry-run

# Apply a delta, with mandatory backup + round-trip verification:
python -m scs_save_inspector.debug.money_actuator `
  --input profiles\PID\save\autosave\game.sii `
  --output profiles\PID\save\autosave\game.debug.sii `
  --delta -1500

# Set an absolute amount instead of a delta:
python -m scs_save_inspector.debug.money_actuator `
  --input profiles\PID\save\autosave\game.sii `
  --output profiles\PID\save\autosave\game.debug.sii `
  --set 500000

# JSON service-API mode, for a UI to shell out to and parse:
python -m scs_save_inspector.debug.money_actuator `
  --input profiles\PID\save\autosave\game.sii `
  --output profiles\PID\save\autosave\game.debug.sii `
  --delta -1500 --json
```

`--json` always emits exactly one JSON object to stdout and nothing else (the `DEBUG_WARNING` banner is suppressed in `--json` mode). Exit code is `0` on success, `2` on a refused/failed operation; on failure the object is `{"ok": false, "error": "<message>"}`, on success it includes `ok`, `operation` (`"read"`/`"set"`/`"delta"`), the resolved `balance` (unit/attribute/current value/detected format/save-slot classification), and for writes: `new_value`, `verified`, `output_path`, `backup_path`.

**What this does NOT do yet**, and why that's not faked:

- it does not decode `BSII`/`ScsC` saves — if your real `game.sii` is one of those containers, `read_money_balance`/`plan_money_delta`/`apply_money_delta`/`plan_money_set`/`apply_money_set` all raise `UnsupportedSaveFormatError` rather than guess at an unverified binary/compressed layout. See `THIRD_PARTY_NOTICES.md` at the repository root for the license-audit status of candidate upstream implementations and exactly what's blocking this;
- it has not been run against a real ATS 1.60.1.8s save in this repository's automated environment — see `docs/save-controls.md` for the exact validation steps and current blocker;
- `--unit-type economy` / `--attribute money_account` are the assumed real-save shape (matching the architecture issue's own wording), not yet confirmed against a real save's actual unit layout — pass `--unit-type`/`--attribute`/`--unit-id` explicitly if your save's economy unit differs.

## Roadmap

The next planned layer is an SCS Definition Inspector that can follow a resolved `data_path` into extracted `.sii` definition files and build a reusable cabin/chassis/interior catalog.

That catalog will then feed the generic DEF generator rather than hard-coding cabin IDs in the live telemetry code.
