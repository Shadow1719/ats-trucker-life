"""ATS Trucker Life (formerly ATS Driver Expenses) - single entry point (built as one Windows EXE).

    ade listen              SPF listener + dashboard; rules add charge intents
    ade pending             show pending intents and any open batch
    ade apply --save X      charge pending intents to game.sii (game must be closed)
    ade read-money SAVE     read money_account (plaintext saves)
    ade diagnose SAVE       read-only report on a real save (why money is/isn't found)
    ade list-saves          list save slots with format and money
    ade validate-rules [F]  check a rules file
    ade replay RAW          replay a recorded raw.ndjson offline (no real store by default)
    ade self-check          verify the EXE bundle (dashboard, rules, decoder) and paths
    ade make-test-slots     in-game acceptance test: ENC (re-encrypted) and TXT copies of a slot

Capability boundary: only ``apply`` writes to an ATS save, and only through
save_editor_v2.actuator.charge_money.
"""
from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

VERSION = "0.83.0"          # SemVer since 2026-11-06 (docs/VERSIONING.md)
if getattr(sys, "frozen", False) and not getattr(sys, "_MEIPASS", None):   # 0.74.25.49: a compiled (Nuitka) build
    try:                                         # carries its published version next to the EXE (compiled_update.py)
        VERSION = (Path(sys.executable).resolve().parent / "tl_version.txt").read_text(encoding="utf-8").strip() or VERSION
    except OSError:
        pass


def default_data_dir() -> Path:
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "ATSDriverExpenses"
    return Path.home() / ".ats-driver-expenses"


def default_ats_dir() -> Path:
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    return home / "Documents" / "American Truck Simulator"


def example_rules_path() -> Path:
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / "companion" / "rules.example.json"
    return Path(__file__).resolve().parent / "rules.example.json"


def main(argv: list[str] | None = None) -> int:
    """The commands live in cli.py (0.74.26): loaded by name, so the version above stays a light import."""
    return importlib.import_module(".cli", __package__ or "companion").main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
