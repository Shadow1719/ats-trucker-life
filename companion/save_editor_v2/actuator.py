from __future__ import annotations

import argparse
import hashlib
import re
import json
import os
import tempfile
import uuid
from pathlib import Path

from companion import save_io, scs_container
from companion.save_editor_functional.editor import decode_save
from companion.save_editor_functional.parser import Document, SaveEditorError

# 2026-11-03: the plain save I/O lives in companion/save_io.py (free addons use it without this money writer)
active_jobs = save_io.active_jobs
_open_save = save_io.open_save
_atomic_bytes_write = save_io.atomic_write

MAX_INT64 = 2**63 - 1
LEDGER_VERSION = 1


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


WRITE_FORMATS = ("original", "plaintext")

# ATS 1.60 findings (real in-game tests, 2026-09-30):
# - a re-encrypted ScsC file fails the game's integrity check ("Corrupted unit
#   file") and is not even listed -> write_format "original" is not usable
#   for ScsC sources;
# - a plaintext game.sii loads, but only if economy.company_check_hash does not
#   contradict the money: changed money + old hash -> the load is silently
#   aborted; changed money + hash removed -> loads, the game shows "Game change
#   detected" and cancels unfinished deliveries (no penalty).
# Hence the defaults below and the active-job guard.
_HASH_LINE = re.compile(rb"\r?\n[ \t]*company_check_hash[ \t]*:[ \t]*\d+[ \t]*(?=\r?\n)")


def drop_company_check_hash(plain: bytes) -> bytes:
    matches = _HASH_LINE.findall(plain)
    if len(matches) != 1:
        raise SaveEditorError(f"Expected exactly one company_check_hash line; found {len(matches)}.")
    return _HASH_LINE.sub(b"", plain, count=1)


def _read_save(path: Path) -> tuple[bytes, str]:
    raw = path.read_bytes()
    if raw.startswith(b"SiiNunit"):
        return raw, "plaintext_sii"
    if scs_container.is_scsc(raw):
        _open_save(raw)  # validates: decryptable, plaintext payload
        return raw, "scsc_plaintext_sii"
    # decode_save is retained only for safe inspection/format detection.
    # charge_money refuses every non-SiiN source before any write path.
    try:
        _, fmt = decode_save(path)
    except Exception:
        fmt = "unknown"
    if fmt != "plaintext_sii":
        raise SaveEditorError(
            "FAIL CLOSED: charge-money accepts only an existing plaintext SiiN save."
        )
    raise SaveEditorError("FAIL CLOSED: unsupported save encoding.")


def _atomic_json_write(path: Path, value: object) -> None:
    raw = (json.dumps(value, indent=2, sort_keys=True) + "\n").encode("utf-8")
    _atomic_bytes_write(path, raw)


def _ledger_path(save: Path) -> Path:
    return Path(str(save) + ".ats-expenses-ledger.json")


def _load_ledger(save: Path) -> dict:
    path = _ledger_path(save)
    if not path.exists():
        return {"version": LEDGER_VERSION, "transactions": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise SaveEditorError(f"Cannot read transaction ledger: {path}") from exc
    if (
        not isinstance(data, dict)
        or data.get("version") != LEDGER_VERSION
        or not isinstance(data.get("transactions"), dict)
    ):
        raise SaveEditorError("Unsupported transaction ledger shape.")
    return data


def _new_transaction_id(value: str | None) -> str:
    return value.strip() if value and value.strip() else "manual-" + uuid.uuid4().hex


def _save_identity(save: Path) -> str:
    return str(save.resolve()).casefold()


def _backup_path(save: Path, txid: str) -> Path:
    return Path(str(save) + f".{txid}.bak")


def _create_or_verify_backup(save: Path, backup: Path, before_raw: bytes, before_hash: str) -> None:
    if backup.exists():
        try:
            existing = backup.read_bytes()
        except OSError as exc:
            raise SaveEditorError(f"Cannot read existing transaction backup: {backup}") from exc
        if _sha256(existing) != before_hash or existing != before_raw:
            raise SaveEditorError(
                f"FAIL CLOSED: transaction backup does not match recorded pre-charge save: {backup}"
            )
        return
    try:
        with backup.open("xb") as handle:
            handle.write(before_raw)
            handle.flush()
            os.fsync(handle.fileno())
    except FileExistsError:
        existing = backup.read_bytes()
        if _sha256(existing) != before_hash or existing != before_raw:
            raise SaveEditorError(
                f"FAIL CLOSED: transaction backup does not match recorded pre-charge save: {backup}"
            )


def _pending_transaction_matches(tx: dict, current_hash: str) -> tuple[bool, bool]:
    try:
        recorded_before = str(tx["before_hash"])
        recorded_after = str(tx["after_hash"])
        amount = int(tx["amount"])
        before = int(tx["before_money"])
        after = int(tx["after_money"])
    except (KeyError, TypeError, ValueError) as exc:
        raise SaveEditorError("Malformed pending transaction.") from exc
    if amount <= 0 or after != before - amount:
        raise SaveEditorError("Invalid pending transaction arithmetic.")
    return recorded_before == current_hash, recorded_after == current_hash


def _recover_pending(save: Path, current_raw: bytes, ledger: dict) -> None:
    current_hash = _sha256(current_raw)
    changed = False
    identity = _save_identity(save)

    for txid, tx in ledger["transactions"].items():
        if tx.get("status") != "pending":
            continue
        if tx.get("save_identity") != identity:
            raise SaveEditorError(f"Pending transaction {txid} belongs to another save.")
        before_match, after_match = _pending_transaction_matches(tx, current_hash)
        if after_match:
            tx["status"] = "committed"
            tx["recovered"] = True
            changed = True
        elif not before_match:
            raise SaveEditorError(
                f"Pending transaction {txid} cannot be reconciled from recorded hashes."
            )

    if changed:
        _atomic_json_write(_ledger_path(save), ledger)


def _replace_money_bytes(raw: bytes, document: Document, new_value: int) -> tuple[bytes, int, int, int]:
    if not 0 <= new_value <= MAX_INT64:
        raise SaveEditorError("money_account must be non-negative Int64.")

    _, field = document.money_account()
    text = raw.decode("utf-8")
    lines = text.splitlines(keepends=True)
    if field.line >= len(lines):
        raise SaveEditorError("money_account line is outside the decoded save.")

    line = lines[field.line]
    import re

    match = re.match(
        r"^(\s*money_account\s*:\s*)([+-]?\d+)([ \t]*(?:\r?\n|\Z))$",
        line,
    )
    if not match:
        raise SaveEditorError(
            f"Cannot safely rewrite money_account line {field.line + 1}."
        )

    old_value = int(match.group(2), 10)
    if not -(2**63) <= old_value <= MAX_INT64:
        raise SaveEditorError("money_account is outside Int64 range.")

    prefix = "".join(lines[:field.line]).encode("utf-8")
    line_prefix = match.group(1).encode("utf-8")
    old_digits = match.group(2).encode("ascii")
    value_start = len(prefix) + len(line_prefix)
    value_end = value_start + len(old_digits)
    new_digits = str(new_value).encode("ascii")
    output = raw[:value_start] + new_digits + raw[value_end:]

    expected = raw[:value_start] + new_digits + raw[value_end:]
    if output != expected:
        raise SaveEditorError("Internal byte-splice verification failed.")
    return output, old_value, value_start, value_end


def _assert_byte_splice(before: bytes, after: bytes, start: int, end: int, new_value: int) -> None:
    expected = before[:start] + str(new_value).encode("ascii") + before[end:]
    if after != expected:
        raise SaveEditorError("FAIL CLOSED: output differs outside money_account value span.")


def _last_moment_staleness_check(save: Path, expected_raw: bytes) -> bytes:
    current = save.read_bytes()
    if current != expected_raw or _sha256(current) != _sha256(expected_raw):
        raise SaveEditorError(
            "FAIL CLOSED: save changed after parsing; refusing to replace a stale snapshot."
        )
    return current


def charge_money(save: Path, amount: int, transaction_id: str | None = None,
                 write_format: str = "original", drop_check_hash: bool = False,
                 require_no_active_job: bool = False) -> dict:
    """Subtract ``amount`` from bank.money_account.

    ``write_format``: ``"original"`` keeps the file's container (plaintext stays
    plaintext, ScsC is re-encrypted as ScsC); ``"plaintext"`` writes the edited
    SiiNunit text unencrypted and must be requested explicitly.
    """
    if write_format not in WRITE_FORMATS:
        raise SaveEditorError(f"write_format must be one of {WRITE_FORMATS}")
    if amount <= 0:
        raise SaveEditorError("charge amount must be > 0")
    if amount > MAX_INT64:
        raise SaveEditorError("charge amount is outside Int64 range.")
    if not save.is_file():
        raise SaveEditorError(f"Save does not exist: {save}")

    raw, source_format = _read_save(save)
    plain, container = _open_save(raw)

    text = plain.decode("utf-8")
    document = Document.parse(text)
    ledger = _load_ledger(save)
    txid = _new_transaction_id(transaction_id)
    identity = _save_identity(save)
    current_hash = _sha256(raw)

    _recover_pending(save, raw, ledger)

    existing = ledger["transactions"].get(txid)
    if existing:
        if existing.get("save_identity") != identity:
            raise SaveEditorError(f"Transaction {txid} belongs to another save.")
        if int(existing.get("amount", -1)) != amount:
            raise SaveEditorError(f"Transaction {txid} is bound to a different amount.")
        if existing.get("status") == "committed":
            if existing.get("after_hash") != current_hash:
                raise SaveEditorError(
                    f"Transaction {txid} is committed but the save hash differs from its verified result."
                )
            return {
                "ok": True,
                "status": "already_committed",
                "idempotent": True,
                "transaction_id": txid,
                "money": int(document.money_account()[1].value),
            }
        if existing.get("status") != "pending":
            raise SaveEditorError(f"Unsupported transaction state for {txid}")

    _, field = document.money_account()
    before = int(field.value)
    after = before - amount
    if after < 0:
        raise SaveEditorError(f"Insufficient money: {before} < {amount}")

    if require_no_active_job:
        busy = active_jobs(document)
        if busy:
            raise SaveEditorError(
                "FAIL CLOSED: the save has an active delivery (" + ", ".join(busy) + "). "
                "Loading an edited save cancels it; finish or cancel the job, save, and apply again."
            )

    candidate_plain, _, start, end = _replace_money_bytes(plain, document, after)
    spliced_plain = candidate_plain
    if drop_check_hash:
        candidate_plain = drop_company_check_hash(candidate_plain)
    if container is not None and write_format == "original":
        # Deterministic IV: a retried transaction yields identical bytes/hash.
        candidate = scs_container.encode(
            candidate_plain,
            hmac=container.hmac,
            iv=scs_container.derive_iv(txid, current_hash),
        )
        output_format = "scsc_plaintext_sii"
    else:
        candidate = candidate_plain
        output_format = "plaintext_sii"
    after_hash = _sha256(candidate)

    if existing is None:
        ledger["transactions"][txid] = {
            "status": "pending",
            "save_identity": identity,
            "amount": amount,
            "before_money": before,
            "after_money": after,
            "before_hash": current_hash,
            "after_hash": after_hash,
            "source_format": source_format,
            "output_format": output_format,
            "dropped_company_check_hash": drop_check_hash,
        }
        _atomic_json_write(_ledger_path(save), ledger)
    else:
        if existing.get("before_hash") != current_hash or existing.get("after_hash") != after_hash:
            raise SaveEditorError(
                f"Pending transaction {txid} does not match the current save snapshot."
            )

    backup = _backup_path(save, txid)
    _create_or_verify_backup(save, backup, raw, current_hash)

    # The final check is intentionally immediately before the destructive replacement.
    _last_moment_staleness_check(save, raw)

    replaced = False
    try:
        _atomic_bytes_write(save, candidate)
        replaced = True
        verify_raw = save.read_bytes()
        if _sha256(verify_raw) != after_hash:
            raise SaveEditorError("Post-write byte hash verification failed.")
        verify_plain, _ = _open_save(verify_raw)
        _assert_byte_splice(plain, spliced_plain, start, end, after)
        if verify_plain != candidate_plain:
            raise SaveEditorError("Post-write verification failed: payload differs from the planned edit.")
        verify_text = verify_plain.decode("utf-8")
        verify_doc = Document.parse(verify_text)
        _, verify_field = verify_doc.money_account()
        if int(verify_field.value) != after:
            raise SaveEditorError(
                f"Post-write verification failed: expected {after}, got {verify_field.value}"
            )
    except (PermissionError, OSError) as exc:
        if not replaced:
            # Before os.replace succeeds the original remains the live save.
            raise SaveEditorError(
                f"Save replacement failed; transaction remains pending: {exc}"
            ) from exc
        # Once replacement succeeded, even an OSError during verification must
        # restore the recorded pre-charge bytes before returning failure.
        try:
            restored = backup.read_bytes()
            _atomic_bytes_write(save, restored)
            if restored != raw:
                raise SaveEditorError("Backup restoration bytes do not match the original save.")
        except Exception as restore_exc:
            raise SaveEditorError(
                f"Verification failed after replacement and backup restore also failed: {restore_exc}"
            ) from restore_exc
        raise SaveEditorError(
            f"Post-write verification failed after replacement; original restored: {exc}"
        ) from exc
    except Exception:
        try:
            restored = backup.read_bytes()
            _atomic_bytes_write(save, restored)
            if restored != raw:
                raise SaveEditorError("Backup restoration bytes do not match the original save.")
        except Exception as restore_exc:
            raise SaveEditorError(
                f"Write/verification failed and backup restore also failed: {restore_exc}"
            ) from restore_exc
        raise

    ledger["transactions"][txid]["status"] = "committed"
    ledger["transactions"][txid]["verified_money"] = after
    _atomic_json_write(_ledger_path(save), ledger)

    return {
        "ok": True,
        "status": "charged",
        "idempotent": False,
        "transaction_id": txid,
        "amount": amount,
        "old_money": before,
        "new_money": after,
        "backup": str(backup),
        "ledger": str(_ledger_path(save)),
        "verified": True,
        "source_format": source_format,
        "output_format": output_format,
        "dropped_company_check_hash": drop_check_hash,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    read = sub.add_parser("read-money")
    read.add_argument("save")
    charge = sub.add_parser("charge-money")
    charge.add_argument("save")
    charge.add_argument("amount", type=int)
    charge.add_argument("transaction_id", nargs="?")
    charge.add_argument("--write-format", choices=WRITE_FORMATS, default="original")
    args = parser.parse_args(argv)
    try:
        if args.command == "read-money":
            raw, fmt = _read_save(Path(args.save))
            plain, _ = _open_save(raw)
            doc = Document.parse(plain.decode("utf-8"))
            bank, field = doc.money_account()
            result = {
                "ok": True,
                "money": int(field.value),
                "bank": bank.unit_id,
                "source_format": fmt,
            }
        else:
            result = charge_money(Path(args.save), args.amount, args.transaction_id, args.write_format)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
