#!/usr/bin/env python3
"""Local SPF Probe dashboard + localhost JSON receiver.

The dashboard remains a read-only observer. Incoming Trucker Life Core lines are
translated by ``spf_adapter`` and run through ``SpfSession`` (existing
trigger runtime + derived triggers + IF/THEN/ELSE rules). Rules only add
charge *intents* to the local expense store; nothing here opens an ATS save
or sends game input. Charging happens later via ``ade apply``.
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from companion.spf_session import SpfSession, new_session_dir
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "127.0.0.1"
TCP_PORT = 37651
HTTP_PORT = 8765


def _ui_root() -> Path:
    # PyInstaller onefile unpacks --add-data files under sys._MEIPASS.
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / "companion" / "probe_ui"
    return Path(__file__).resolve().parent / "probe_ui"


ROOT = _ui_root()

state = {
    "connected": False,
    "last_message": None,
    "messages": 0,
    "data": {},
    "triggers": [],
    "trigger_count": 0,
    "rules": [],
    "intents_added": 0,
    "session_dir": None,
}
lock = threading.Lock()


def telemetry() -> dict:
    """2026-11-10 (refactor): the latest telemetry as a copy, read under the lock - one place for the snapshot that
    40 mixins wrote out by hand. Reads the module's state at call time (the tests swap it)."""
    with lock:
        return dict(state.get("data") or {})


def parked(d: dict, max_speed: float = 0.5) -> bool:
    """2026-11-10 (refactor): stopped (|speed| under max_speed m/s) with the parking brake on, from a telemetry dict;
    False when the speed is not known."""
    sp = d.get("truck.speed")
    return isinstance(sp, (int, float)) and abs(sp) < max_speed and d.get("truck.brake.parking") is True


def core_event(key: str) -> dict:
    """2026-11-10 (refactor): the latest event of that name from the core ("spf.kitchen", ...) as a copy; {} without a
    session. A reader that compares event objects by identity must not use this (it copies)."""
    s = session
    if s is None:
        return {}
    with s._lock:  # noqa: SLF001
        return dict(s.last_events.get(key) or {})


session: SpfSession | None = None
conn_lock = threading.Lock()
current_conn = None  # the probe connection, used to send CHARGE commands
api = None  # companion.ui_api.UiApi, created in main()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def on_trigger(evidence):                 # a trigger_runtime.TriggerEvidence (Real Economy)
    item = {
        "ts": _now(),
        "trigger_id": evidence.trigger_id,
        "source": evidence.source,
        "predicate": evidence.predicate,
        "result": evidence.result,
        "action": evidence.action,
        "capability": evidence.capability,
        "evidence": evidence.evidence,
    }
    with lock:
        state["triggers"].append(item)
        state["triggers"] = state["triggers"][-50:]
        state["trigger_count"] += 1


def on_rule(outcome):                    # an expense_rules.RuleOutcome (Real Economy)
    item = dict(outcome.as_dict(), ts=_now())
    with lock:
        state["rules"].append(item)
        state["rules"] = state["rules"][-50:]
        state["intents_added"] += len(outcome.transactions)


def make_session(args) -> SpfSession:
    # 0.74.26 (docs/MODULAR_BASE.md): the rules and the expense store are Real Economy's - loaded by name, so a
    # build without them reads the game and charges nothing
    import importlib
    rules = store = None
    try:
        if args.rules:
            rules = importlib.import_module("companion.expense_rules").RuleSet.from_file(Path(args.rules))
        if args.store:
            store = importlib.import_module("companion.expense_store").ExpenseStore(Path(args.store))
    except ImportError:
        rules = store = None
    session_dir = None if args.no_record else new_session_dir(Path(args.sessions_dir))
    return SpfSession(
        rules=rules,
        store=store,
        session_dir=session_dir,
        runtime_config={
            "refuel_min_gain": 5.0,
            "refuel_min_gain_l": 5.0,
            "time_skip_min_jump": 120.0,
        },
        on_trigger=on_trigger,
        on_rule=on_rule,
        memory_path=Path(args.store).parent / "purchase_times.json" if args.store else None,
    )


def receiver():
    global current_conn
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            # Windows: SO_REUSEADDR would let a second instance bind the same
            # port silently; exclusive use makes a second instance fail loudly.
            server.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            server.bind((HOST, TCP_PORT))
        except OSError as exc:
            with lock:
                state["last_error"] = (f"Port {TCP_PORT} is already in use (is Trucker Life already running?): {exc}")
            print("Cannot listen:", exc)
            return
        server.listen(4)
        print("SPF Probe IPC listening on %s:%s" % (HOST, TCP_PORT))
        while True:
            conn, addr = server.accept()
            print("SPF connected:", addr)
            with lock:
                state["connected"] = True
                state["conn_messages"] = 0          # 0.61: state messages on this connection (old-probe check)
                state["weather_api"] = None
                state["phone"] = None
            with conn_lock:
                current_conn = conn
            try:
                _serve_connection(conn)
            except OSError as exc:  # e.g. ConnectionResetError when ATS exits abruptly
                print("SPF connection error:", exc)
            finally:
                with conn_lock:
                    current_conn = None
                conn.close()
            with lock:
                state["connected"] = False
                state["mp"] = None
                state["weather_api"] = None
                state["phone"] = None
            print("SPF disconnected")


# 0.38: multiplayer kill-switch. Commands that change the game are never sent unless the probe said "single
# player" (mp == "None"). Fail closed: an older probe that does not report it, or no message yet = blocked.
WRITE_VERBS = frozenset({"CHARGE", "CREDIT", "TRAFFIC", "SKIP", "CAM", "WEATHER", "WEATHER_RELEASE", "WEATHERFX", "SKY",
                         "SPAWN", "WALK"})


def multiplayer() -> str | None:
    """None in single player; otherwise why writes are off ("Convoy", "TruckersMP", "unknown")."""
    with lock:
        mp = state.get("mp")
    return None if mp == "None" else (mp or "unknown")


def world_active() -> bool:
    """0.74.22.3 (the maintainer: "the keys the app holds still do not work" - Backspace in the game's input wizard): the game
    shows a world we drive in - not its pause or menus, not the main menu after a world was left, and not the main menu
    right after the start either (no world loaded yet: the probe has no game state, paused is null). The app's own keys
    are taken only then."""
    with lock:
        if not state.get("connected"):
            return False
        paused = (state.get("data") or {}).get("game.paused")
        world = state.get("world_loaded")
    if world is False or paused is True:
        return False
    return not (world is None and paused is None)


def send_command(line: str) -> bool:
    """Send one command line to the connected probe. False if not connected, or a write while in multiplayer."""
    if line.strip().split(" ", 1)[0] in WRITE_VERBS and multiplayer():
        return False
    with conn_lock:
        if current_conn is None:
            return False
        try:
            current_conn.sendall((line.strip() + "\n").encode("utf-8"))
            return True
        except OSError:
            return False


# 0.80.0 / core 0.9.64 (the maintainer 2026-11-06: "at any time skip a loading screen + an explanation + an animated icon,
# like the sleep"): the waiting screen over the next skip(s) - the icon of what happens, a title, the why; an older core
# ignores the line and still skips behind its black.
SKIP_KINDS = ("sleep", "load", "unload", "wait", "cook", "repair", "check", "rest", "wash")   # wash: core 0.9.65

# dev 2026-11-07 (LAB; the maintainer's pictures): a picture behind the waiting screen (core 0.9.67 SKIPBG).
# assets/wait_screens/<1080p|2k|4k>/<name>.jpg - the core takes the size for the game's height (a missing size = the
# next smaller one). Each kind's own picture; a caller may name another (the spare tyre = wait_tyre).
SKIP_PICTURES = {"sleep": "wait_sleep", "load": "wait_load", "unload": "wait_unload", "wait": "wait_noload",
                 "cook": "wait_cook", "repair": "wait_repair", "check": "wait_check", "rest": "wait_rest",
                 "wash": "wait_wash"}
skip_picture_gate = None          # the app sets it: lambda -> bool (the LAB shown); None = no pictures
_skip_picture_on = False          # a picture was sent: the next screen without one clears it (none sent = 0.80.0's lines)


def skip_picture_dir() -> Path | None:
    try:
        from . import res
        d = Path(res.find("assets", "wait_screens"))
    except Exception:  # noqa: BLE001 - no assets in this build
        return None
    return d if d.is_dir() else None


def _skip_picture(kind: str, picture: str | None) -> bool:
    """SKIPBG before SKIPFX: the picture, or "0" when one was shown before (an old one never stays behind another
    screen). Without the LAB nothing is sent - the lines stay 0.80.0's."""
    global _skip_picture_on
    name, d = picture or SKIP_PICTURES.get(kind, ""), None
    try:
        on = bool(skip_picture_gate and skip_picture_gate())
    except Exception:  # noqa: BLE001
        on = False
    if on and name:
        d = skip_picture_dir()
    if d is not None and any((d / size / f"{name}{ext}").is_file() for size in ("1080p", "2k", "4k")
                             for ext in (".jpg", ".png")):
        _skip_picture_on = True
        return send_command(f"SKIPBG {d}\t{name}")
    return _skip_picture_clear()


def _skip_picture_clear() -> bool:
    global _skip_picture_on
    if not _skip_picture_on:
        return False
    _skip_picture_on = False
    return send_command("SKIPBG 0")


def skip_screen(kind: str, title: str = "", text: str = "", minutes: float | None = None,
                picture: str | None = None) -> bool:
    """``minutes``: how long the skip(s) will move the game clock - the core fills its progress bar by it.
    ``picture``: another picture than the kind's own (assets/wait_screens; LAB)."""
    kind = kind if kind in SKIP_KINDS else "wait"
    _skip_picture(kind, picture)
    title = " ".join(str(title or "").split())[:80]
    text = " ".join(str(text or "").split())[:400]
    end = ""
    if isinstance(minutes, (int, float)) and minutes > 0:
        with lock:
            gt = (state.get("data") or {}).get("game.time")
        if isinstance(gt, (int, float)):
            end = f"\t{int(gt + minutes)}"
    return send_command(f"SKIPFX {kind} {title}\t{text}{end}")


def skip_screen_off() -> bool:
    _skip_picture_clear()
    return send_command("SKIPFX 0")


def skip_screen_off_later(root, ms: int = 7000) -> None:
    """Take the waiting screen away once the picture is back (a Tk root's timer; nothing without one)."""
    try:
        if root is not None:
            root.after(ms, skip_screen_off)
    except Exception:  # noqa: BLE001 - no Tk (tests) / the window is gone
        pass


def dev_inbox(data_dir, poll_s: float = 0.5) -> None:
    """0.74.25.52, dev builds only: lines written to <data>/dev_core_cmd.txt go to the core (one per line, the file is
    emptied), each logged to dev_core_cmd.log - so a test on this PC can drive the core through the running app."""
    from companion import edition
    if not edition.dev():
        return
    inbox, log = Path(data_dir) / "dev_core_cmd.txt", Path(data_dir) / "dev_core_cmd.log"
    while True:
        time.sleep(poll_s)
        try:
            lines = [x.strip() for x in inbox.read_text(encoding="utf-8").splitlines() if x.strip()]
        except OSError:
            continue
        if not lines:
            continue
        try:
            inbox.write_text("", encoding="utf-8")
            with open(log, "a", encoding="utf-8") as f:
                for x in lines:
                    f.write(f"{_now()} {'sent' if send_command(x) else 'NOT SENT'} {x}\n")
        except OSError:
            pass


def _serve_connection(conn):
    """Read newline-delimited JSON from one probe connection until it closes."""
    with conn:
        buf = b""
        while True:
            chunk = conn.recv(65536)
            if not chunk:
                break
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                if not line.strip():
                    continue
                try:
                    payload = json.loads(line)
                except Exception as exc:
                    print("Bad JSON:", exc)
                    if session is not None:
                        session.handle_line(line)  # recorded as bad_json
                    continue

                flat = {}
                if session is not None:
                    try:
                        session.handle_payload(payload)
                    except Exception as exc:  # never kill the receiver thread
                        print("Session error:", type(exc).__name__, exc)
                        with lock:
                            state["last_error"] = f"{type(exc).__name__}: {exc}"
                    flat = dict(session.state)
                if isinstance(payload, dict):
                    flat["event"] = payload.get("event")

                if isinstance(payload, dict) and payload.get("event") == "weather_result":
                    with lock:                     # 0.61: answers to WEATHER / WEATHER_RELEASE, read by the app
                        state["weather_results"] = (state.get("weather_results", []) +
                                                    [payload.get("event_data") or {}])[-20:]
                if isinstance(payload, dict) and payload.get("event") == "wq_result":
                    with lock:                     # 0.74.23.43: answers to WQ (probe 0.9.5, world_query.hpp)
                        state["wq_results"] = (state.get("wq_results", []) +
                                               [payload.get("event_data") or {}])[-10:]
                if isinstance(payload, dict) and payload.get("event") == "tyre_result":
                    with lock:                     # 0.74.25.3: answers to TYRE (core 0.9.10, tyre_live.hpp)
                        state["tyre_results"] = (state.get("tyre_results", []) +
                                                 [payload.get("event_data") or {}])[-10:]
                if isinstance(payload, dict) and payload.get("event") == "world_result":
                    with lock:                     # 0.74.25.51: answers to WORLD (core 0.9.39, world_live.hpp)
                        state["world_results"] = (state.get("world_results", []) +
                                                  [payload.get("event_data") or {}])[-10:]
                if isinstance(payload, dict) and payload.get("event") == "fuel_result":
                    with lock:                     # 0.74.25.48: answers to FUEL (core 0.9.37, fuel_live.hpp)
                        state["fuel_results"] = (state.get("fuel_results", []) +
                                                 [payload.get("event_data") or {}])[-10:]
                if isinstance(payload, dict) and payload.get("event") == "phys_result":
                    with lock:                     # 0.74.23.42: answers to PHYS (probe 0.9.4, live_physics.hpp)
                        state["phys_results"] = (state.get("phys_results", []) +
                                                 [payload.get("event_data") or {}])[-10:]
                if isinstance(payload, dict) and payload.get("event") == "game_action":
                    with lock:                     # 0.71: Enter did something in the game (refuel, service...)
                        state["game_action_at"] = time.time()
                if isinstance(payload, dict) and payload.get("event") == "walk_state":
                    with lock:                     # 0.71: the walk-around (probe 0.8.0): walking / in_cab / refused
                        state["walk_state"] = dict(payload.get("event_data") or {}, at=time.time())
                if isinstance(payload, dict) and payload.get("event") == "walk_info":
                    with lock:                     # 0.70.3: walk-around phase A readout (probe 0.7.11 WALK watch)
                        state["walk_line"] = str((payload.get("event_data") or {}).get("line") or "")
                if isinstance(payload, dict) and payload.get("event") in ("world_ready", "world_unloaded"):
                    with lock:                     # 0.74.20: in a world (driving) or in the main menu (keys stand down)
                        state["world_loaded"] = payload.get("event") == "world_ready"
                if isinstance(payload, dict) and payload.get("event") == "spawn_result":
                    with lock:                     # 0.70.2: what the game answered to SPAWN (probe 0.7.10)
                        line = str((payload.get("event_data") or {}).get("line") or "")
                        state["spawn_lines"] = (state.get("spawn_lines", []) + [line])[-40:]
                if isinstance(payload, dict) and payload.get("event") in ("charge_result", "credit_result"):
                    key = "credit_results" if payload.get("event") == "credit_result" else "charge_results"
                    with lock:
                        state.setdefault(key, []).append(payload.get("event_data") or {})
                with lock:
                    state["last_message"] = payload
                    state["data"] = flat
                    state["messages"] += 1
                    if isinstance(payload, dict):
                        state["mp"] = payload.get("mp")       # probe 0.5.9+; absent = unknown = writes off
                        cp = payload.get("compat")            # core 0.9.58+: the ATS build, what is off on it
                        state["compat"] = cp if isinstance(cp, dict) else None
                        state["conn_messages"] = state.get("conn_messages", 0) + 1
                        wa = payload.get("weather_api")       # probe 0.6.0+; absent = no weather support
                        state["weather_api"] = wa if isinstance(wa, dict) else None
                        if isinstance(payload.get("phone"), dict):
                            state["phone"] = payload["phone"]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # keep the console readable
        pass

    def _json(self, status: int, obj) -> None:
        body = json.dumps(obj, separators=(",", ":"), default=str).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if api is None or not api.handles(self.path):
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(min(length, 2_000_000)) if length > 0 else b""
        status, obj = api.dispatch("POST", self.path, self.headers, body)
        self._json(status, obj)

    def do_GET(self):
        if api is not None and api.handles(self.path):
            status, obj = api.dispatch("GET", self.path, self.headers, b"")
            self._json(status, obj)
            return
        if self.path == "/api/state":
            with lock:
                body = json.dumps(state, separators=(",", ":")).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path == "/api/triggers":
            with lock:
                body = json.dumps(
                    {"count": state["trigger_count"], "items": state["triggers"]},
                    separators=(",", ":"),
                ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return

        path = "/index.html" if self.path in ("/", "") else self.path
        file = (ROOT / path.lstrip("/")).resolve()
        if ROOT not in file.parents and file != ROOT:
            self.send_error(403)
            return
        if not file.is_file():
            self.send_error(404)
            return
        data = file.read_bytes()
        types = {
            ".html": "text/html; charset=utf-8",
            ".js": "text/javascript; charset=utf-8",
            ".css": "text/css; charset=utf-8",
        }
        self.send_response(200)
        self.send_header("Content-Type", types.get(file.suffix, "application/octet-stream"))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)


def build_parser(parser: argparse.ArgumentParser | None = None) -> argparse.ArgumentParser:
    parser = parser or argparse.ArgumentParser(description="SPF Probe dashboard / live listener")
    parser.add_argument("--rules", default=None, help="IF/THEN/ELSE rules JSON (omit = observe only)")
    parser.add_argument("--store", default=None, help="expense store JSON for charge intents")
    parser.add_argument("--sessions-dir", default="./sessions", help="where session recordings go")
    parser.add_argument("--no-record", action="store_true", help="do not record the session to disk")
    parser.add_argument("--http-port", type=int, default=HTTP_PORT)
    return parser


def main(argv=None, args=None):
    global session, api
    if args is None:
        args = build_parser().parse_args(argv)
    if args.store and not args.rules:
        print("--store without --rules records nothing; pass --rules too.")
    session = make_session(args)
    if getattr(args, "store", None) and getattr(args, "rules", None) and session.rules is not None:
        import importlib
        UiApi = importlib.import_module("companion.ui_api").UiApi      # 0.74.26: Real Economy's (by name)
        ats_dir = getattr(args, "ats_dir", None)
        if not ats_dir:
            import os
            ats_dir = Path(os.environ.get("USERPROFILE") or Path.home()) / "Documents" / "American Truck Simulator"
        api = UiApi(rules_path=Path(args.rules), ats_dir=Path(ats_dir), port=args.http_port,
                    get_session=lambda: session)
    with lock:
        state["session_dir"] = str(session.session_dir) if session.session_dir else None
    if session.session_dir:
        print("Recording session to", session.session_dir)
    threading.Thread(target=receiver, daemon=True).start()
    server = ThreadingHTTPServer((HOST, args.http_port), Handler)
    url = "http://%s:%s" % (HOST, args.http_port)
    print("ATS Driver Expenses: " + url)
    if getattr(args, "open_browser", False):
        import webbrowser
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        summary = session.close()
        print(json.dumps({"session": state["session_dir"], **summary}, indent=2, default=str))


if __name__ == "__main__":
    main()
