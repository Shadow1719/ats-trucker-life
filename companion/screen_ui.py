"""0.74.25.32: Trucker Life from inside the game - the app's page over the game (the maintainer: "you must reach the app from
the cab / the game"; later the cab laptop is the trigger). The actions ring (X) has "Laptop"; Esc closes.

The page runs in a hidden Edge (screen_cast.EdgeCast) at 1600 x 900; its frames go to Trucker Life Core through the
shared memory block (screen_cast.ScreenShare) and the core sends the mouse back ("spf.screen_input", handled the
moment it arrives - the 1 s poll would make the mouse feel dead). The hidden Edge stays warm two minutes after the
page closes, so opening it again is instant.
"""
from __future__ import annotations

import threading
import time
from pathlib import Path

from . import probe_dashboard

WARM_S = 120                                   # the hidden Edge kept after the page closes


class ScreenMixin:
    def _screen_state(self) -> dict:
        st = getattr(self, "_scr", None)
        if st is None:
            st = self._scr = {"cast": None, "share": None, "last": 0, "closed_at": None, "starting": False}
        return st

    def _screen_open(self) -> bool:
        """Show the app page over the game (starts the hidden Edge the first time)."""
        st = self._screen_state()
        srv = getattr(self, "ui_server", None)
        if srv is None:
            self._log("Screen: no page server - the app page cannot open in game")
            return False
        st["closed_at"] = None
        probe_dashboard.send_command("SCREEN open")
        if st["cast"] is None and not st["starting"]:
            st["starting"] = True
            threading.Thread(target=self._screen_start, args=(srv.url("v6") + "&ingame=1",), daemon=True).start()
        return True

    def _screen_start(self, url: str) -> None:
        from .screen_cast import EdgeCast, ScreenShare
        from .ui_web import edge_path
        st = self._screen_state()
        try:
            if st["share"] is None:
                st["share"] = ScreenShare()
            share = st["share"]
            edge = edge_path()
            if not edge:
                self._log("Screen: Microsoft Edge not found - the app page cannot open in game")
                return
            cast = EdgeCast(edge, Path(self.data_dir) / "screen_edge", share.put, log=self._log)
            if cast.start(url):
                st["cast"] = cast
                from . import spf_session
                spf_session.SCREEN_HOOK = self._screen_input
                self._log("Screen: the app page is ready in game")
        finally:
            st["starting"] = False

    def _screen_input(self, ev: dict) -> None:
        """The core's mouse (socket thread): every action numbered above the last one seen goes to the page."""
        st = self._screen_state()
        cast = st["cast"]
        acts = ev.get("acts") or []
        from .screen_cast import W, H
        for a in acts:
            try:
                aid, kind, x, y, v = int(a[0]), str(a[1]), float(a[2]), float(a[3]), float(a[4])
            except (TypeError, ValueError, IndexError):
                continue
            if aid <= st["last"]:
                continue
            st["last"] = aid
            if kind == "x":
                st["closed_at"] = time.monotonic()
                continue
            if cast is None:
                continue
            px, py = x * W, y * H
            if kind == "m":
                cast.mouse("move", px, py)
            elif kind == "d":
                cast.mouse("down", px, py)
            elif kind == "u":
                cast.mouse("up", px, py)
            elif kind == "w":
                cast.wheel(px, py, v)

    def _screen_tick(self) -> None:
        """From the 1 s poll: the hidden Edge stops WARM_S after the page closed."""
        st = getattr(self, "_scr", None)
        if not st or st["cast"] is None:
            return
        if not (probe_dashboard.state or {}).get("connected"):          # the game is gone: nothing to show it in
            st["closed_at"] = st["closed_at"] or time.monotonic() - WARM_S
        if st["closed_at"] is not None and time.monotonic() - st["closed_at"] > WARM_S:
            st["cast"].stop()
            st["cast"] = None
            self._log("Screen: the hidden page stopped (closed for 2 minutes)")
