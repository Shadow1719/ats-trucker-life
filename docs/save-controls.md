# Save Controls — status

Tracks the architecture issue's "Save Debug Controls" requirements, and issue #16's
"SAVE WRITE POC" follow-up, against what is actually implemented in this repository.

## What exists today

- **Read-only save inspection**: `tools/scs-save-inspector/` (a clean-room
  reimplementation of the useful parts of the Truck Tools source audit) resolves a
  decoded/plaintext `.sii` save's current player vehicle, accessories (with
  `data_path` and a category classification), and trailer/trailer-definition, as
  JSON. `companion/save_inspector.py` bridges this into the dashboard as
  `GET /api/save/inspect?path=<local file path>` — strictly read-only, same
  safety posture as the rest of this companion.
- **Save container format detection** (`tools/scs-save-inspector/src/
  scs_save_inspector/save_format.py`): classifies a file's container by its magic
  bytes — `SiiNunit` (plaintext, the only format that's actually parsed), `BSII`
  (binary/tokenized SII), or `ScsC` (compressed/encrypted SCS container) — and
  classifies the path itself as a profile-level `profile.sii` vs. a save-slot's
  `game.sii` from the real `profiles/<profile_id>/save/<slot_id>/game.sii` layout
  (this matches `save\autosave\game.sii`, the default-autosave-slot case). Both the
  inspector and the money actuator below refuse `BSII`/`ScsC` input with a clear
  `UnsupportedSaveFormatError` instead of silently misparsing it.
- **SAVE-001 — `money_account` actuator: read / set / add / subtract**
  (`tools/scs-save-inspector/src/scs_save_inspector/debug/money_actuator.py`):
  the hardened, real-save write path, covering every operation issue #17
  asks for. Given a save slot's `game.sii`:
  1. auto-detects the container format and refuses anything but plaintext
     `SiiNunit`;
  2. refuses to touch a `profile.sii` — `money_account` must come from a save
     slot's `game.sii`;
  3. reads the *actual current* `money_account` value from the file; with
     neither `--delta` nor `--set` passed, this is a pure read that never
     touches disk. `--delta` computes `current + delta` (add when positive,
     subtract when negative); `--set` writes an absolute amount instead.
     Both refuse a result that would take the balance negative;
  4. **always** takes a `<input>.bak` backup before writing — not optional, unlike
     the older `money_setter.py` debug tool;
  5. `--dry-run` computes and prints the exact unified diff and old/new balance
     without writing or backing up anything;
  6. writes the output **atomically** (temp file + `os.replace`, via
     `save_editor.atomic_write_text`) — a crash mid-write can never leave a
     truncated/corrupt file at `--output`;
  7. after writing, re-reads the *output file* from disk through the same parser
     and asserts the new value matches the plan — a mismatch raises instead of
     reporting a false success. Since the plaintext format is a byte-for-byte line
     replace with no lossy encode/decode step, this re-read is also the round-trip
     verification the architecture issue requires before a write path can be
     trusted;
  8. `--json` emits a single structured JSON object to stdout instead of
     human-readable text, as a service-API contract any caller (e.g. a
     Windows UI shelling out to this CLI) can parse without depending on the
     human-readable message format.

  See `tools/scs-save-inspector/README.md`'s "SAVE-001: money actuator"
  section for CLI examples, including `--set` and `--json`.
- **Isolated, explicitly-invoked debug money setter**:
  `tools/scs-save-inspector/src/scs_save_inspector/debug/money_setter.py` can set a
  save's `money_account`-shaped attribute to an absolute amount for disposable
  local test-profile setup. It requires an explicit `--input`/`--output` pair,
  refuses in-place overwrite unless opted in, and can write a `.bak` backup first
  (optional, unlike the actuator above). It is a standalone CLI, never imported by
  the inspector, the dashboard, or the money actuator.

## What is NOT implemented yet

- **Decoding `BSII` (binary) and `ScsC` (compressed/encrypted) save containers.**
  Only detection and a clear refusal/error is implemented. Actually decoding
  either format without a verified reference implementation risks silently
  producing wrong output instead of a clear error — this stays out of scope until
  such a reference is verified (see `tools/scs-save-inspector/README.md`'s
  licensing-boundary note and `THIRD_PARTY_NOTICES.md` at the repository root
  for the specific candidate upstream projects, their licenses, and exactly
  what's blocking a port: this session had no outbound network access to fetch
  and license-audit any of them, and no real `BSII`/`ScsC` fixture to validate
  a from-scratch implementation against). **This directly blocks validating the
  money actuator against a real save if that save uses the "compressed
  savegame" container.**
- **Real ATS 1.60.1.8s install validation.** This repository's automated
  environment has no ATS install, no Windows filesystem, and no network access —
  the money actuator has only been exercised against synthetic plaintext fixtures
  in `test_money_actuator.py`, never a real save. See "Real-install validation"
  below for the exact steps and why this is marked pending, not done.
- **XP / Game Time / Game Date edits.** The actuator implemented this round is
  scoped to `money_account` only, per the issue's explicit "this is the actuator
  POC" instruction. The same primitives (`save_format`, `get_attribute`/
  `set_attribute` in `debug/save_editor.py`) generalize to other numeric
  attributes, but Time/Date's `+1h`/`+1d`-style relative operations and their own
  validation rules are not implemented.
- **Teleport** stays unavailable, per the architecture issue ("unless real schema
  proves safe") — untouched this round.
- **Wiring the actuator into the companion dashboard UI.** It is a CLI/library
  only right now (`debug/money_actuator.py`); no HTTP endpoint or UI button calls
  it. Given it can mutate a real save, wiring it into an always-on dashboard needs
  its own explicit-confirmation UX design, not just a route.

## Real-install validation — exact commands and current blocker

The money actuator cannot be validated against a real save from this
repository's sandboxed environment: there is no ATS install, no Windows
filesystem, and no network access here. This is stated explicitly rather than
faked. To validate on a machine with a real ATS 1.60.1.8s install:

```powershell
# 1. Locate the autosave slot (adjust the profile id to yours):
$save = "$env:USERPROFILE\Documents\American Truck Simulator\profiles\<profile_id>\save\autosave\game.sii"

# 2. Confirm the container format first -- if this is not plaintext_sii, stop:
#    the actuator will refuse it (UnsupportedSaveFormatError), which is correct
#    behavior, not a bug to work around.
$env:PYTHONPATH = "tools/scs-save-inspector/src"
python -m scs_save_inspector $save --pretty

# 3. Preview the change -- no write, no backup:
python -m scs_save_inspector.debug.money_actuator --input $save --delta -1500 --dry-run

# 4. Apply to a copy first (recommended), then verify in-game:
python -m scs_save_inspector.debug.money_actuator `
  --input $save `
  --output "$save.debug.sii" `
  --delta -1500

# 5. To actually test in ATS: back up the profile folder yourself first, then
#    replace game.sii with the produced file (or use --allow-overwrite-input
#    directly against $save, which still takes its own separate .bak first),
#    and load the save in-game to confirm it accepts the file and shows the
#    expected balance.
```

Community modding documentation for ATS/ETS2 describes an in-game options
toggle that controls whether saves are written as plaintext `SiiNunit` or as a
compressed/encrypted container — if that is enabled on your install, `game.sii`
will detect as `ScsC` and the actuator will refuse it until decoding is
implemented. This has not been independently verified from this sandbox; check
your own save's detected format with step 2 above rather than assuming either
way.

**Until someone runs the steps above against a real save and reports the
result, real-install validation is pending — do not treat the actuator as
proven against real ATS saves.**

## Why this is safe to leave partial

The money actuator enforces every safety rule the architecture issue requires
(mandatory backup, explicit output, dry-run diff, profile.sii rejection,
non-negative balance, post-write verification) before it will report success,
and it fails closed (raises, does not write) for any container it cannot
honestly parse. What remains open — BSII/ScsC decoding, real-save validation,
dashboard wiring, and Time/XP/Date edits — is explicitly gated on either a
verified reference implementation or a real save to test against, not on
more code being written speculatively against unverified assumptions.
