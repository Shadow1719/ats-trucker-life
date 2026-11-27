"""DEBUG-ONLY SII save editor.

This module is a clean-room reimplementation of the one genuinely useful
piece of save *mutation* behavior carried over from the Truck Tools source
audit: setting a profile's money balance to speed up test-profile setup
(buying a truck, unlocking accessories, etc.). It is deliberately isolated
from the read-only inspector and is never imported by production/runtime
code.

Safety rules enforced here:

- an explicit output path is always required; there is no implicit
  in-place mutation of the input save;
- writing to the same path as the input is refused unless the caller
  opts in via ``allow_overwrite_input``;
- a ``.bak`` copy of the input can be requested before any write.

See ``debug/money_actuator.py`` for the hardened, delta-based, real-save
write path (mandatory backup, dry-run diff, post-write round-trip
verification, profile.sii/game.sii safety check) built on top of the
primitives here.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import os
import re
import shutil
import tempfile
from typing import Callable

from ..sii_parser import SiiUnit, parse_text, read_text

DEBUG_WARNING = (
    "DEBUG ONLY: this output was produced by the save editor and must not "
    "be treated as, or confused with, a real player save."
)


class SaveEditError(RuntimeError):
    """Raised for any save-editor precondition or edit failure."""


@dataclass(frozen=True)
class EditResult:
    output_path: str
    backup_path: str | None
    unit_id: str
    attribute: str
    old_value: str | None
    new_value: str


def atomic_write_text(path: str, text: str) -> None:
    """Write ``text`` to ``path`` atomically: write to a temp file in the
    same directory, then ``os.replace`` it into place.

    ``os.replace`` is atomic on both POSIX and Windows as long as the temp
    file and the destination are on the same volume, which placing the temp
    file next to the destination guarantees. This means a crash or kill
    mid-write can never leave ``path`` truncated or half-written -- either
    the old content is still there, or the new content is there complete.
    On any failure the temp file is removed and never left behind.
    """
    directory = os.path.dirname(os.path.abspath(path)) or "."
    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".save-editor-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(tmp_path, path)
    except BaseException:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise


def _find_unit(units: list[SiiUnit], unit_type: str, unit_id: str | None) -> SiiUnit:
    candidates = [unit for unit in units if unit.unit_type == unit_type]
    if unit_id is not None:
        candidates = [unit for unit in candidates if unit.unit_id == unit_id]

    if not candidates:
        target = f"{unit_type}:{unit_id}" if unit_id else unit_type
        raise SaveEditError(f"No unit found matching {target!r}.")
    if len(candidates) > 1 and unit_id is None:
        ids = ", ".join(unit.unit_id for unit in candidates)
        raise SaveEditError(
            f"Multiple {unit_type!r} units found ({ids}); pass an explicit unit id."
        )
    return candidates[0]


def get_attribute(
    text: str,
    *,
    unit_type: str,
    attribute: str,
    unit_id: str | None = None,
) -> tuple[str, str | None]:
    """Read (never write) the current value of ``attribute`` on the first
    matching ``unit_type`` unit in ``text``.

    Returns ``(resolved_unit_id, current_value_or_None)``. Raises
    ``SaveEditError`` under the same ambiguous/missing-unit conditions as
    :func:`set_attribute`, so a caller can compute a delta from the real
    current value before deciding what to write.
    """
    units = parse_text(text)
    unit = _find_unit(units, unit_type, unit_id)
    values = unit.values(attribute)
    return unit.unit_id, (values[0] if values else None)


def _replace_attribute(
    lines: list[str], unit: SiiUnit, key: str, value: str
) -> tuple[list[str], str | None]:
    """Replace (or insert) a ``key: value`` line inside ``unit``'s body.

    Returns the full, updated line list plus the previous value (``None``
    when the attribute did not already exist). Only the interior of the
    targeted unit's block is touched; everything else in the file is
    preserved byte-for-byte.
    """

    header_index = unit.start_line - 1
    close_index = unit.end_line - 1
    interior = lines[header_index + 1 : close_index]

    pattern = re.compile(rf"^(\s*){re.escape(key)}\s*:\s*(.*?)\s*$")

    old_value: str | None = None
    new_interior: list[str] = []
    replaced = False
    for line in interior:
        match = None if replaced else pattern.match(line)
        if match:
            old_value = match.group(2)
            indent = match.group(1)
            new_interior.append(f"{indent}{key}: {value}")
            replaced = True
        else:
            new_interior.append(line)

    if not replaced:
        indent = "  "
        if interior:
            first_line = interior[0]
            leading = first_line[: len(first_line) - len(first_line.lstrip())]
            indent = leading or indent
        new_interior.append(f"{indent}{key}: {value}")

    new_lines = lines[: header_index + 1] + new_interior + lines[close_index:]
    return new_lines, old_value


def set_attribute(
    text: str,
    *,
    unit_type: str,
    attribute: str,
    value: str,
    unit_id: str | None = None,
) -> tuple[str, EditResult]:
    """Set ``attribute`` on the first matching ``unit_type`` unit in ``text``."""

    units = parse_text(text)
    unit = _find_unit(units, unit_type, unit_id)
    lines = text.splitlines()
    new_lines, old_value = _replace_attribute(lines, unit, attribute, value)

    new_text = "\n".join(new_lines)
    if text.endswith("\n"):
        new_text += "\n"

    result = EditResult(
        output_path="",
        backup_path=None,
        unit_id=unit.unit_id,
        attribute=attribute,
        old_value=old_value,
        new_value=value,
    )
    return new_text, result


def set_money(
    text: str,
    amount: int,
    *,
    unit_type: str = "economy",
    attribute: str = "money_account",
    unit_id: str | None = None,
) -> tuple[str, EditResult]:
    """Set a profile's money balance. Amount must be a non-negative integer."""

    if amount < 0:
        raise SaveEditError("Money amount must not be negative.")
    return set_attribute(
        text,
        unit_type=unit_type,
        attribute=attribute,
        value=str(int(amount)),
        unit_id=unit_id,
    )


def edit_save_file(
    input_path: str,
    output_path: str,
    *,
    apply: Callable[[str], tuple[str, EditResult]],
    backup: bool = False,
    allow_overwrite_input: bool = False,
) -> EditResult:
    """Apply ``apply`` to the text of ``input_path`` and write it to ``output_path``.

    Refuses to run without both an explicit input and output path, and
    refuses to let ``output_path`` overwrite ``input_path`` unless
    ``allow_overwrite_input`` is set. When ``backup`` is set, a
    ``<input>.bak`` copy is written before the output is written.
    """

    if not input_path or not output_path:
        raise SaveEditError("Both an input save and an explicit output path are required.")

    input_abs = os.path.abspath(input_path)
    output_abs = os.path.abspath(output_path)
    if input_abs == output_abs and not allow_overwrite_input:
        raise SaveEditError(
            "Refusing to overwrite the input save in place. Pass a "
            "different --output path, or --allow-overwrite-input to opt in."
        )

    text = read_text(input_path)
    new_text, result = apply(text)

    backup_path = None
    if backup:
        backup_path = input_abs + ".bak"
        shutil.copy2(input_path, backup_path)

    atomic_write_text(output_path, new_text)

    return replace(result, output_path=output_path, backup_path=backup_path)
