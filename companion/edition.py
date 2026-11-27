"""0.74.25.29: which build this is. "dev" = the Dev Tools ship with it (devtools/ next to companion/): the debug cards
live in their own window, never in Settings. "base" = the free app: no debug cards, no Dev Tools, anywhere."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEVTOOLS = ROOT / "devtools"
ENDPOINT = "devtools_endpoint.json"          # in the data folder: where the Dev Tools window finds the running app


def edition() -> str:
    return "dev" if (DEVTOOLS / "devtools.py").is_file() else "base"


def dev() -> bool:
    return edition() == "dev"


def write_endpoint(data_dir, port: int, token: str) -> None:
    """The running app's local page server, for the Dev Tools window (dev builds only; 127.0.0.1, random token)."""
    if not dev():
        return
    try:
        (Path(data_dir) / ENDPOINT).write_text(json.dumps({"port": port, "token": token}), encoding="utf-8")
    except OSError:
        pass
