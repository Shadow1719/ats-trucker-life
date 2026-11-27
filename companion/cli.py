"""0.74.26 (docs/MODULAR_BASE.md): the `ade` commands (listen, apply, diagnose, desktop, ...) - moved out of ade.py, which
keeps only the version and the paths, so code that needs the version does not pull in the whole app."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

from .apply_expenses import ApplyError, apply_pending, read_money
from .derived_triggers import DerivedTriggerDetector
from .expense_rules import RuleSet, RuleSetError
from .expense_store import ExpenseStore, ExpenseStoreError
from .save_diagnose import detect_format, diagnose, diagnose_info
from .save_editor_functional.parser import SaveEditorError
from .save_slot_tools import make_test_slots, read_info
from .spf_session import SpfSession, new_session_dir, replay_file
from .ade import VERSION, default_ats_dir, default_data_dir, example_rules_path  # noqa: F401


def _print(obj: Any) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False, default=str))


def _paths(args) -> tuple[Path, Path, Path]:
    data = Path(args.data_dir) if args.data_dir else default_data_dir()
    return data, data / "rules.json", data / "expenses.json"


def _ensure_rules(rules_path: Path) -> bool:
    if rules_path.exists():
        return False
    rules_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(example_rules_path(), rules_path)
    return True


# -- commands ----------------------------------------------------------------

def cmd_listen(args) -> int:
    from . import probe_dashboard

    data, rules_path, store_path = _paths(args)
    rules_file = Path(args.rules) if args.rules else rules_path
    if not args.rules and _ensure_rules(rules_file):
        print(f"Created {rules_file} from the example rules - edit prices there.")
    RuleSet.from_file(rules_file)  # validate before opening sockets
    ns = argparse.Namespace(
        rules=str(rules_file),
        store=str(Path(args.store) if args.store else store_path),
        sessions_dir=str(Path(args.sessions_dir) if args.sessions_dir else data / "sessions"),
        no_record=args.no_record,
        http_port=args.http_port,
    )
    print(f"Rules: {ns.rules}\nExpense store: {ns.store}")
    probe_dashboard.main(args=ns)
    return 0


def cmd_pending(args) -> int:
    _, _, store_path = _paths(args)
    store = ExpenseStore(Path(args.store) if args.store else store_path)
    pending = store.pending()
    total = sum(int(tx["amount_cents"]) for _, tx in pending)
    _print({
        "ok": True,
        "store": str(store.path),
        "pending_count": len(pending),
        "pending_total_cents": total,
        "pending_total_dollars_rounded": (total + 50) // 100,
        "open_batch": store.open_batch(),
        "pending": [{"id": tx_id, **tx} for tx_id, tx in pending],
    })
    return 0


def cmd_apply(args) -> int:
    _, _, store_path = _paths(args)
    store = ExpenseStore(Path(args.store) if args.store else store_path)
    result = apply_pending(store, Path(args.save), dry_run=args.dry_run,
                           assume_game_closed=args.assume_game_closed,
                           write_format=args.write_format)
    _print(result.as_dict())
    return 0


def cmd_read_money(args) -> int:
    save = Path(args.save)
    _print({"ok": True, "save": str(save), "money": read_money(save)})
    return 0


def cmd_diagnose(args) -> int:
    report = {"tool": f"ade {VERSION}", "game_sii": diagnose(Path(args.save))}
    info = Path(args.info) if args.info else Path(args.save).with_name("info.sii")
    if info.exists():
        report["info_sii"] = diagnose_info(info)
    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Report written to {args.out}")
    _print(report)
    return 0


def cmd_list_saves(args) -> int:
    root = Path(args.ats_dir) if args.ats_dir else default_ats_dir()
    rows = []
    for folder in ("profiles", "steam_profiles"):
        for game in sorted((root / folder).glob("*/save/*/game.sii")):
            name, fmt, money, err = None, "unreadable", None, None
            try:
                raw_head = game.open("rb").read(16)
                fmt = detect_format(raw_head)
                if fmt in ("plaintext_sii", "encrypted_scsc"):
                    money = read_money(game)
                    info = game.with_name("info.sii")
                    if info.is_file():
                        name = read_info(info)["name"]
            except (OSError, SaveEditorError, ApplyError) as exc:
                money, err = None, str(exc)
            rows.append({
                "path": str(game),
                "name": name,
                "cloud": folder == "steam_profiles",
                "modified": datetime.fromtimestamp(game.stat().st_mtime).isoformat(timespec="seconds"),
                "format": fmt,
                "money": money,
                "error": err,
            })
    rows.sort(key=lambda r: r["modified"], reverse=True)
    _print({"ok": True, "ats_dir": str(root), "saves": rows})
    return 0


def cmd_validate_rules(args) -> int:
    _, rules_path, _ = _paths(args)
    path = Path(args.file) if args.file else rules_path
    rules = RuleSet.from_file(path)
    _print({"ok": True, "file": str(path), "rules": [r.rule_id for r in rules.rules],
            "cabs": {"default": rules.cabs.default, "by_truck_id": dict(rules.cabs.by_truck_id),
                     "by_name": dict(rules.cabs.by_name)}})
    return 0


def cmd_replay(args) -> int:
    _, rules_path, _ = _paths(args)
    rules = RuleSet.from_file(Path(args.rules) if args.rules else (rules_path if rules_path.exists() else example_rules_path()))
    with tempfile.TemporaryDirectory(prefix="ade-replay-") as tmp:
        store_path = Path(args.store) if args.store else Path(tmp) / "expenses.json"
        store = ExpenseStore(store_path)
        out_dir = new_session_dir(Path(args.out)) if args.out else None
        session = SpfSession(rules=rules, store=store, session_dir=out_dir, detector=DerivedTriggerDetector())
        summary = replay_file(Path(args.raw), session)
        _print({"ok": True, "rules": rules.source, "store": str(store_path) if args.store else "(temporary)",
                "recording": str(out_dir) if out_dir else None, **summary,
                "intents": [{"id": k, **v} for k, v in store.transactions().items()]})
    return 0


def cmd_make_test_slots(args) -> int:
    from .apply_expenses import ensure_game_closed
    ensure_game_closed(args.assume_game_closed)
    data, _, _ = _paths(args)
    _print(make_test_slots(Path(args.save), amount=args.amount, artifacts_root=data))
    return 0


TEST_SLOT_PREFIXES = ("ADE test ENC", "ADE test TXT", "ADE test HASH", "ADE control", "ADE cursa HASH")


def cmd_cleanup_test_slots(args) -> int:
    """Move acceptance-test slots (by info.sii name) out of the ATS save folders."""
    from .apply_expenses import ensure_game_closed
    import shutil
    ensure_game_closed(args.assume_game_closed)
    root = Path(args.ats_dir) if args.ats_dir else default_ats_dir()
    data, _, _ = _paths(args)
    archive = data / ("test-slots-archive-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    moved = []
    for folder in ("profiles", "steam_profiles"):
        for info in sorted((root / folder).glob("*/save/*/info.sii")):
            try:
                name = read_info(info)["name"] or ""
            except (OSError, SaveEditorError):
                continue
            if name.startswith(TEST_SLOT_PREFIXES):
                slot = info.parent
                dest = archive / f"{slot.parent.parent.name}-{slot.name}"
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(slot), dest)
                moved.append({"name": name, "from": str(slot), "to": str(dest)})
    _print({"ok": True, "moved": moved, "archive": str(archive) if moved else None})
    return 0


def cmd_desktop(args) -> int:
    from . import instance, jobcheck
    try:
        if not getattr(sys, "frozen", False) and jobcheck.in_game_job():   # 0.40.1: started inside the game's Steam job
            from .autostart import app_root
            data, _, _ = _paths(args)
            if jobcheck.escape(app_root() / "run.bat", data):
                return 0                 # the copy started by Explorer takes over
    except Exception:  # noqa: BLE001 - this check must never keep the app from starting
        pass
    if not instance.acquire():          # already running (started by hand or by the probe)
        instance.focus_running()
        return 0
    from . import desktop_ui
    data, rules_path, store_path = _paths(args)
    _ensure_rules(rules_path)
    RuleSet.from_file(rules_path)
    return desktop_ui.run(rules_path=rules_path, store_path=store_path, sessions_dir=data / "sessions",
                          ats_dir=Path(args.ats_dir) if args.ats_dir else default_ats_dir(),
                          log_path=data / "companion.log")


def cmd_web(args) -> int:
    from . import probe_dashboard
    data, rules_path, store_path = _paths(args)
    if _ensure_rules(rules_path):
        print(f"Created {rules_path} from the example rules.")
    RuleSet.from_file(rules_path)
    ns = argparse.Namespace(rules=str(rules_path), store=str(store_path),
                            sessions_dir=str(data / "sessions"), no_record=False,
                            http_port=args.http_port, open_browser=not args.no_browser,
                            data_dir=str(data), ats_dir=args.ats_dir)
    probe_dashboard.main(args=ns)
    return 0


def cmd_self_check(args) -> int:
    from . import probe_dashboard
    from .save_editor_functional.editor import _decoder_candidates

    data, rules_path, store_path = _paths(args)
    ui = probe_dashboard.ROOT / "index.html"
    example = example_rules_path()
    checks = {
        "dashboard_ui": ui.is_file(),
        "example_rules_valid": False,
        "scs_tool_for_diagnose": any(p.exists() for p in _decoder_candidates()),
    }
    try:
        RuleSet.from_file(example)
        checks["example_rules_valid"] = True
    except (RuleSetError, OSError):
        pass
    from .cabin_catalog import catalog
    cat = catalog()
    checks["cabin_catalog"] = f"ATS {cat.game_version}" if cat else False
    ok = checks["dashboard_ui"] and checks["example_rules_valid"] and bool(cat)
    _print({"ok": ok, "version": VERSION, "frozen": bool(getattr(sys, "frozen", False)),
            "checks": checks, "data_dir": str(data), "rules": str(rules_path),
            "rules_exists": rules_path.exists(), "store": str(store_path),
            "ats_dir": str(default_ats_dir())})
    return 0 if ok else 2


# -- entry -------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ade", description="ATS Trucker Life companion")
    p.add_argument("--version", action="version", version=VERSION)
    p.add_argument("--data-dir", default=None, help=f"default: {default_data_dir()}")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("listen", help="SPF listener + dashboard + rules")
    s.add_argument("--rules")
    s.add_argument("--store")
    s.add_argument("--sessions-dir")
    s.add_argument("--no-record", action="store_true")
    s.add_argument("--http-port", type=int, default=8765)
    s.set_defaults(func=cmd_listen)

    s = sub.add_parser("pending", help="list pending charge intents")
    s.add_argument("--store")
    s.set_defaults(func=cmd_pending)

    s = sub.add_parser("apply", help="charge pending intents to a closed save")
    s.add_argument("--save", required=True, help="path to a save slot's game.sii")
    s.add_argument("--store")
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--assume-game-closed", action="store_true",
                   help="skip the running-game check (tests / non-Windows only)")
    s.add_argument("--write-format", choices=("original", "plaintext"), default="plaintext",
                   help="plaintext (default; ATS 1.60 rejects re-encrypted saves) or original")
    s.set_defaults(func=cmd_apply)

    s = sub.add_parser("make-test-slots",
                       help="copy a slot twice (ENC re-encrypted / TXT plaintext), charge each, for an in-game load test")
    s.add_argument("--save", required=True, help="source slot's game.sii (never written)")
    s.add_argument("--amount", type=int, default=100)
    s.add_argument("--assume-game-closed", action="store_true")
    s.set_defaults(func=cmd_make_test_slots)

    s = sub.add_parser("read-money")
    s.add_argument("save")
    s.set_defaults(func=cmd_read_money)

    s = sub.add_parser("diagnose", help="read-only report on a save")
    s.add_argument("save")
    s.add_argument("--info", help="info.sii (default: next to the save)")
    s.add_argument("--out", help="also write the report to this file")
    s.set_defaults(func=cmd_diagnose)

    s = sub.add_parser("list-saves")
    s.add_argument("--ats-dir", help=f"default: {default_ats_dir()}")
    s.set_defaults(func=cmd_list_saves)

    s = sub.add_parser("validate-rules")
    s.add_argument("file", nargs="?")
    s.set_defaults(func=cmd_validate_rules)

    s = sub.add_parser("replay", help="replay a recorded raw.ndjson offline")
    s.add_argument("raw")
    s.add_argument("--rules")
    s.add_argument("--store", help="write intents to this store (default: temporary)")
    s.add_argument("--out", help="record the replay as a new session under this folder")
    s.set_defaults(func=cmd_replay)

    s = sub.add_parser("cleanup-test-slots", help="move ADE test/control slots out of the ATS save folders")
    s.add_argument("--ats-dir")
    s.add_argument("--assume-game-closed", action="store_true")
    s.set_defaults(func=cmd_cleanup_test_slots)

    s = sub.add_parser("desktop", help="standalone window (default when started without arguments)")
    s.add_argument("--ats-dir")
    s.set_defaults(func=cmd_desktop)

    s = sub.add_parser("web", help="listener + browser UI on http://127.0.0.1:8765")
    s.add_argument("--http-port", type=int, default=8765)
    s.add_argument("--ats-dir")
    s.add_argument("--no-browser", action="store_true")
    s.set_defaults(func=cmd_web)

    s = sub.add_parser("self-check", help="verify the bundle and show paths")
    s.set_defaults(func=cmd_self_check)
    return p


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    if not argv:  # double-clicked EXE / launcher: open the window
        argv = ["desktop"]
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (ApplyError, RuleSetError, ExpenseStoreError, SaveEditorError, OSError) as exc:
        _print({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
