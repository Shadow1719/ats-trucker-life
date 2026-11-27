"""0.74.26 (docs/MODULAR_BASE.md): Trucker Life Base's entry point (the compiled Base build starts here).

    python -m companion.base_main [--data-dir DIR]

Its own data folder (TruckerLifeBase, never shared with the dev app's), one app at a time (the same single-instance
lock as dev), the web window only. Nothing of the dev app's command line (cli.py) or of any addon is reached from here.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .ade import VERSION, default_ats_dir


def base_data_dir() -> Path:
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "TruckerLifeBase"
    return Path.home() / ".trucker-life-base"


def release_core(ats: Path | None = None) -> int:
    """0.74.26: what the Base uninstaller runs (core_swap.release) - never while ATS runs."""
    from . import core_swap
    from .autostart import PROBE_REL, find_ats_dir, game_running
    ats = ats or find_ats_dir()
    if ats is None:
        return 0
    if game_running():
        print("ATS is running: the core stays in the game")
        return 1
    print(core_swap.release(ats / PROBE_REL, "base", log=print) or "nothing to do")
    return 0


def handover(data: Path) -> bool:
    """0.74.26: an "app" addon that is on (the Dev addon) starts instead of Base - told where Base is, so it can switch
    back (TL_BASE_EXE / TL_BASE_DATA). False = Base runs (no such addon, or it could not start)."""
    from . import addons
    try:
        got = addons.handover(data, log=lambda m: _note(data, m))
    except Exception as e:  # noqa: BLE001 - a broken addon never stops Base
        _note(data, f"Addons: {type(e).__name__}: {e} - Base runs")
        return False
    if got is None:
        return False
    import os
    import subprocess
    argv, cwd = got
    env = dict(os.environ, TL_BASE_EXE=sys.executable, TL_BASE_DATA=str(data))
    try:
        subprocess.Popen(argv, cwd=str(cwd), env=env, creationflags=0x00000008 | 0x08000000 if os.name == "nt" else 0)
    except OSError as e:
        _note(data, f"Addons: the Dev addon did not start ({e}) - Base runs")
        return False
    _note(data, "Addons: the Dev addon is on - the dev app starts instead of Base")
    return True


def _note(data: Path, text: str) -> None:
    import time
    try:
        with (Path(data) / "activity.log").open("a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S  ") + text + "\n")
    except OSError:
        pass


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="trucker-life-base", description=f"Trucker Life Base {VERSION}")
    p.add_argument("--data-dir", default=None, help=f"default: {base_data_dir()}")
    p.add_argument("--ats-dir", default=None, help=f"default: {default_ats_dir()}")
    p.add_argument("--release-core", action="store_true",
                   help="the uninstaller: Base's core out of the game (the dev app's kept one back in, if any)")
    p.add_argument("--base-only", action="store_true", help="run Base itself, even with the Dev addon on")
    args = p.parse_args(sys.argv[1:] if argv is None else argv)
    if args.release_core:
        return release_core(Path(args.ats_dir) if args.ats_dir else None)
    data = Path(args.data_dir) if args.data_dir else base_data_dir()
    data.mkdir(parents=True, exist_ok=True)
    if not args.base_only and handover(data):       # the Dev addon is on: the dev app runs instead (docs/ADDONS.md)
        return 0
    from . import instance
    if not instance.acquire():                     # already running (Base or dev): show that one
        instance.focus_running()
        return 0
    from .base_app import BaseApp
    from .host import run
    cls = app_class(data)                          # the addons first: their modules are importable from here on
    # 0.80.0 (split audit C5, the maintainer: "what worked before the split must work again"): the rules and the pending store,
    # as the dev app - the session's derived triggers (refuel, sleep ...) and the IF/THEN rules run again
    rules_path = data / "rules.json"
    try:
        if not rules_path.exists():
            import shutil
            from .ade import example_rules_path
            shutil.copyfile(example_rules_path(), rules_path)
    except OSError as e:
        _note(data, f"Rules: not set up ({e}) - the session reads the game only")
        rules_path = None
    return run(rules_path=rules_path, store_path=data / "expenses.json", sessions_dir=data / "sessions",
               ats_dir=Path(args.ats_dir) if args.ats_dir else default_ats_dir(), log_path=data / "companion.log",
               app_cls=cls)


def app_class(data: Path):
    """0.74.26 (docs/FRAMEWORK.md): the host + the free addons that are installed and on."""
    from . import feature_addons
    from .base_app import BaseApp
    notes = []
    on = feature_addons.prepare(data, extra=(Path(sys.executable).parent,) if getattr(sys, "frozen", False) else (),
                                log=notes.append)
    cls = feature_addons.compose(BaseApp, on)
    for n in notes + [f"Addons: not loaded - {m}" for m in cls.ADDONS_MISSING]:
        _note(data, n)
    _note(data, "Addons on: " + (", ".join(cls.ADDONS_ON) or "none"))
    return cls


if __name__ == "__main__":
    raise SystemExit(main())
