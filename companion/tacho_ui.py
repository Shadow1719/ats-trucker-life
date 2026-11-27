"""0.74.26 (docs/FRAMEWORK.md; the maintainer 2026-11-03: "the tacho voice belongs in the tacho addon - a complete package"):
the Tachograph addon - what the driver HEARS from the tachograph: the hours warnings, the speeding warning, the speed
limit, "how much is left today", in one of our two recorded voices (navigator / tachograph) or the player's own wavs.

The tachograph's clock (tachograph.py: driving / duty / rest time) stays in the Framework: the hours, the needs and the
law addons count on it. The voices ship inside this addon (assets/tacho_voices next to this module - in a compiled
build the addon's own folder), so the Framework carries none of them."""
from __future__ import annotations

from . import res  # 0.80.0: the Framework's / the addons' own files (res.find)
import time
from pathlib import Path

from .tachograph import hm
from .voice import TACHO_VOICES, TachoVoice, load_sound_map


class TachoMixin:
    def _tacho_folder(self, choice: str) -> Path:
        """0.74.26: the installed data pack (<data>/tacho_voices/<voice>) first, else the copy shipped with this addon."""
        folder = self.data_dir / "tacho_voices" / choice
        if folder.is_dir():
            return folder
        shipped = res.find("assets", "tacho_voices", choice)
        return shipped if shipped.is_dir() else folder

    def _tacho_voice_set(self, init: bool = False):
        """0.74.14: the tacho's voice - "navigator" (f, GPS-like) / "tachograph" (m), our recorded packs, or "files"
        (the user's own Simple Tachograph-style wavs in <data>/sounds). A pack not installed yet -> the files."""
        choice = str(self.settings.get("tacho_voice") or "navigator")
        folder = self._tacho_folder(choice)
        use_pack = choice in TACHO_VOICES and folder.is_dir() and any(folder.glob("tacho_*.wav"))
        try:
            self.voice = TachoVoice(None if use_pack else load_sound_map(self.sounds_dir), pack=use_pack)
        except OSError:
            self.voice = TachoVoice()
        self._tacho_dir = folder if use_pack else None
        if not init and getattr(self, "announcer", None) is not None:
            self.announcer.tacho_dir = self._tacho_dir

    def _tacho_speak(self, st: dict, speeding: bool, limit):
        """Each tacho tick (host._update_tacho): the warnings that are due, in the chosen voice."""
        if getattr(self, "voice", None) is None:
            self._tacho_voice_set()
        cfg = self.tacho.config
        limit_display = None
        if cfg.announce_speed_limit and isinstance(limit, (int, float)) and limit > 0:
            limit_display = round(limit * (2.23694 if self.settings.get("fuel_unit") == "gal" else 3.6))
        now_m = time.monotonic()
        if now_m - getattr(self, "_tacho_voice_at", 0.0) > 30:      # 0.74.14: a new choice / the pack just installed
            self._tacho_voice_at = now_m
            want = (str(self.settings.get("tacho_voice") or "navigator"), self._tacho_dir is not None)
            folder = self._tacho_folder(want[0])
            if want != getattr(self, "_tacho_voice_was", None) or (self._tacho_dir is None and folder.is_dir()):
                prev = self.voice.prev, self.voice.prev_limit
                self._tacho_voice_set()
                self.voice.prev, self.voice.prev_limit = prev
                self._tacho_voice_was = (want[0], self._tacho_dir is not None)
        for seq in self.voice.tick(st, speeding, limit_display, cfg.shift_length, cfg.week_length):
            is_speeding = seq == list(self.voice.map["speeding"])
            if cfg.voice or is_speeding:
                self.announcer.play(seq if cfg.voice else [], beep_fallback=is_speeding)
        if self.voice.day_over:
            self._tacho_week_headsup()

    def _tacho_week_mode(self) -> str:
        """0.74.25.85 (the maintainer: the week's time left, said every time, felt like the old bug): when the week is spoken -
        "day_end" once at the end of the working day (default), "button" with every "Announce today", "off" never."""
        mode = self.settings.get("tacho_week_when")
        return mode if mode in ("day_end", "button", "off") else "day_end"

    def _tacho_week_headsup(self):
        """Once per working day, when it ends (driving time used up, the shift over, or our sleep starts): how much
        driving the week has left - a heads-up for tomorrow."""
        if self._tacho_week_mode() != "day_end" or getattr(self, "tacho", None) is None:
            return
        st = self.tacho.status()
        day_key = self.tacho.day_reset_at
        if not st.get("known") or getattr(self, "_week_said_for", object()) == day_key:
            return
        left = st["week_max"] - st["week"]
        if left <= 0:                                  # the week is over: "end of week" says that already
            return
        self._week_said_for = day_key
        if getattr(self, "voice", None) is None:
            self._tacho_voice_set()
        if self.tacho.config.voice:
            self.announcer.play(self.voice.week(st))
        self._toast(self.t("tacho_week_left", left=hm(left), cap=hm(st["week_max"])))
        self._log(f"Tacho: end of the working day - {hm(left)} of driving left this week")

    def _announce_today(self):
        st = self._last_tacho or self.tacho.status()
        if st.get("known"):
            if getattr(self, "voice", None) is None:
                self._tacho_voice_set()
            self.announcer.play(self.voice.info(st, week=self._tacho_week_mode() == "button"))
            self._toast(self.t("left_of", left=hm(max(0, st["day_max"] - st["day"])), cap=hm(st["day_max"])))
