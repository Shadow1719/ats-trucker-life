# Live pipeline: SPF → IF/THEN/ELSE rules → save (v0.7.0-dev)

One Windows EXE (`ATSDriverExpensesCompanion.exe`, built by
`.github/workflows/companion-exe.yml`) that listens to ATS through SPFProbe,
turns gameplay into charge *intents* with declarative IF/THEN/ELSE rules, and
later applies them to a closed save through the existing save actuator v2.

```
ATS ─ SPF Framework ─ SPFProbe.dll (read-only, wire schema 2)
        │ TCP 127.0.0.1:37651, one JSON object per line
        ▼
ade listen ── spf_adapter ──► TriggerRuntime (existing evidence rules)
                          ├─► DerivedTriggerDetector (sleep / time_skip / refuel)
                          └─► RuleSet (rules.json) ──► ExpenseStore (expenses.json, pending)
                                                         │   (game closed)
ade apply --save game.sii ───────────────────────────────┘──► save_editor_v2.actuator.charge_money
```

## Capability boundary

- `listen` never opens a save and never sends input. Rules only add intents.
- `apply` is the only path that writes a save, and only through
  `save_editor_v2.actuator.charge_money` (journal, backup, atomic replace,
  staleness check, post-write verification, idempotent transaction id).
- `apply` refuses while `amtrucks.exe`/`eurotrucks2.exe` runs; if the process
  check itself fails it refuses too. The game keeps money in memory and would
  overwrite an edit made while it runs.
- Rules cannot charge `fuel` or `fines` (refused at load): ATS charges those
  itself. The companion is not a second economy engine.
- This deliberately goes beyond `docs/claude-brief.md` rules 3-4 ("no expense
  deductions / no save modification"), which date from the discovery phase and
  should be updated if this pipeline is accepted.

## Encrypted saves (ScsC) - findings from the first real run (2026-09-30)

- ATS 1.60 **keeps saves encrypted even with `uset g_save_format "2"`**. The
  setting only changes the payload *inside* the `ScsC` container to plaintext
  `SiiNunit` (checked on the user's slot "ADE test 2": 898 KB file, 9.3 MB
  payload). The game rewrote `config.cfg` on exit and kept the value.
- `companion/scs_container.py` decodes and re-encodes it: AES-256-CBC with the
  public SII key + zlib, layout from SII_Decrypt (MPL-2.0). zlib level 6
  reproduces the game's compressor exactly: an unchanged payload re-encodes
  **byte-identical** to the game's file (tested on `game.sii` and `info.sii`).
  AES is pure Python (FIPS-197 vector + cross-check vs `cryptography`), so
  nothing needs installing; `cryptography` is used only if present.
- The one unknown is the 32-byte HMAC. No standard construction reproduces
  it; the original bytes are carried over. **Whether ATS verifies it is not
  known yet** - `ade make-test-slots` exists to find out (below).
- The actuator now accepts ScsC saves with a plaintext payload (binary `BSII`
  payloads are still refused). `write_format="original"` (default) re-encrypts;
  `"plaintext"` writes unencrypted text and must be requested explicitly. The
  re-encryption IV is derived from the transaction id and source hash, so a
  retried transaction produces identical bytes and the journal's hashes hold.
- `apply` also updates `info_money_account` in `info.sii` (load-menu amount),
  in the same format; `game.sii` stays the source of truth.
- The v0.6.2 error ("bank must contain exactly one money_account; found 0")
  does not reproduce: on the decrypted real save the existing parser finds
  `economy -> bank -> money_account` directly. The likely cause was the
  previous external decoder's output, not the save structure.

### In-game results (ATS 1.60, 2026-09-30) and the resulting write path

| Test slot | Result in game |
|---|---|
| re-encrypted ScsC (ENC) | not listed; game.log: `Corrupted unit file ... Correction combination not found` on info.sii |
| plaintext, money changed (TXT) | listed, load starts, silently returns to the menu |
| plaintext, unmodified (control) | loads |
| plaintext, unrelated value changed (profit log) | loads |
| plaintext, money changed, `economy.company_check_hash` removed | **loads with the new money**; game shows "Game change detected ... unfinished deliveries were cancelled with no penalty" |

The developer console has no money command in 1.60 (`money` -> unknown command),
so there is no live path. `apply` therefore (defaults):

- writes `game.sii` and `info.sii` as **plaintext** (`write_format="plaintext"`),
- removes the single `company_check_hash` line (the game recomputes it),
- **refuses when `player.current_job` / `current_bus_job` is not null** (the
  load would cancel that delivery), also in dry-run,
- verifies the written payload equals the planned bytes exactly.

The next save the game writes is encrypted again. Computing a valid
`company_check_hash` (no warning) is open work.

### Acceptance test: does ATS load a re-encoded save?

`ade make-test-slots --save "<slot>\game.sii"` copies the slot twice into the
next free numbered slot folders, charges $100 in each through the normal
actuator path, and renames them in `info.sii`:

- **ADE test ENC** - re-encrypted ScsC (original HMAC bytes)
- **ADE test TXT** - plaintext `SiiNunit`

The source slot is never written; the actuator's backup/journal files are moved
out of the new slots so the only variable is the file format. Load both in ATS
and check: listed with the new amount, loads without error, money in game.

## Why the SPF path needed an adapter

The trigger runtime was written against TruckTel (flat SCS channel names,
events as `{"_": id, ...}`). SPFProbe sends nested JSON with `event` as a
string. Fed straight into the runtime (as `probe_dashboard.py` did), not one
trigger fired. `companion/spf_adapter.py` translates to the exact SCS SDK
channel/attribute ids, so SPF and TruckTel captures share one vocabulary.

## SPFProbe wire schema 2 (`tools/spf-probe/probe_plugin.cpp`, plugin 0.2.0)

Unchanged schema-1 fields plus: `schema`, `rest_stop` (min until mandatory
rest), `speed` (m/s), `parking_brake`, `engine_enabled`, `electric_enabled`,
`paused`, and `event_data` for SCS gameplay events (`job.delivered`,
`job.cancelled`, `player.fined`, `player.tollgate.paid`, `player.use.ferry`,
`player.use.train`) with the SPF struct fields. New lifecycle lines
`world_unloaded` / `world_ready` (SPF `OnWorldUnloaded` / `OnGameWorldReady`).
Positions are printed with 12 significant digits (was 6), non-finite floats
as `null`. Headers are now pinned to SPF-Framework `v1.2.3`, the runtime the
test package ships (the probe used to clone the default branch).

## Desktop window (default) and web UI

Double-clicking `ATSDriverExpensesCompanion.exe` (or `ade desktop`) opens a
standalone tkinter window: no browser, no server port besides the probe's
37651. It calls the same UiApi operations in-process. Logs go to
`%LOCALAPPDATA%\ATSDriverExpenses\companion.log`; the console of a
double-clicked EXE is hidden. `ade web` keeps the browser UI on
http://127.0.0.1:8765: live status, price/rule editor (validated server-side,
hot-reloaded), pending expenses, and simulate/apply on a save chosen from the
list (names from info.sii). Every POST needs a per-run token in `X-ADE-Token`
plus a matching Host/Origin, so other web pages cannot trigger an apply.
`ade cleanup-test-slots` moves acceptance-test slots ("ADE test ENC/TXT/HASH",
"ADE control…") out of the save folders.

## Commands

| Command | What it does |
|---|---|
| `listen` | SPF receiver + dashboard (http://127.0.0.1:8765) + rules; records every session under `<data>/sessions/spf-*` |
| `pending` | pending intents, total, any open batch |
| `apply --save <slot>\game.sii [--dry-run]` | charge all pending intents as one batch (game must be closed) |
| `read-money <game.sii>` | current `bank.money_account` (plaintext saves) |
| `diagnose <game.sii> [--out report.json]` | read-only: format, economy→bank chain, every line mentioning money; decodes encoded saves with the bundled scs_tool |
| `list-saves` | all `profiles`/`steam_profiles` slots with format and money, newest first |
| `validate-rules [file]` | validate a rules file |
| `replay <raw.ndjson>` | re-run a recorded session offline (temporary store unless `--store`) |
| `self-check` | verify the EXE bundle and show paths |

Data dir: `%LOCALAPPDATA%\ATSDriverExpenses` (`rules.json`, `expenses.json`,
`sessions\`). First `listen` copies `rules.example.json` there.

## Rules

See `companion/rules.example.json` and the grammar in `companion/expense_rules.py`.

```json
{"id": "sleep-daycab-motel", "on": "sleep",
 "if": {"var": "truck.cab", "eq": "daycab"},
 "then": {"charge": {"category": "motel", "amount": 89, "label": "Motel night"}},
 "else": {"charge": {"category": "shower", "amount": 12}}}
```

- Triggers: SCS gameplay events above, plus derived `sleep`, `time_skip`, `refuel`.
- Variables: any telemetry key (`truck.id`, `rest.stop`, …), `event.<attr>`
  (`event.delivery.time`, `event.pay.amount`, …), `truck.cab`, `sleep.minutes`,
  `time_skip.minutes`, `refuel.liters`.
- Operators `eq ne gt gte lt lte in exists`, combinators `all any not`.
  A comparison with a missing variable is **false** (so the `else` branch runs).
- Charges: fixed `amount`, or `min`/`max`, optional `chance`. Rolls are
  deterministic per transaction id: replaying a session never double-books.
- `truck.cab` comes from `cabs.by_truck_id` / `cabs.by_name` in the rules file
  (telemetry has no cab type). Fill it with the `truck.id` the dashboard shows.

## Derived triggers (EXPERIMENTAL until a real capture confirms them)

- `sleep`: clock jumps ≥ 120 min, `rest.stop` goes up, no ferry/train in the
  last 180 messages, no world reload/unload in the last 5 messages. Needs
  probe schema 2 (schema 1 has no rest timer, so it never reports sleep).
  Real capture: a 240-min sleep with the rest timer going 719 -> 840, and **no**
  world reload around it.
- Save loading: SPF sends `world_ready` with game time, fuel and rest timer all
  0; real values arrive ~9 heartbeats later. After any lifecycle event (and
  for any state with game time 0) the detector waits for real values and takes
  them as a new baseline. Before this fix the first real session produced a
  fake sleep and a fake refuel on load.
- `time_skip`: every clock jump ≥ 120 min, with evidence flags.
- `refuel`: one trigger per stop (fuel rising while stationary, closed after 3
  idle messages or on movement), ≥ 5 L.

## Apply semantics

- One batch per `apply`: id `ade-<sha256(sorted intent ids)>`, amount
  `round_half_up(sum cents / 100)` dollars. Totals under $0.50 stay pending.
- The batch is recorded before charging. After a crash or a locked file the
  same batch (same id, same amount) is retried first; if the actuator journal
  already shows it committed, the store is just updated. Money is never
  charged twice.
- Insufficient money: the actuator refuses, the batch stays open and is
  retried on the next `apply` (e.g. after a delivery). There is no partial or
  debt handling yet.
- The actuator writes `game.sii.<batch>.bak` (full copy) and
  `game.sii.ats-expenses-ledger.json` next to the save.

## Verification status

Verified in the development sandbox (Linux), not on a real ATS install:

- 80 new unit tests pass; the full `discover -s companion` suite has exactly
  the 8 failures that already existed on dev (listed below), no new ones.
- The fixed actuator test and the whole actuator suite pass.
- `probe_plugin.cpp` compiles against SPF v1.2.3 headers with g++ and
  cross-compiles to a Windows DLL with MinGW (same 2 warnings as before). The
  CMake build clones v1.2.3 and builds.
- The real probe code, driven by a fake SPF host
  (`tools/spf-probe/test/fake_host.cpp`), emits 23 lines, all valid JSON,
  attributes and escaping correct (`companion/fixtures/`, CI job `probe-contract`).
- A PyInstaller onefile build (Linux) of `ade`: `self-check`, `replay`,
  `apply` (charged 1000 → 968), and `listen` fed by the probe over TCP (23
  messages, 2 intents, dashboard serving, clean shutdown on SIGINT with summary).

Verified on the user's PC (ATS 1.60, Windows, Python 3.14.7, run from source):
SPFProbe 0.2.0 (MinGW-w64 build) loads in ATS, connects, and sends schema-2
data; sleep, refuel and `job.delivered` (with revenue/delivery_time/distance)
reach the rules; charge intents land in the store. Replaying both recorded
sessions reproduces the same intents and ids. Also run: the full suite on
Python 3.14.7 without `cryptography` (same 8 pre-existing failures only).

Not verified: ATS loading a save re-encoded or rewritten by this tool
(acceptance test pending), ATS ignoring the extra files `apply` leaves in the
slot folder, the MSVC build and the PyInstaller EXE on Windows.

## Known gaps / decisions for the project

- ATS verifying the ScsC HMAC is unknown until the acceptance test is run.
- Loading an older save after expenses were recorded: intents from the
  abandoned timeline stay pending and will be charged. Not handled yet.
- `steam_profiles`: Steam Cloud may re-sync an edited save; untested.
- Five save-writing implementations exist (`tools/save-editor`,
  `save_editor_functional`, `save_editor_v2`, `scs-save-inspector/debug/*`).
  This pipeline uses only `save_editor_v2`. `scs-save-inspector`'s
  `money_actuator` defaults to unit type `economy`; TS-SE-Tool (`Bank.cs`)
  shows `money_account` lives in `bank`.
- Pre-existing (not changed here): `trigger_actions.record_fine` stores
  `fine.amount` (dollars) as cents (a $450 fine becomes 450 cents, pinned by
  `test_trigger_actions`). It is evidence only and never charged.
- Pre-existing test failures on dev: 5 in `test_event_evidence`, 2 in
  `save_editor_functional/test_editor` (`Document.set_money_account` missing),
  1 in `test_living_expenses`, 1 in `scs-save-inspector` `test_inspector`.

## First real test (needs the dev CI artifacts)

1. **Saves (independent of this patch).** Back up the whole profile folder.
   Copy the save that failed in v0.6.2. Close ATS, set
   `uset g_save_format "2"` in `Documents\American Truck Simulator\config.cfg`,
   load that save, make a new manual save, note the money shown, exit.
   Run `ATSDriverExpensesCompanion.exe diagnose "<slot>\game.sii" --out diag-<name>.json`
   on both slots.
2. **Probe.** Install `SPFProbe-TestPackage-windows-x64` (plugin 0.2.0) with
   `install_spf_probe.ps1`.
3. **Live session.** `ATSDriverExpensesCompanion.exe listen`, start ATS, load
   the plaintext save. Put the `truck.id` from the dashboard into
   `cabs.by_truck_id` in `%LOCALAPPDATA%\ATSDriverExpenses\rules.json` (restart
   `listen` after editing). Drive: refuel once, sleep once, deliver a job, pay a
   toll if one comes naturally. Make a **manual save** (it is written as
   plaintext now), exit ATS, then Ctrl+C `listen`. Zip the session folder.
4. **Apply.** With ATS closed: `ATSDriverExpensesCompanion.exe pending`, then
   `apply --save "<manual save slot>\game.sii" --dry-run`, then the same without
   `--dry-run`. Start ATS, load that slot, and check the money equals
   `money_after`.

## Live money (SPF reflection), cab detection, tachograph (Oct 2026)

- **Bank finder (probe 0.3+, read-only):** `Reflection_GetAttributeOffset("bank", …)` gives
  every bank field offset (ATS 1.60: `money_account`=16, `loan_limit`=88, …). The probe
  scans private RW memory for objects with a game-image vtable and plausible, non-zero
  bank fields, then confirms the real bank when a fine/toll/ferry/train/delivery
  moves exactly one candidate by the event's exact amount. Confirmed in game.
- **Live charge (probe 0.4+):** `CHARGE <id> <dollars> <expected>` from the app; written
  only when confirmed, compare-and-set on the current money, never below zero,
  read back, each id once per game run. `LiveCharger` sends one pending expense at a
  time and marks it `live_sending` before sending, so a crash never re-sends it
  automatically. Confirmed in game with a $1 test (3098 → 3097).
- **Cab detection:** the newest save whose info.sii time lies in the last 6 game
  hours (load or autosave) → own/assigned truck → cabin accessory, or quick job →
  `company_truck` preset. Unambiguous names are classified; others are mapped once
  by the user (`cabs.by_cabin_key`). Priority: user mapping > auto > per truck > default.
- **Native tachograph** (`companion/tachograph.py`, replaces the third-party Simple
  Tachograph): driving = game clock advancing by a normal tick while moving > 0.5 m/s;
  everything else, including sleep/ferry jumps, is rest; daily rest (600 min) and the
  34 h restart (2040 min) reset day/week; week and two weeks are rolling windows; an
  older save loaded (clock going back) drops the later driving. Limits editable with
  USA/EU presets, speed warning from the road limit (probe 0.4.2 `speed_limit`), state
  kept in `<data>/tachograph.json`.
- **UI 0.12:** ATS-styled window (charcoal panels, gold active tab, slate buttons), English by
  default with Romanian optional; tabs LIVE (status chips, cards, vehicle diagnostics with
  probe 0.4.3 wear + engine/transmission/chassis/cabin from the save, tachograph), LOGS
  (events, pending, diagnostics, export), SETTINGS (general, current truck only, prices with
  "Restore defaults" keeping cabin choices, tachograph incl. global hotkey, default `),
  SAVE EDITOR (`companion/save_fields.py`: money, XP, ADR bitmask and 0-6 skills; plaintext
  + check-hash removal, refused with an active delivery, backup + verify) and pending
  expenses → save. Seen trucks go to `<data>/trucks_seen.csv`, not into the UI.
