"""0.72: the local radio in the app - the tuner (radio_tuner) follows the truck's real position once a second, the
player (radio_player) plays the station worn down by the signal; R = the next station in reach (the key is only
noticed, not taken from the game). Settings > Cab > Local radio.
0.73.33 (the maintainer): R held = the radio off / on, - / = = volume down / up (held: keeps going). While the radio is off
only a held R is the app's - a short R goes to the game as before; - / = are the game's then."""
from __future__ import annotations

import random

from . import probe_dashboard


def volume_of(settings) -> int:
    """0.73.40: the radio volume 0-100; 0 is a volume, not "unset" (the old `or 60` played 0 % at 60 % and made the
    - key jump from 0 to 55)."""
    v = settings.get("radio_volume")
    try:
        return max(0, min(100, int(round(float(60 if v is None else v)))))
    except (TypeError, ValueError):
        return 60



def _ats_minimized() -> bool:
    """0.74.25.12: the game's window is minimized (the radio is off then)."""
    import sys
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        user32 = ctypes.windll.user32
        hwnd = user32.FindWindowW(None, "American Truck Simulator")
        return bool(hwnd) and bool(user32.IsIconic(hwnd))
    except Exception:  # noqa: BLE001
        return False

class RadioMixin:
    def _radio_cfg(self):
        from .radio_tuner import TunerConfig
        s = self.settings
        raw = s.get("radio_genres") or ""                   # 0.74.26: the picked tags (a list); the old comma text too
        genres = tuple(str(g).strip() for g in (raw if isinstance(raw, (list, tuple)) else str(raw).split(",")) if str(g).strip())
        try:
            scale = max(1.0, min(20.0, float(s.get("radio_scale") or 5)))
        except (TypeError, ValueError):
            scale = 5.0
        return TunerConfig(enabled=bool(s.get("radio_on")), genres=genres, am=s.get("radio_am") is not False,
                           scale=scale)

    def _radio_key_event(self, name: str, kind: str):
        """0.73.33: a radio key from the app's key hook (app_keys): next / held = on-off / volume down, up."""
        s = self.settings
        on = bool(s.get("radio_on"))
        if name == "next" and kind == "long":
            on = not on
            s.set("radio_on", on)
            self._log(f"Radio: {'on' if on else 'off'} (R held)")
            self._radio_ui_sound("act_radio_click")              # 0.73.88: the knob's click, on and off
            if hasattr(self, "_phone_note"):
                self._phone_note("road", "radio", self.t("radio_phone"), self.t("radio_on_t" if on else "radio_off_t"),
                                 "info", sec=3)
        elif ((name == "next" and kind == "short") or (name in ("seek_up", "seek_down") and kind in ("short", "long"))) \
                and on:
            # 0.73.88 (the maintainer): with no genre chosen, next = the next station up the dial (by frequency); the new keys
            # step up / down the dial (within the liked genres when some are chosen)
            no_genres = not s.get("radio_genres")
            self._radio_dir = -1 if name == "seek_down" else 1 if (name == "seek_up" or no_genres) else 0
            self._radio_next = True
        elif name in ("down", "up") and on:
            step = max(1, min(25, int(s.get("radio_vol_step") or 5)))
            before = volume_of(s)
            vol = max(0, min(100, before + (step if name == "up" else -step)))
            if (name == "up" and vol >= 100) or (name == "down" and vol <= 0):
                self._radio_ui_sound("act_radio_beep")           # 0.73.88: the end of the scale (each press there)
            s.set("radio_volume", vol)
            self._log(f"Radio: volume {vol} % ({name}, {kind})")
            p, last = getattr(self, "_radio_player", None), getattr(self, "_radio_last_set", None)
            if p is not None and last:                        # 0.73.38: heard at once, not at the next 1 s tick
                p.set(last[0], last[1], last[2], vol / 100.0, on=True, between=last[3])
            if hasattr(self, "_phone_note") and kind != "repeat":
                self._phone_note("road", "radio", self.t("radio_phone"), self.t("radio_vol_t", v=vol), "info", sec=2)

    def _radio_game_start(self, game_now: bool):
        """0.73.89 (the maintainer: "the radio must be off when the game starts"): each time the game connects, it starts off;
        switched on during the session it stays on."""
        if game_now and not getattr(self, "_radio_game_was", False) and self.settings.get("radio_on"):
            self.settings.set("radio_on", False)
            self._log("Radio: off at the game's start")
        self._radio_game_was = game_now

    def _radio_ui_sound(self, name: str):
        """0.73.88: the radio's own little sounds (click, end-of-scale beep) - bundled WAVs, the Actions volume."""
        ann = getattr(self, "announcer", None)
        if ann is not None:
            ann.play([name])

    def _radio_tick(self):
        """Once a second (the live tick)."""
        with probe_dashboard.lock:
            self._radio_game_start(bool(probe_dashboard.state.get("connected")))
        on = bool(self.settings.get("radio_on"))
        next_now, self._radio_next = getattr(self, "_radio_next", False), False
        if not hasattr(self, "_radio"):
            if not on:
                return
            from .radio_player import RadioPlayer
            from .radio_tuner import Tuner, load
            self._radio = Tuner(load(), self._radio_cfg())
            self._radio_bad: set = set()
            self._radio_fails: list = []
            self._radio_player = RadioPlayer(on_fail=self._radio_failed, on_log=self._log)
            self._radio_last_call = None
        t, player = self._radio, self._radio_player
        cfg = self._radio_cfg()
        changed = cfg.genres != t.cfg.genres
        t.cfg = cfg
        if changed and t.disliked_now():                     # 0.73.2: new liked genres - look for one at once
            t.seek_now(random)
        while self._radio_fails:                          # streams that did not play (the player's thread said so)
            url = self._radio_fails.pop()
            self._radio_bad.update(st.get("id") for st in t.stations if st.get("url") == url)
            t.seek_now(random)
        t.stations = [st for st in t.stations if st.get("id") not in self._radio_bad] if self._radio_bad else t.stations
        with probe_dashboard.lock:
            st = probe_dashboard.state
            d = dict(st.get("data") or {})
            connected = bool(st.get("connected"))
            st_world = st.get("world_loaded") is not False
        self._radio_3d(on, connected)
        vol = volume_of(self.settings) / 100.0
        last = getattr(self, "_radio_last_set", None)
        if on and connected and (_ats_minimized() or not st_world):
            player.set(None, 0.0, "FM", 0.0, on=False)          # 0.74.25.12: minimized / loading / the main menu
            self._radio_last_set = None
            self._radio_phone(None)
            return
        if on and connected and d.get("game.paused") and last and self.settings.get("radio_pause_with_game") is not True:
            # 0.73.34 (the maintainer): F1 / another window pauses the game - a real radio goes on playing the same station
            # (it stopped, then came back with static and a new scan). The tuner waits: the truck is not moving.
            player.set(last[0], last[1], last[2], vol, on=True, between=last[3])
            return
        if not on or not connected or d.get("game.paused"):
            player.set(None, 0.0, "FM", 0.0, on=False)
            self._radio_last_set = None
            self._radio_phone(None)
            return
        ll = self.truck_ll(d.get("truck.world.placement"))
        if not ll:
            return
        from .radar_weather import game_night
        night = bool(game_night(d.get("game.time")))
        if next_now:
            t.seek_now(random, getattr(self, "_radio_dir", 0))
            self._radio_dir = 0
        r = t.tick(ll[0], ll[1], 1.0, night)
        self._radio_last_set = (r["url"] if r["state"] != "seeking" else None, r["level"],
                                (t.current or {}).get("band", "FM"), r.get("seek_sound", "static"))
        player.set(self._radio_last_set[0], r["level"], self._radio_last_set[2], vol, on=True,
                   between=self._radio_last_set[3])
        if r["call"] and r["call"] != self._radio_last_call and r["state"] != "seeking":
            self._radio_last_call = r["call"]
            text = f"{r['freq']} - {r['city']}, {r['region']} - {r['genre']}"
            self._log(f"Radio: {r['call']} {text}")
            if hasattr(self, "_phone_note"):
                self._phone_note("road", "radio", r["call"], text, "info", sec=4)
        if hasattr(self, "feature_status"):
            self.feature_status("radio", self._radio_status(r))
            self._radio_line = None if r["state"] == "seeking" or not r["call"] else {     # 0.74.26: the Dashboard
                "call": r["call"], "freq": r["freq"], "genre": r["genre"], "city": r["city"], "region": r["region"]}
        self._radio_phone(r, vol)

    def _radio_3d(self, on: bool, connected: bool):
        """0.73.36: the sound through the game (probe 0.8.16: an FMOD stream from the dash speaker) - Settings > Local
        radio "Through the game's sound". The probe is told where the speaker is; the player writes to the ring."""
        s = self.settings
        if not connected:
            self._radio_3d_sent = None                        # a new probe starts silent: tell it again later
        # 0.74.25.12 (the maintainer: "the radio stops every time I open the ring - only minimized or out of the load"): the
        # game's own sound stops while it is paused, so on a pause the app plays it itself, the dash speaker after
        with probe_dashboard.lock:
            paused = bool((probe_dashboard.state.get("data") or {}).get("game.paused"))
        in_game = on and connected and s.get("radio_in_game") is not False and not paused
        self._radio_player.in_game = in_game
        try:
            gain = max(0.0, min(4.0, float(s.get("radio_game_gain") or 100) / 100))
        except (TypeError, ValueError):
            gain = 1.0
        def num(key, default):
            try:
                v = s.get(key)
                return default if v is None else float(v)
            except (TypeError, ValueError):
                return default
        cmd = (f"RADIO3D on {num('radio_spk_x', 0.45):.2f} {num('radio_spk_y', -0.30):.2f} "
               f"{num('radio_spk_z', 0.70):.2f} {gain:.2f}") if in_game else "RADIO3D off"
        if connected and cmd != getattr(self, "_radio_3d_sent", None) and probe_dashboard.send_command(cmd):
            self._radio_3d_sent = cmd

    def _radio_phone(self, r: dict | None, vol: float = 0.0):
        """0.73.4: the radio line on the phone's home page (station, genre, signal, volume, logo) - or none."""
        ph = getattr(self, "phone", None)
        if ph is None:
            return
        if not r or self.settings.get("phone_radio") is False:
            ph.feed({"radio_on": 0})
            return
        if not hasattr(self, "_radio_logos"):
            from .radio_logo import RadioLogos
            self._radio_logos = RadioLogos(self.data_dir)
        seeking = r["state"] == "seeking" or not r["call"]
        st = None if seeking else self._radio.current
        f = {"radio_on": 1, "radio_vol": int(round(vol * 100)),
             "radio_sig": 0 if seeking else int(round(r["level"] * 20)) * 5,
             "radio_call": "" if seeking else r["call"],
             "radio_name": "Scanning..." if seeking else f"{r['call']}  {r['freq']}",
             "radio_sub": "" if seeking else f"{r['genre'] or 'radio'} - {r['city']}, {r['region']}"}
        f.update(self._radio_logos.fields(st))
        ph.feed(f)

    def _radio_status(self, r: dict) -> str:
        if r["state"] == "seeking" or not r["call"]:
            return self.t("radio_seeking")
        return self.t("radio_now", c=r["call"], f=r["freq"], city=r["city"], st=r["region"], g=r["genre"],
                      s=int(round(r["level"] * 100)))

    def _radio_failed(self, url):
        """A stream that does not play (called from the player's thread): skipped this session, the next tick seeks."""
        if hasattr(self, "_radio_fails"):
            self._radio_fails.append(url)

    def radio_stop(self):
        p = getattr(self, "_radio_player", None)
        if p:
            p.stop()
        k = getattr(self, "_app_pad", None)
        if k:
            k.stop()                                   # 0.73.2: unhook the keyboard on close
