"""0.56: the web UIs (v6 "Shift", v7 "Logbook") - a local server, the window, and the app side.

* Server: 127.0.0.1 only (never the LAN), a random token in the URL; GET /api/state = the ui_state snapshot,
  POST /api/do = a button / a setting / an apply. Static pages from companion/web/<skin>/.
* Window: Microsoft Edge in app mode (`msedge --app=...`, part of Windows 10/11 - nothing to install) with its own
  profile folder, so it is a plain window, not a browser tab. No Edge: the default browser. The Tk window (v5) is
  hidden while a web skin is on and comes back when v5 is chosen; closing the web window closes the app like v5's X.
* App side (WebUiMixin): builds the snapshot on the Tk thread, runs the requests from the pages there too (the server
  thread only queues them), so a page can never do more than the v5 buttons and settings can.
"""
from __future__ import annotations

import json
import mimetypes
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

WEB = Path(__file__).resolve().parent / "web"
SKINS = ("v6", "v7")                 # 2026-11-10: v5 (the old Tk window) is gone
WEB_SKINS = ("v6", "v7")
BUTTONS = {"cb_police", "cb_accident", "cb_roadwork", "cb_traffic", "cb_debris", "cb_weather", "weigh",
           "phone", "phone_next", "announce"}
MAX_BODY = 65536                    # 0.69: the price list is saved in one request
# WEB-04 (audit 2026-11-03): the buttons a card's panel draws (common/settings.js panelHtml) - allowed on a card with
# that panel only. upd_pick installs only a version of the list the updater fetched (Updates > list: the signed
# releases of this build's channel); ms_set / ms_restore only a key the mod's own file already has (mods_settings).
PANEL_ACTIONS = {"versions": {"upd_pick"}, "modcfg": {"ms_set", "ms_restore"}}
# WEB-06 (audit 2026-11-03): the pages' policy. Scripts only from this server (no inline script, no on*= handler: an
# injected <img onerror> does not run); pictures from any https host (the map's tiles: OSM, NASA GIBS, IEM, EUMETSAT,
# RainViewer), fetch() only here and to the two outside APIs the map asks itself (NWS alerts, the OSRM route). The
# in-window overlays are our own pages in an iframe; nobody else may frame them.
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' https: data: blob:; "
       "connect-src 'self' https://api.weather.gov https://router.project-osrm.org; font-src 'self' data:; "
       "frame-src 'self'; frame-ancestors 'self'; object-src 'none'; base-uri 'none'; form-action 'none'")


def _panels():
    """0.74.26 (docs/MODULAR_BASE.md): the price / tag / truck panels are Real Economy's (ui_panels.py) - loaded by
    name; None in a build without them."""
    import importlib
    try:
        return importlib.import_module(".ui_panels", __package__ or "companion")
    except ImportError:
        return None


class _Server(ThreadingHTTPServer):
    # 0.69: on Windows SO_REUSEADDR lets a second server bind a port that is in use - requests then went to the other
    # process (a test found it). One owner per port.
    allow_reuse_address = False
    daemon_threads = True


class UiServer:
    def __init__(self, token: str | None = None):
        # 0.74.26: TL_UI_TOKEN (environment) = a known token, to open the pages in a browser while testing layouts
        self.token = token or os.environ.get("TL_UI_TOKEN") or secrets.token_urlsafe(16)
        self.lock = threading.Lock()
        self.state: dict = {}
        self.requests: deque = deque(maxlen=50)
        self.server: ThreadingHTTPServer | None = None
        self.port: int | None = None
        self.calendar_fn = None            # 0.73.98: ym -> the calendar month (calendar_view.for_app), set by the app
        self.fleet_fn = None               # 0.74.11: () -> the fleet snapshot (fleet_ui.fleet_view)
        self.wind_fn = None                # 0.74.26: () -> the wind / temperature grid (wind_ui.wind_web)

    def update(self, state: dict) -> None:
        body = json.dumps(state, default=str)
        with self.lock:
            self.state_json = body

    def set_panel(self, name: str, data: dict) -> None:
        body = json.dumps(data, default=str)
        with self.lock:
            self.panel_json[name] = body

    def set_schema(self, schema: dict, dev: bool = False) -> None:
        body = json.dumps(schema, default=str)
        with self.lock:
            if dev:
                self.schema_dev_json = body                 # 0.74.25.29: the Dev Tools window's (debug cards only)
            else:
                self.schema_json = body

    def take(self) -> list[dict]:
        with self.lock:
            out = list(self.requests)
            self.requests.clear()
        return out

    def url(self, skin: str) -> str:
        return f"http://127.0.0.1:{self.port}/{skin}/?k={self.token}"

    def window_url(self, skin: str) -> str:
        """The address a window (Edge, the default browser) opens. WEB-07: the token rides in the fragment (#k=), which
        no browser sends to a server or in a Referer; the page keeps it for its tab and takes it out of the address bar
        and the history entry (common/core.js). The API still takes it as ?k= (the pages add it to each request)."""
        return f"http://127.0.0.1:{self.port}/{skin}/#k={self.token}"

    def plain(self, url: str) -> str:
        """url without the token, for the log."""
        return url.split("#")[0].split("?")[0]

    def start(self) -> bool:
        if self.server is not None:
            return True
        web = self
        self.state_json = "{}"
        self.schema_json = "{}"
        self.schema_dev_json = "{}"
        self.dev_seen = 0.0                         # 0.74.25.29: when the Dev Tools window last asked (monotonic)
        self.panel_json = {}
        self.roads = None                           # 0.69.10: a PhoneMap for the road tiles (set by the app)
        self.tiles = None                           # 0.74.26: the map's tiles kept on disk (tile_cache.TileCache)

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, body: bytes, ctype: str, cache: str = "no-store"):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", cache)
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")          # WEB-06: no address goes out in a Referer
                if ctype.startswith("text/html"):
                    self.send_header("Content-Security-Policy", CSP)
                    self.send_header("X-Frame-Options", "SAMEORIGIN")
                self.end_headers()
                self.wfile.write(body)

            def _ok_token(self, q) -> bool:
                return secrets.compare_digest((q.get("k") or [""])[0], web.token)

            def _ours(self) -> set:
                return {f"127.0.0.1:{web.port}", f"localhost:{web.port}"}

            def _ok_host(self) -> bool:
                """WEB-05: a request names this server (DNS rebinding sends the attacker's host name)."""
                return (self.headers.get("Host") or "").strip().lower() in self._ours()

            def _ok_post(self) -> bool:
                """WEB-05: /api/do takes JSON only (a cross-site <form> cannot send it without a CORS preflight, which
                this server never answers), and from our own pages when the browser says where it comes from."""
                if self.headers.get_content_type() != "application/json":
                    return False
                origin = self.headers.get("Origin")
                return origin is None or origin.strip().lower() in {"http://" + h for h in self._ours()}

            def do_POST(self):  # noqa: N802
                u = urlparse(self.path)
                q = parse_qs(u.query)
                if u.path != "/api/do" or not self._ok_token(q) or self.client_address[0] != "127.0.0.1" \
                        or not self._ok_host() or not self._ok_post():
                    return self._send(403, b'{"ok":false}', "application/json")
                n = int(self.headers.get("Content-Length") or 0)
                if n <= 0 or n > MAX_BODY:
                    return self._send(400, b'{"ok":false}', "application/json")
                try:
                    req = json.loads(self.rfile.read(n))
                except ValueError:
                    return self._send(400, b'{"ok":false}', "application/json")
                if not isinstance(req, dict) or not isinstance(req.get("a"), str):
                    return self._send(400, b'{"ok":false}', "application/json")
                with web.lock:
                    web.requests.append(req)
                self._send(200, b'{"ok":true}', "application/json")

            def do_GET(self):  # noqa: N802
                u = urlparse(self.path)
                q = parse_qs(u.query)
                if self.client_address[0] != "127.0.0.1" or not self._ok_host():
                    return self._send(403, b"local only", "text/plain")
                if u.path.startswith("/api/roads/"):             # 0.69.10: OSM road lines over the satellite
                    if not self._ok_token(q) or web.roads is None:
                        return self._send(403, b"", "text/plain")
                    try:
                        z, x, y = (int(v) for v in u.path[len("/api/roads/"):].split("/"))
                        if not (3 <= z <= 18 and 0 <= x < 2 ** z and 0 <= y < 2 ** z):
                            raise ValueError
                        return self._send(200, web.roads.road_tile(z, x, y), "image/png")
                    except Exception:  # noqa: BLE001 - offline / bad path: no lines on that tile
                        return self._send(404, b"", "text/plain")
                if u.path == "/api/tile":                       # 0.74.26: a map tile from the disk cache
                    src = (q.get("u") or [""])[0]
                    if not self._ok_token(q):
                        return self._send(403, b"", "text/plain")
                    from . import tile_cache
                    if tile_cache.rule(src) is None:
                        return self._send(404, b"", "text/plain")
                    if web.tiles is None:                       # no cache here: the provider's own address
                        self.send_response(302)
                        self.send_header("Location", src)
                        self.send_header("Referrer-Policy", "no-referrer")
                        self.end_headers()
                        return
                    got = web.tiles.get(src)
                    if not got:
                        return self._send(404, b"", "text/plain")
                    return self._send(200, got[0], got[1], "private, max-age=300")
                if u.path == "/api/panel":                      # 0.69: prices / tags / cab type window
                    if not self._ok_token(q):
                        return self._send(403, b'{"error":"token"}', "application/json")
                    with web.lock:
                        body = web.panel_json.get((q.get("p") or [""])[0], "{}").encode()
                    return self._send(200, body, "application/json")
                if u.path == "/api/calendar":                   # 0.73.98: one month of the game calendar
                    if not self._ok_token(q) or web.calendar_fn is None:
                        return self._send(403, b'{"error":"token"}', "application/json")
                    try:
                        body = json.dumps(web.calendar_fn((q.get("m") or [""])[0][:7]), default=str).encode()
                    except Exception as e:  # noqa: BLE001 - the page shows the error instead of a blank calendar
                        body = json.dumps({"error": str(e)}).encode()
                    return self._send(200, body, "application/json")
                if u.path == "/api/fleet":                      # 0.74.11: Fleet F1
                    if not self._ok_token(q) or web.fleet_fn is None:
                        return self._send(403, b'{"error":"token"}', "application/json")
                    try:
                        body = json.dumps(web.fleet_fn(), default=str).encode()
                    except Exception as e:  # noqa: BLE001
                        body = json.dumps({"error": str(e)}).encode()
                    return self._send(200, body, "application/json")
                if u.path == "/api/wind":                       # 0.74.26: the map's wind / temperature layer
                    if not self._ok_token(q) or web.wind_fn is None:
                        return self._send(403, b'{"error":"token"}', "application/json")
                    try:
                        body = json.dumps(web.wind_fn()).encode()
                    except Exception as e:  # noqa: BLE001
                        body = json.dumps({"error": str(e)}).encode()
                    return self._send(200, body, "application/json")
                if u.path in ("/api/state", "/api/schema"):
                    if not self._ok_token(q):
                        return self._send(403, b'{"error":"token"}', "application/json")
                    dev = (q.get("dev") or [""])[0] == "1"
                    if dev:
                        web.dev_seen = time.monotonic()
                    with web.lock:
                        body = (web.state_json if u.path == "/api/state" else
                                web.schema_dev_json if dev else web.schema_json).encode()
                    return self._send(200, body, "application/json")
                path = u.path.lstrip("/") or "v6/"
                if path.endswith("/"):
                    path += "index.html"
                base = WEB
                if path.startswith("devtools/"):           # 0.74.25.29: the Dev Tools page (dev builds only)
                    from . import edition
                    if not edition.dev():
                        return self._send(404, b"not found", "text/plain")
                    base, path = edition.DEVTOOLS / "web", path[len("devtools/"):]
                f = (base / path).resolve()
                if base.resolve() not in f.parents or not f.is_file():
                    return self._send(404, b"not found", "text/plain")
                ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
                if ctype.startswith("text/") or ctype in ("application/javascript", "image/svg+xml"):
                    ctype += "; charset=utf-8"
                self._send(200, f.read_bytes(), ctype)

        for port in (37661, 0):                      # a fixed port when free (Edge remembers the window size per origin)
            try:
                self.server = _Server(("127.0.0.1", port), Handler)
                break
            except OSError:
                continue
        if self.server is None:
            return False
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return True

    def stop(self) -> None:
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.server = None


def edge_path() -> str | None:
    if sys.platform != "win32":
        return shutil.which("microsoft-edge") or shutil.which("chromium") or shutil.which("google-chrome")
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if base:
            p = Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
            if p.is_file():
                return str(p)
    return shutil.which("msedge")


def open_window(url: str, profile: Path, size=(1440, 900), position=None) -> subprocess.Popen | None:
    """A plain app window on url (Edge app mode, its own profile). None = opened in the default browser instead."""
    if os.environ.get("ATS_NO_WINDOWS") == "1":       # 0.69.7: the publish start-up test opens no windows
        return None
    exe = edge_path()
    if exe:
        profile.mkdir(parents=True, exist_ok=True)
        args = [exe, f"--app={url}", f"--user-data-dir={profile}", f"--window-size={size[0]},{size[1]}",
                "--no-first-run", "--no-default-browser-check", "--disable-features=Translate"]
        if position is not None:
            args.append(f"--window-position={position[0]},{position[1]}")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            return subprocess.Popen(args, creationflags=flags)
        except OSError:
            pass
    import webbrowser
    webbrowser.open(url)
    return None


class WebUiMixin:
    """The app side of the web skins. Needs: self.root, self.settings, self.t, self._log, self._run, self.data_dir."""

    def _web_skin(self) -> str:
        from .edition import edition
        if edition() == "base":                          # 0.74.26: Base = the Dashboard look (v6) until v7 has a Base page set
            return "v6"
        s = self.settings.get("ui_skin") or "v6"
        return s if s in SKINS else "v6"

    def _web_engine(self, skin: str):
        """Start the local server and the page feed for a web skin, no window. Returns the UiServer (None = no port)."""
        srv = getattr(self, "ui_server", None)
        if srv is None:
            srv = self.ui_server = UiServer()
            if not srv.start():
                self._log("Web UI: no free local port - staying on v5")
                self.ui_server = None
                return None
            from . import edition
            edition.write_endpoint(self.data_dir, srv.port, srv.token)      # 0.74.25.29: for the Dev Tools window
        self._web_roads(srv)
        from . import calendar_view
        srv.calendar_fn = lambda ym: calendar_view.for_app(self, ym)     # 0.73.98: the Calendar page
        if hasattr(self, "fleet_view"):
            srv.fleet_fn = self.fleet_view                                # 0.74.11: the Fleet page
        if hasattr(self, "wind_web"):
            srv.wind_fn = self.wind_web                                   # 0.74.26: the map's wind / temperature
        self._web_feed(force=True)
        if not getattr(self, "_web_watch_on", False):
            self._web_watch_on = True
            self.root.after(500, self._web_watch)
        return srv

    def _web_start(self, skin: str | None = None):
        """Show the chosen web skin (start the server and the window, hide the Tk window)."""
        skin = skin or self._web_skin()
        if skin not in WEB_SKINS:
            return self._web_stop()
        srv = self._web_engine(skin)
        if srv is None:
            self.root.deiconify()                       # 0.73.79: show the v5 window again as the fallback
            return
        if getattr(self, "_hosted", False):
            # 0.73.80: one in-app WebView2 window owns the UI (desktop_ui._run_hosted) - just point it at the skin.
            self._web_shown = skin
            self._host_show(srv.url(skin))
            self._log(f"Web UI {skin} (hosted): {srv.plain(srv.url(skin))}")
            return
        old = getattr(self, "_web_proc", None)
        self._web_proc = None
        if old is not None and old.poll() is None:
            old.terminate()
            try:
                old.wait(timeout=4)                     # same profile folder: the new window must not join the old one
            except subprocess.TimeoutExpired:
                old.kill()
        if os.environ.get("ATS_UI_DEMO") == "1":           # screenshots: the full address (token) in the log
            self._log(f"Web UI demo URL: {srv.window_url(skin)}")
            self._web_proc, self._web_shown = None, skin
            return
        self._web_proc = open_window(srv.window_url(skin), Path(self.data_dir) / "webui")
        self._web_t0 = time.monotonic()
        self._web_shown = skin
        self._log(f"Web UI {skin}: {srv.plain(srv.url(skin))}" + ("" if self._web_proc else " (default browser)"))
        if self._web_proc is not None:
            self.root.withdraw()

    def _host_show(self, url: str):
        """0.73.80: navigate the hosted WebView2 window to url (set by desktop_ui._run_hosted)."""
        win = getattr(self, "_webview_window", None)
        if win is None:
            return
        try:
            win.load_url(url)
        except Exception as e:  # noqa: BLE001 - a failed navigation must not stop the app
            self._log(f"Web UI host navigate failed: {type(e).__name__}: {e}")

    def _web_roads(self, srv):
        if srv.roads is None:
            from .phone_map import PhoneMap
            srv.roads = getattr(self, "_phone_map", None) or PhoneMap(self.data_dir)
        if srv.tiles is None:
            from .tile_cache import TileCache
            srv.tiles = TileCache(self.data_dir / "tiles")
            try:                                     # 2026-11-06 (the maintainer): the map's tiles drawn ahead, by themselves
                from . import map_prefetch
                map_prefetch.start(self, srv.tiles)
            except Exception as e:  # noqa: BLE001 - the map works without it, tile by tile
                self._log(f"Map prefetch: not started ({type(e).__name__}: {e})")

    def _web_stop(self, show_tk: bool = True):
        if getattr(self, "_hosted", False):
            # 0.73.80: no Tk window exists under the WebView2 host. Switching to v5 means a clean relaunch into v5.
            if show_tk:
                self._relaunch()
            return
        p = getattr(self, "_web_proc", None)
        self._web_proc = None
        self._web_shown = None
        if p is not None and p.poll() is None:
            p.terminate()
        if show_tk:
            self.root.deiconify()

    def _web_watch(self):
        """Every 0.1 s: run the pages' requests (0.69: was 0.5 s - a click felt slow); when the web window was closed,
        close the app (like v5's X)."""
        self.root.after(100, self._web_watch)
        srv = getattr(self, "ui_server", None)
        if srv is not None:
            for req in srv.take():
                try:
                    self._web_request(req)
                except Exception as e:  # noqa: BLE001 - a bad request must never stop the app
                    self._web_message(f"{type(e).__name__}: {e}", "bad")
        if getattr(self, "_hosted", False):
            if getattr(self, "_host_closing", False):   # the WebView2 window was closed - shut the app down cleanly
                self._host_closing = False
                close = getattr(self, "on_close", None)
                if close:
                    close()
            return                                      # the window's close event drives shutdown, not a proc poll
        p = getattr(self, "_web_proc", None)
        if p is not None and p.poll() is not None and getattr(self, "_web_shown", None):
            self._web_proc = None
            if time.monotonic() - getattr(self, "_web_t0", 0) < 8:
                # the window died at once (Edge blocked / handed off): never close the app for that - show v5 and
                # the page in the default browser instead
                self._log("Web UI: the window did not stay open - v5 shown, the page opened in the browser")
                self.root.deiconify()
                import webbrowser
                webbrowser.open(srv.window_url(self._web_shown))
                return
            self._log("Web UI window closed - closing the app")
            close = getattr(self, "on_close", None)
            if close:
                close()

    def _web_feed(self, force=False):
        srv = getattr(self, "ui_server", None)
        dev_open = srv is not None and time.monotonic() - getattr(srv, "dev_seen", 0.0) < 5   # the Dev Tools window
        if srv is None or (not force and not getattr(self, "_web_shown", None) and not getattr(self, "_map_window", False)
                           and not getattr(self, "_panels_open", None) and not dev_open):
            return
        from . import probe_dashboard
        from . import ui_state
        with probe_dashboard.lock:
            st = json.loads(json.dumps(probe_dashboard.state, default=str))
        d = st.get("data") or {}
        mp = probe_dashboard.multiplayer() if st.get("connected") else None
        from . import release_scope as _rs   # 2026-11-10 (the maintainer: the Tyre sync switch missing in Custom): the schema was
        # built before the Patreon check let the LAB in (LAB_OK) and never again - the LAB's fields stayed out
        rev = f"{self.lang}|{bool(self.settings.get('scope_lab'))}|{bool(_rs.LAB_OK)}"
        if getattr(self, "_web_schema_rev", None) != rev:
            try:
                srv.set_schema(ui_state.schema(self))
                from . import edition
                if edition.dev():
                    srv.set_schema(ui_state.schema(self, dev=True), dev=True)
                self._web_schema_rev = rev
            except Exception as e:  # noqa: BLE001
                self._log(f"Web UI schema failed: {type(e).__name__}: {e}")
        for name in getattr(self, "_panels_open", set()):
            try:
                srv.set_panel(name, _panels().panel_data(self, name))
            except Exception as e:  # noqa: BLE001
                self._log(f"Web UI panel {name} failed: {type(e).__name__}: {e}")
        try:
            srv.update(ui_state.build(self, d, st, mp))
        except Exception as e:  # noqa: BLE001
            self._log(f"Web UI state failed: {type(e).__name__}: {e}")

    def _web_message(self, text: str, style: str = "info"):
        msgs = getattr(self, "_web_messages", None)
        if msgs is None:
            msgs = self._web_messages = deque(maxlen=6)
        msgs.append({"at": time.time(), "text": text, "style": style})

    def _web_request(self, req: dict):
        a = req.get("a")
        if a == "map_window":
            from .map_view import clean_window
            bounds = clean_window(req.get("bounds"))
            if bounds is not None and bounds != self.settings.get("map_window"):
                self.settings.set("map_window", bounds)
            return
        if a == "map_view":
            from .map_view import clean_view
            view = clean_view(req.get("view"))
            if view is not None and view != self.settings.get("map_view"):
                self.settings.set("map_view", view)
            return
        if a == "button" and req.get("b") in BUTTONS and hasattr(self, "_do_button"):   # FW-07: the phone addon's
            self._do_button(req["b"])
            self._web_message(self.t("web_sent"), "good")
        elif a == "setv" and isinstance(req.get("f"), str) and isinstance(req.get("key"), str):
            ok, _now, err = self.set_value(req["f"], req["key"], req.get("value"))
            if err:
                self._web_message(err, "bad")
        elif a == "set" and isinstance(req.get("key"), str):            # the map pages: a plain app setting
            from . import settings_schema as ss
            key = "s." + req["key"]
            from . import tiers                                          # 0.74.26: a Base card hidden from Settings too
            f = next((f for f in ss.all_features() if not tiers.locked(f.id)
                      and (f.on == key or any(x.key == key for x in f.fields))), None)
            if f is not None:
                self.set_value(f.id, key, req.get("value"))
        elif a == "restore" and isinstance(req.get("f"), str):
            self.restore_feature(req["f"])
            self._web_message(self.t("web_defaults"), "good")
        elif a == "action" and isinstance(req.get("f"), str) and isinstance(req.get("id"), str):
            from . import settings_schema as ss
            f = ss.by_id().get(req["f"])
            allowed = ({x for x, _ in f.actions} | {"loy_join", "loy_remove", "maint_done", "classic_panel"}
                       | PANEL_ACTIONS.get(f.panel, set())) if f else set()
            allowed.add("start_game")                     # 0.74.26: the top bar's Start game - Base has no profile card
            if req["id"] in allowed:
                self.run_action(req["f"], req["id"], req.get("arg") if isinstance(req.get("arg"), str) else None)
        elif a == "panel_save" and isinstance(req.get("p"), str):
            if _panels():
                _panels().panel_save(self, req["p"], req)
        elif a == "panel_closed" and isinstance(req.get("p"), str):
            getattr(self, "_panels_open", set()).discard(req["p"])
        elif a == "overlay_close":                                       # 0.73.80: the in-window overlay was closed
            self._host_overlay = None
            self._panels_open = set()
            self._map_window = False
        elif a == "update_now" and hasattr(self, "_update_install"):      # 0.73.82: the startup update banner's button
            self._update_install()
        elif a == "update_dismiss":
            self._web_update = None
        elif a == "mods_rebuild" and hasattr(self, "_mods_rebuild_click"):    # 0.74.9: the "old mods" banner
            self._mods_rebuild_click()
        elif a == "mods_later":
            self._web_mods = None
        elif a == "addon" and hasattr(self, "addon_cmd"):                 # 0.74.26: the Addons tab (addons_ui.py)
            self.addon_cmd(req)
        elif a == "promo" and hasattr(self, "promo_answer"):              # 0.74.26: the promo pop-up's buttons
            self.promo_answer(str(req.get("what") or "later"), req.get("link") if isinstance(req.get("link"), str) else None,
                              req.get("addon") if isinstance(req.get("addon"), str) else None)
        elif a == "about":                                                 # 2026-11-05: the About window
            what = str(req.get("what") or "")
            self._web_about = what if what in ("open", "new", "real", "notices") else False
        elif a == "open" and isinstance(req.get("f"), str) and hasattr(self, "_set_toggle_open"):   # Base: not kept
            self._set_toggle_open(req["f"], bool(req.get("on")), refresh=False)
        elif a == "flevel" and isinstance(req.get("f"), str) and req.get("level") in ("real", "custom"):
            self.feature_level(req["f"], req["level"])          # 0.74.23.24: one card on a level / Custom
        elif a == "glevel" and req.get("level") == "real":
            self.all_levels("real")                             # 2026-11-05: every gameplay card back to Default
            self._web_message(self.t("lv_all_done", lv=self.t("lv_default")), "good")
        elif a == "level" and req.get("level") in ("easy", "medium", "real"):
            from . import presets as pr
            from .settings_schema import CAT_PRESET, PAGE_PRESET
            key = CAT_PRESET.get(req.get("page")) or PAGE_PRESET.get(req.get("page"))
            if key:
                self._preset_save(pr.apply(key, req["level"], self._preset_target()))
                if hasattr(self, "traffic") and hasattr(self, "_traffic_reset"):
                    self._traffic_reset()
        elif a == "duty" and req.get("status") in ("off", "sleeper", "on", "yard", "pc", "pretrip") and hasattr(self, "_duty_set"):
            self._duty_set(req["status"])
        elif a == "log_panel":                                          # 2026-11-08: the live log, only while it shows
            self._log_panel_on = bool(req.get("on"))
        elif a == "alert_ok" and hasattr(self, "_alert_ok"):
            self._alert_ok()
        elif a == "alert_test" and hasattr(self, "_alert_test"):
            self._alert_test()
        self._web_feed(force=True)



    def _panel_open(self, name: str):
        """0.69: the price list / accessory tags / cab type in their own window over v6 / v7 (like the map)."""
        if _panels() is None or name not in _panels().PANELS:
            return
        srv = getattr(self, "ui_server", None)
        if srv is None:
            srv = self.ui_server = UiServer()
            if not srv.start():
                self.ui_server = None
                return
        if not getattr(self, "_web_watch_on", False):
            self._web_watch_on = True
            self.root.after(100, self._web_watch)
        self._panels_open = getattr(self, "_panels_open", set()) | {name}
        if name in ("prices", "truck") and getattr(self, "rules", None) is None and hasattr(self, "load_rules"):
            self.load_rules()
        if getattr(self, "_hosted", False):
            # 0.73.80: show the panel as an in-window overlay (iframe), not a separate Edge window
            self._host_overlay = {"kind": "panel", "name": name,
                                  "url": f"/panels/?k={srv.token}&p={name}"}
            self._web_feed(force=True)
            return
        self._web_feed(force=True)
        url = f"http://127.0.0.1:{srv.port}/panels/?p={name}#k={srv.token}"          # WEB-07: the token in the fragment
        if os.environ.get("ATS_UI_DEMO") == "1":
            self._log(f"Panel demo URL: {url}")
            return
        open_window(url, Path(self.data_dir) / "webpanel", size=(980, 820))

    def _map_open(self):
        """v5 (or any skin): the radar map in its own window - the same local server, a separate Edge window."""
        if self.settings.get("wx_source") != "live":
            self._log(self.t("live_map_only"))
            return
        srv = getattr(self, "ui_server", None)
        if srv is None:
            srv = self.ui_server = UiServer()
            if not srv.start():
                self.ui_server = None
                self._log("Map: no free local port")
                return
        if not getattr(self, "_web_watch_on", False):     # the page's requests are run here, and the snapshot fed
            self._web_watch_on = True
            self.root.after(500, self._web_watch)
        self._map_window = True
        self._web_roads(srv)
        if getattr(self, "_hosted", False):
            # 0.73.80: the radar map as an in-window overlay (iframe), not a separate Edge window
            self._host_overlay = {"kind": "map", "url": f"/map/?k={srv.token}"}
            self._web_feed(force=True)
            return
        self._web_feed(force=True)
        url = f"http://127.0.0.1:{srv.port}/map/#k={srv.token}"                       # WEB-07: the token in the fragment
        if os.environ.get("ATS_UI_DEMO") == "1":
            self._log(f"Map demo URL: {url}")
            return
        p = getattr(self, "_map_proc", None)
        if p is not None:
            if self._map_focus() or p.poll() is None:
                return
        from .map_view import clean_window
        bounds = clean_window(self.settings.get("map_window"))
        if bounds:
            from .ui_util import on_a_monitor as _on_a_monitor
            if not _on_a_monitor(bounds["x"], bounds["y"], bounds["width"], bounds["height"]):
                bounds = None
        self._map_proc = open_window(url, Path(self.data_dir) / "webmap",
                                    size=(bounds["width"], bounds["height"]) if bounds else (1280, 820),
                                    position=(bounds["x"], bounds["y"]) if bounds else None)
        self._map_focus()

    def _map_focus(self, attempt=0):
        """Edge creates its HWND asynchronously; retry briefly without blocking Tk."""
        if sys.platform != "win32":
            return
        p = getattr(self, "_map_proc", None)
        if p is None:
            return False
        from .window_focus import raise_map_window
        owner = self.root.winfo_id() if self.root.winfo_viewable() else 0
        raised = raise_map_window(p.pid, owner)
        if not raised and attempt < 25:
            self.root.after(200, lambda: self._map_focus(attempt + 1))
        return raised
