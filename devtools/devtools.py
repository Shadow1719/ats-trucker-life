"""Trucker Life Dev Tools (0.74.25.29): the debug cards in their own window, next to the running app.

The app (dev build) serves the page and runs every button; this window only shows it. It finds the app through
<data folder>/devtools_endpoint.json (127.0.0.1 port + the page token, written by the app at start).

    pythonw devtools/devtools.py [<data folder>]

Never part of the Base app: the folder devtools/ is left out of a Base build, and without it the app has no debug cards.
"""
import json
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TITLE = "Trucker Life Dev Tools"
WAIT = """<html><body style="background:#090B10;color:#cfd6e4;font:15px Segoe UI,sans-serif;display:flex;
align-items:center;justify-content:center;height:100vh;margin:0;text-align:center"><div><h2>Trucker Life is not running</h2>
<p>Start Trucker Life first - this window connects to it.</p><p style="opacity:.6">Retrying every few seconds...</p></div>
</body></html>"""


def data_dir() -> Path:
    if len(sys.argv) > 1:
        return Path(sys.argv[1])
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "ATSDriverExpenses"


def app_url() -> str | None:
    """The Dev Tools page of the running app, or None when it is not running."""
    try:
        ep = json.loads((data_dir() / "devtools_endpoint.json").read_text(encoding="utf-8"))
        port, token = int(ep["port"]), str(ep["token"])
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state?k={token}&dev=1", timeout=2) as r:
            if r.status != 200:
                return None
        return f"http://127.0.0.1:{port}/devtools/?k={token}&dev=1"
    except (OSError, ValueError, KeyError):
        return None


def edge_window(url: str | None) -> None:
    """0.74.25.41 (the maintainer's PC has no pywebview - the app itself opens its window in Edge app mode there): the same
    here, through the app's own helper (companion/ui_web.open_window), with its own Edge profile."""
    import time
    sys.path.insert(0, str(ROOT))
    from companion.ui_web import open_window
    while not url:                           # the app not running yet: keep looking
        time.sleep(3)
        url = app_url()
    proc = open_window(url, data_dir() / "devtools_edge", size=(1100, 820))
    _log("opened in an Edge window" if proc is not None else "opened in the default browser")


def main() -> None:
    try:
        import webview
    except ImportError:
        edge_window(app_url())
        return
    url = app_url()
    win = webview.create_window(TITLE, url=url, html=None if url else WAIT, width=1100, height=820,
                                min_size=(760, 520), background_color="#090B10")

    def wait_for_app():                      # not running yet: keep looking, then load the page
        import time
        while not url:
            time.sleep(3)
            u = app_url()
            if u:
                win.load_url(u)
                return
    ico = ROOT / "companion" / "assets" / "icon.ico"
    webview.start(wait_for_app, gui="edgechromium", icon=str(ico) if ico.is_file() else None)


def _log(line: str) -> None:
    """0.74.25.39 (the maintainer: "Dev Tools does not open"): a windowless start shows no error - keep it in the data folder."""
    import time
    try:
        with open(data_dir() / "devtools.log", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {line}\n")
    except OSError:
        pass


if __name__ == "__main__":
    _log(f"start: {sys.executable}; webview from: "
         + next((str(Path(d) / "webview") for d in sys.path if d and (Path(d) / "webview").is_dir()), "NOT FOUND"))
    try:
        main()
    except BaseException as e:                       # noqa: BLE001 - the window failed: say why, then stop
        import traceback
        _log("failed: " + "".join(traceback.format_exception(e)).strip().replace("\n", " | "))
        raise
