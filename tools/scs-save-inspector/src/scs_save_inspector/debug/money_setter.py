"""DEBUG-ONLY CLI: set the money balance in a decoded SII save.

Never wired into the production companion/runtime. Exists to speed up
local test-profile setup, e.g. giving a disposable test save enough money
to buy a truck. Must be invoked explicitly:

    python -m scs_save_inspector.debug.money_setter \
        --input save.sii --output save.debug.sii --amount 500000 --backup

An explicit ``--output`` path is always required. Writing back over
``--input`` is refused unless ``--allow-overwrite-input`` is also passed.

For a real save slot's ``game.sii``, prefer ``debug/money_actuator.py``
instead (``--set``/``--delta``): it adds format auto-detection,
profile.sii rejection, a mandatory backup, an atomic write, and mandatory
post-write round-trip verification on top of the same primitives. This
tool stays a thinner, optional-backup CLI for disposable local
test-profile setup only.
"""

from __future__ import annotations

import argparse
import sys

from .save_editor import DEBUG_WARNING, SaveEditError, edit_save_file, set_money


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "DEBUG ONLY: set the money balance in a decoded SII save for "
            "disposable test profiles. Never touches a save implicitly."
        )
    )
    parser.add_argument("--input", required=True, help="Path to a decoded .sii save")
    parser.add_argument(
        "--output",
        required=True,
        help="Explicit output path (required; no in-place mutation by default)",
    )
    parser.add_argument("--amount", required=True, type=int, help="New money amount")
    parser.add_argument(
        "--unit-type",
        default="economy",
        help="SII unit type holding the money attribute (default: economy)",
    )
    parser.add_argument(
        "--attribute",
        default="money_account",
        help="Attribute name to set (default: money_account)",
    )
    parser.add_argument(
        "--unit-id",
        default=None,
        help="Explicit unit id, required if multiple matching units exist",
    )
    parser.add_argument(
        "--backup",
        action="store_true",
        help="Copy the input save to <input>.bak before writing",
    )
    parser.add_argument(
        "--allow-overwrite-input",
        action="store_true",
        help="Allow --output to equal --input (refused by default)",
    )
    args = parser.parse_args(argv)

    print(f"scs-save-inspector debug: {DEBUG_WARNING}", file=sys.stderr)

    try:
        result = edit_save_file(
            args.input,
            args.output,
            apply=lambda text: set_money(
                text,
                args.amount,
                unit_type=args.unit_type,
                attribute=args.attribute,
                unit_id=args.unit_id,
            ),
            backup=args.backup,
            allow_overwrite_input=args.allow_overwrite_input,
        )
    except (SaveEditError, OSError, ValueError) as exc:
        print(f"scs-save-inspector debug: {exc}", file=sys.stderr)
        return 2

    print(
        "scs-save-inspector debug: set "
        f"{result.attribute} on {result.unit_id!r}: "
        f"{result.old_value!r} -> {result.new_value!r}; wrote {result.output_path}"
        + (f"; backup at {result.backup_path}" if result.backup_path else "")
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
