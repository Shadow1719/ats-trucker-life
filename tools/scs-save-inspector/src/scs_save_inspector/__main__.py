from __future__ import annotations

import argparse
import json
import sys

from .inspector import SiiInspector


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Read-only ATS/ETS2 SII save inspector."
    )
    parser.add_argument("input", help="Path to a plaintext/decoded .sii file")
    parser.add_argument("--output", help="Write JSON to this path")
    parser.add_argument("--pretty", action="store_true", help="Pretty-print JSON")
    args = parser.parse_args()

    try:
        result = SiiInspector.from_file(args.input).inspect()
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"scs-save-inspector: {exc}", file=sys.stderr)
        return 2

    text = json.dumps(result, indent=2 if args.pretty else None, ensure_ascii=False)

    if args.output:
        try:
            with open(args.output, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
                handle.write("\n")
        except OSError as exc:
            print(f"scs-save-inspector: cannot write output: {exc}", file=sys.stderr)
            return 2
    else:
        print(text)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
