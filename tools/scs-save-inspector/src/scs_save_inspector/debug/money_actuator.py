"""SAVE-001: a hardened ``money_account`` actuator for a real ATS save
slot's ``game.sii`` -- read, set (absolute), and delta (+/- X) operations.

Scope: this is the primary actuator POC (issue #16 "SAVE WRITE POC",
continued under issue #17 "SAVE-001"). No expense-category/pricing logic
reads or writes through this module -- that is explicitly deferred to a
later round. This module answers one question: can we safely read and
mutate ``money_account`` on a real save and prove the write landed
correctly?

It builds on ``debug/save_editor.py``'s attribute read/replace primitives
and adds every safety/verification step a real-save write path needs:

1. **Format auto-detection.** ``money_account`` is only ever read/written
   for the plaintext ``SiiNunit`` container (via
   ``..save_format.detect_format``). ``BSII`` (binary) and ``ScsC``
   (compressed/encrypted) saves are refused with a clear
   ``UnsupportedSaveFormatError`` -- decoding either is still not
   implemented (see ``tools/scs-save-inspector/README.md`` and
   ``THIRD_PARTY_NOTICES.md`` for exactly why and what's needed), and this
   module must never guess at a binary layout it cannot verify.
2. **profile.sii rejection.** ``..save_format.classify_save_path`` is used
   to refuse any path that looks like a profile-level ``profile.sii``.
   ``money_account`` lives in a save slot's ``game.sii``
   (``profiles/<id>/save/<slot>/game.sii``), never in ``profile.sii``.
3. **Read, set, add, subtract -- all from the real current value.** The
   current integer value is always read from the file itself (never
   assumed). ``plan_money_delta``/``apply_money_delta`` compute
   ``current + delta`` (add when positive, subtract when negative);
   ``plan_money_set``/``apply_money_set`` set an absolute amount. Both
   refuse a result that would go negative before anything is written.
4. **Mandatory backup.** Unlike ``debug/save_editor.py``'s optional
   ``backup=``, every write here takes a ``<input>.bak`` copy of the input
   file first -- there is no flag to skip it. This module writes to what
   may be a real save, not just a disposable test profile.
5. **Dry-run diff.** ``plan_money_delta``/``plan_money_set`` (and
   ``--dry-run`` on the CLI) compute the exact unified diff and the
   old/new balance without touching disk at all -- no write, no backup.
6. **Atomic write.** The output file is written via
   ``save_editor.atomic_write_text`` (temp file + ``os.replace``), so a
   crash mid-write can never leave a truncated/corrupt file at
   ``output_path``.
7. **Post-write round-trip verification.** After writing, the *output
   file* is re-read from disk through the same parser and the attribute
   is asserted to hold the expected target value. A mismatch raises
   instead of returning a false "success".
8. **CLI + JSON service API.** ``main()`` supports plain-text output for
   humans and ``--json`` for programmatic callers (e.g. a Windows UI
   shelling out to this CLI and parsing a single JSON object from
   stdout) -- see the module-level ``--help`` and ``docs/save-controls.md``.

Still not done here, and not safe to fake: decoding ``BSII``/``ScsC``
saves, and validating any of this against a real ATS 1.60.1.8s save --
see ``docs/save-controls.md`` for the exact commands and the current
blocker, and ``THIRD_PARTY_NOTICES.md`` for the license-audit status of
candidate upstream implementations for that future work.
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import shutil
import sys
from dataclasses import dataclass

from ..save_format import (
    PLAINTEXT,
    SaveSlotClassification,
    UnsupportedSaveFormatError,
    classify_save_path,
    detect_format,
)
from .save_editor import SaveEditError, atomic_write_text, get_attribute, set_attribute

DEBUG_WARNING = (
    "SAVE WRITE POC: this is an actuator proof of concept for a real ATS "
    "save's game.sii. Keep the mandatory backup until the written file has "
    "been confirmed to load correctly in-game."
)


@dataclass(frozen=True)
class MoneyBalance:
    unit_id: str
    unit_type: str
    attribute: str
    current_value: int
    detected_format: str
    save_slot: SaveSlotClassification


@dataclass(frozen=True)
class MoneyEditPlan:
    balance: MoneyBalance
    delta: int
    target_value: int
    diff: str
    new_text: str
    operation: str = "delta"  # "delta" (+/- X) or "set" (absolute amount)


@dataclass(frozen=True)
class MoneyEditResult:
    plan: MoneyEditPlan
    output_path: str
    backup_path: str
    verified_value: int


def _load_and_classify(path: str) -> tuple[str, str, SaveSlotClassification]:
    """Read ``path``, detect its container format and refuse anything but
    plaintext SiiNunit, and classify profile.sii vs. a save-slot's game.sii.

    Returns ``(decoded_text, detected_format, save_slot_classification)``.
    """
    with open(path, "rb") as handle:
        raw = handle.read()

    detected = detect_format(raw)
    if detected != PLAINTEXT:
        raise UnsupportedSaveFormatError(detected, path)

    slot = classify_save_path(path)
    if slot.kind == "profile":
        raise SaveEditError(
            f"Refusing to edit {path!r}: it is a profile-level profile.sii. "
            "money_account lives in a save slot's game.sii, never profile.sii."
        )

    return raw.decode("utf-8"), detected, slot


def _balance_from_text(
    text: str,
    detected_format: str,
    save_slot: SaveSlotClassification,
    *,
    unit_type: str,
    attribute: str,
    unit_id: str | None,
) -> MoneyBalance:
    resolved_id, raw_value = get_attribute(
        text, unit_type=unit_type, attribute=attribute, unit_id=unit_id
    )
    if raw_value is None:
        raise SaveEditError(
            f"{attribute!r} not found on {unit_type} unit {resolved_id!r}."
        )
    try:
        current = int(raw_value)
    except ValueError as exc:
        raise SaveEditError(
            f"{attribute} value {raw_value!r} on {unit_type}:{resolved_id} "
            "is not a plain integer."
        ) from exc

    return MoneyBalance(
        unit_id=resolved_id,
        unit_type=unit_type,
        attribute=attribute,
        current_value=current,
        detected_format=detected_format,
        save_slot=save_slot,
    )


def read_money_balance(
    path: str,
    *,
    unit_type: str = "economy",
    attribute: str = "money_account",
    unit_id: str | None = None,
) -> MoneyBalance:
    """Auto-detect the container format, refuse profile.sii, and read the
    current integer value of ``attribute`` from a real save slot's game.sii.

    This is the read-only half of the actuator: calling this with no
    intent to write is exactly "compute/read current balance".
    """
    text, detected, slot = _load_and_classify(path)
    return _balance_from_text(
        text, detected, slot, unit_type=unit_type, attribute=attribute, unit_id=unit_id
    )


def _build_plan(
    path: str,
    text: str,
    balance: MoneyBalance,
    target: int,
    *,
    delta: int,
    operation: str,
) -> MoneyEditPlan:
    if target < 0:
        raise SaveEditError(
            f"Refusing to {operation} {balance.attribute}: would go from "
            f"{balance.current_value} to {target} (negative)."
        )

    new_text, _ = set_attribute(
        text,
        unit_type=balance.unit_type,
        attribute=balance.attribute,
        value=str(target),
        unit_id=balance.unit_id,
    )

    diff = "".join(
        difflib.unified_diff(
            text.splitlines(keepends=True),
            new_text.splitlines(keepends=True),
            fromfile=f"a/{os.path.basename(path)}",
            tofile=f"b/{os.path.basename(path)}",
        )
    )

    return MoneyEditPlan(
        balance=balance,
        delta=delta,
        target_value=target,
        diff=diff,
        new_text=new_text,
        operation=operation,
    )


def plan_money_delta(
    path: str,
    delta: int,
    *,
    unit_type: str = "economy",
    attribute: str = "money_account",
    unit_id: str | None = None,
) -> MoneyEditPlan:
    """Compute the effect of ``attribute + delta`` without writing anything.

    Refuses (``SaveEditError``) if the resulting balance would be negative.
    """
    text, detected, slot = _load_and_classify(path)
    balance = _balance_from_text(
        text, detected, slot, unit_type=unit_type, attribute=attribute, unit_id=unit_id
    )
    target = balance.current_value + delta
    return _build_plan(path, text, balance, target, delta=delta, operation="delta")


def plan_money_set(
    path: str,
    amount: int,
    *,
    unit_type: str = "economy",
    attribute: str = "money_account",
    unit_id: str | None = None,
) -> MoneyEditPlan:
    """Compute the effect of setting ``attribute`` to an absolute ``amount``
    without writing anything.

    Refuses (``SaveEditError``) if ``amount`` is negative.
    """
    if amount < 0:
        raise SaveEditError(f"Refusing to set a negative amount: {amount}.")

    text, detected, slot = _load_and_classify(path)
    balance = _balance_from_text(
        text, detected, slot, unit_type=unit_type, attribute=attribute, unit_id=unit_id
    )
    delta = amount - balance.current_value
    return _build_plan(path, text, balance, amount, delta=delta, operation="set")


def _apply_plan(
    path: str,
    plan: MoneyEditPlan,
    *,
    output_path: str,
    allow_overwrite_input: bool,
) -> MoneyEditResult:
    """Shared write path for both delta and set operations: mandatory
    backup, atomic write, and mandatory post-write round-trip verification.
    """
    if not output_path:
        raise SaveEditError("An explicit --output path is required to write a change.")

    input_abs = os.path.abspath(path)
    output_abs = os.path.abspath(output_path)
    if input_abs == output_abs and not allow_overwrite_input:
        raise SaveEditError(
            "Refusing to overwrite the input save in place. Pass a "
            "different --output path, or --allow-overwrite-input to opt in."
        )

    # Mandatory: always taken before the write, even when output == input.
    backup_path = input_abs + ".bak"
    shutil.copy2(path, backup_path)

    atomic_write_text(output_path, plan.new_text)

    verify_balance = read_money_balance(
        output_path,
        unit_type=plan.balance.unit_type,
        attribute=plan.balance.attribute,
        unit_id=plan.balance.unit_id,
    )
    if verify_balance.current_value != plan.target_value:
        raise SaveEditError(
            "Round-trip verification failed: expected "
            f"{plan.balance.attribute}={plan.target_value} after re-reading "
            f"{output_path!r}, found {verify_balance.current_value}. The "
            f"backup at {backup_path!r} is unaffected."
        )

    return MoneyEditResult(
        plan=plan,
        output_path=output_path,
        backup_path=backup_path,
        verified_value=verify_balance.current_value,
    )


def apply_money_delta(
    path: str,
    delta: int,
    *,
    output_path: str,
    allow_overwrite_input: bool = False,
    unit_type: str = "economy",
    attribute: str = "money_account",
    unit_id: str | None = None,
) -> MoneyEditResult:
    """Write ``attribute + delta`` to ``output_path``.

    Always takes a ``<path>.bak`` backup of the input before writing, writes
    atomically, and always re-reads and verifies ``output_path`` afterwards;
    raises ``SaveEditError`` if the written value doesn't match the plan
    instead of returning a false "success".
    """
    plan = plan_money_delta(
        path, delta, unit_type=unit_type, attribute=attribute, unit_id=unit_id
    )
    return _apply_plan(
        path, plan, output_path=output_path, allow_overwrite_input=allow_overwrite_input
    )


def apply_money_set(
    path: str,
    amount: int,
    *,
    output_path: str,
    allow_overwrite_input: bool = False,
    unit_type: str = "economy",
    attribute: str = "money_account",
    unit_id: str | None = None,
) -> MoneyEditResult:
    """Write an absolute ``attribute = amount`` to ``output_path``.

    Same safety guarantees as :func:`apply_money_delta`: mandatory backup,
    atomic write, mandatory post-write round-trip verification.
    """
    plan = plan_money_set(
        path, amount, unit_type=unit_type, attribute=attribute, unit_id=unit_id
    )
    return _apply_plan(
        path, plan, output_path=output_path, allow_overwrite_input=allow_overwrite_input
    )


def _balance_dict(balance: MoneyBalance) -> dict:
    return {
        "unit_type": balance.unit_type,
        "unit_id": balance.unit_id,
        "attribute": balance.attribute,
        "current_value": balance.current_value,
        "detected_format": balance.detected_format,
        "save_slot": {
            "kind": balance.save_slot.kind,
            "profile_id": balance.save_slot.profile_id,
            "slot_id": balance.save_slot.slot_id,
        },
    }


def _plan_dict(plan: MoneyEditPlan, *, dry_run: bool) -> dict:
    return {
        "ok": True,
        "operation": plan.operation,
        "dry_run": dry_run,
        "balance": _balance_dict(plan.balance),
        "delta": plan.delta,
        "old_value": plan.balance.current_value,
        "target_value": plan.target_value,
        "diff": plan.diff,
    }


def _result_dict(result: MoneyEditResult) -> dict:
    payload = _plan_dict(result.plan, dry_run=False)
    payload.update(
        {
            "new_value": result.verified_value,
            "verified": result.verified_value == result.plan.target_value,
            "output_path": result.output_path,
            "backup_path": result.backup_path,
        }
    )
    return payload


def _error_dict(exc: Exception) -> dict:
    return {"ok": False, "error": str(exc)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "SAVE WRITE POC: read, or apply a money_account +/- delta or "
            "absolute set, to a real ATS save slot's game.sii, with "
            "mandatory backup, dry-run diff, atomic write, and post-write "
            "round-trip verification."
        )
    )
    parser.add_argument("--input", required=True, help="Path to the save's game.sii")
    parser.add_argument("--output", help="Explicit output path (required unless --dry-run)")
    op_group = parser.add_mutually_exclusive_group(required=False)
    op_group.add_argument(
        "--delta",
        type=int,
        help="Signed amount to add to (or subtract from) money_account, "
        "e.g. -5000 or 12000",
    )
    op_group.add_argument(
        "--set",
        dest="set_amount",
        type=int,
        help="Absolute amount to set money_account to (must be >= 0)",
    )
    parser.add_argument("--unit-type", default="economy")
    parser.add_argument("--attribute", default="money_account")
    parser.add_argument("--unit-id", default=None)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the plan/diff only; never write or back up anything",
    )
    parser.add_argument(
        "--allow-overwrite-input",
        action="store_true",
        help="Allow --output to equal --input (refused by default)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit a single JSON object to stdout instead of human-readable "
        "text -- for programmatic callers (e.g. a Windows UI shelling out "
        "to this CLI as a service API). Exit code is still 0 on success, "
        "2 on failure; on failure the JSON object has ok=false and an "
        "error message.",
    )
    args = parser.parse_args(argv)

    if not args.json:
        print(DEBUG_WARNING, file=sys.stderr)

    try:
        if args.delta is None and args.set_amount is None:
            # No mutation requested: read-only balance report. Never
            # touches disk, regardless of --dry-run/--output.
            balance = read_money_balance(
                args.input,
                unit_type=args.unit_type,
                attribute=args.attribute,
                unit_id=args.unit_id,
            )
            if args.json:
                print(json.dumps({"ok": True, "operation": "read", **_balance_dict(balance)}))
            else:
                print(
                    f"[read] {balance.attribute} on "
                    f"{balance.unit_type}:{balance.unit_id!r} = {balance.current_value} "
                    f"(format={balance.detected_format} save_slot={balance.save_slot})"
                )
            return 0

        if args.set_amount is not None:
            plan_fn, apply_fn, amount = plan_money_set, apply_money_set, args.set_amount
        else:
            plan_fn, apply_fn, amount = plan_money_delta, apply_money_delta, args.delta

        if args.dry_run:
            plan = plan_fn(
                args.input,
                amount,
                unit_type=args.unit_type,
                attribute=args.attribute,
                unit_id=args.unit_id,
            )
            if args.json:
                print(json.dumps(_plan_dict(plan, dry_run=True)))
            else:
                print(
                    f"[dry-run/{plan.operation}] {plan.balance.attribute} on "
                    f"{plan.balance.unit_type}:{plan.balance.unit_id!r}: "
                    f"{plan.balance.current_value} -> {plan.target_value} "
                    f"(delta {plan.delta:+d}); format={plan.balance.detected_format} "
                    f"save_slot={plan.balance.save_slot}"
                )
                print(plan.diff if plan.diff else "(no textual diff)")
            return 0

        result = apply_fn(
            args.input,
            amount,
            output_path=args.output,
            allow_overwrite_input=args.allow_overwrite_input,
            unit_type=args.unit_type,
            attribute=args.attribute,
            unit_id=args.unit_id,
        )
    except (SaveEditError, ValueError, OSError) as exc:
        if args.json:
            print(json.dumps(_error_dict(exc)))
        else:
            print(f"money-actuator: {exc}", file=sys.stderr)
        return 2

    plan = result.plan
    if args.json:
        print(json.dumps(_result_dict(result)))
    else:
        print(
            f"money-actuator: {plan.balance.attribute} on "
            f"{plan.balance.unit_type}:{plan.balance.unit_id!r}: "
            f"{plan.balance.current_value} -> {result.verified_value} "
            f"(delta {plan.delta:+d}, verified after re-read); "
            f"wrote {result.output_path}; backup at {result.backup_path}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
