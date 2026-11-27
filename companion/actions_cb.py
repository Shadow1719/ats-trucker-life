"""0.74.26 (docs/MODULAR_BASE.md): the Settings buttons of CB Radio (paid addon) - moved out of settings_store.run_action
word for word, so an app without this mixin has none of them. Each handler returns True when the button was its own."""
from __future__ import annotations

import json

from . import probe_dashboard
from .ui_util import atomic_write_json

import time


def clips_seconds(clips) -> float:
    """How long the rendered CB clips (WAV bytes, played one after the other) take on the air, silences included."""
    import io
    import wave
    total = 0.0
    for c in clips:
        try:
            with wave.open(io.BytesIO(c), "rb") as w:
                total += w.getnframes() / float(w.getframerate() or 1)
        except (wave.Error, EOFError, TypeError):
            total += 5.0                          # unreadable: a typical transmission
    return total


def turn_asset(t) -> str:
    """The recording(s) a CB turn plays, by asset id (the file name without extension), for the log."""
    from pathlib import Path
    files = list(t.parts or []) or ([t.file] if t.file else [])
    return "+".join(Path(f).stem for f in files) if files else "-"


class CbActionsMixin:
    ACTION_HANDLERS = ((1279, '_act_cb_1279'), (1283, '_act_cb_1283'), (1285, '_act_cb_1285'), (1289, '_act_cb_1289'),)

    def _act_cb_1279(self, fid, action, arg):
        if not (action == "cb_test"):
            return False
        self.cb_test()
        return True

    def _act_cb_1283(self, fid, action, arg):
        if not (action in ("test_cutoff", "test_highbeam")):
            return False
        self.test_rage(action.split("_", 1)[1])
        return True

    def _act_cb_1285(self, fid, action, arg):
        if not (action == "cb_library_open"):
            return False
        import os
        self.cb_library_dir.mkdir(parents=True, exist_ok=True)
        os.startfile(self.cb_library_dir)  # noqa: S606
        return True

    def _act_cb_1289(self, fid, action, arg):
        if not (action == "cb_nas_now"):
            return False
        self._cb_nas_sync(manual=True)
        return True

    def _gw_cb_tick(self, d, src, zone, day, hour, gt):
        # 2026-11-04: called by the weather addon only - its helpers imported here, so the CB addon runs without it
        from .game_weather import cb_live_line, cb_local_line
        s = self.settings
        now = time.monotonic()
        self._cb_release(now)
        if (not s.get("cb_wx") or not s.get("cb_enabled") or getattr(self, "cb_busy", False) or now < self._gw_cb_next
                or not hasattr(self, "cb") or getattr(self.cb, "library", None) is None):
            return
        self._gw_cb_next = now + 60 * max(2.0, float(s.get("cb_wx_every_min") or 10))
        if self._gw_rng.random() * 100 >= float(s.get("cb_wx_chance") or 0):
            return
        if src == "local" and zone and gt is not None:
            ev = self._gw_cb_reserve(zone, day, hour, gt)
            if ev is not None:
                self._log(f"CB weather: planned {ev.id} {ev.kind} in {zone}, {ev.start - gt:.0f}-{ev.end - gt:.0f} game "
                          f"min ahead ({ev.basis}) - {cb_local_line(ev, gt)}")
                self._gw_cb_say(ev.kind)
        elif src == "live":
            r = self.live.last or {}
            if r.get("game") == "bad" and r.get("place"):
                what = (r.get("en") or "").lower()
                self._log("CB weather: " + cb_live_line("observed", what))
                self._gw_cb_say("snow" if "snow" in what else "storm" if "thunder" in what or "storm" in what
                                else "rain")

    def _gw_cb_reserve(self, zone, day, hour, gt):
        """An event of the climate model that is coming, else (if allowed) a shower the CB makes - reserved first."""
        from .game_weather import RAIN_LEVEL
        c = self.gw_schedule.config
        for when, e in self._wx_model.ahead(zone, day, hour, c.max_lead_min / 60):
            if e.kind not in ("rain", "storm", "snow"):
                continue
            start = gt + (when - day).days * 1440 + (e.start - hour) * 60
            ev, why = self.gw_schedule.reserve("local", e.kind, zone, start, (e.end - e.start) * 60, gt,
                                               RAIN_LEVEL.get((e.kind, e.heavy)), e.heavy, "model")
            if ev is not None and why == "ok":
                return ev
        if not self.settings.get("cb_wx_make"):
            return None
        from .weather import I
        wet = self._wx_model.climate.month(zone, day.month)[I["wet"]] / 100   # the month's wet-day share
        if self._gw_rng.random() >= wet:
            return None                                                      # a dry month: the CB does not invent rain
        now_wx = self._wx_model.at(zone, day, hour)
        kind = "snow" if now_wx["temp_c"] <= 0 else "rain"
        start = gt + self._gw_rng.uniform(30, 120)
        ev, why = self.gw_schedule.reserve("local", kind, zone, start, self._gw_rng.uniform(30, 120), gt,
                                           RAIN_LEVEL[("rain", False)] if kind == "rain" else None, False, "cb")
        if ev is None:
            self._log(f"CB weather: no announcement ({why})")
        return ev

    def _gw_cb_say(self, kind):
        """A driver from the Vocalis cast warns about the rain / storm / snow ahead (lines with the event
        warn.wx_<kind>). 0.74.18: no recorded warning, no warning - the Windows voice is gone."""
        lib = self.cb.library
        pool = [ln for ln in lib.lines if ln.event == f"warn.wx_{kind}" and ln.file and ln.cid in lib.characters]
        if not pool:
            self._log(f"CB weather: no recorded {kind} warning yet (REQ_091) - nothing said")
            return
        from .cb_radio import Pick, Turn
        ln = lib._choose(pool, self._gw_rng) or self._gw_rng.choice(pool)  # noqa: SLF001 - the library's weighting
        lib.recent = (lib.recent + [ln.asset_id])[-max(10, len(lib.lines) // 3):]
        pick = Pick("weather")
        pick.turns.append(Turn(lib.characters[ln.cid].name, ln.text, 0.0,
                               self._gw_rng.choice(["strong", "medium", "weak"]), ln.file))
        self._cb_play(pick)

    def _cb_tick(self, d, st):
        import time as _time
        from .cb_radio import context_tags, direction
        on = bool(self.settings.get("cb_enabled"))
        show = on and bool(self.settings.get("cb_transcript"))
        for w in (getattr(self, "cb_head", None), getattr(self, "cb_text", None)):   # the keys stay: phone / store / scale
            if w is None:
                continue                                       #  S02: the dev window's Tk panel only
            if show:
                w.grid()
            else:
                w.grid_remove()
        now = _time.monotonic()
        session = probe_dashboard.session
        if session is not self._cb_session:          # a new probe session counts from zero again
            self._cb_session, self._cb_counts = session, {}
        if session is not None:                       # game events since the last tick
            with session._lock:  # noqa: SLF001
                counts = dict(session.event_counts)
                counts.update({k: v for k, v in session.counts.items() if k.startswith("derived_")})
            new = {k for k, v in counts.items() if v > self._cb_counts.get(k, 0)} if self._cb_counts else set()
            for key, ev in self._CB_EVENTS.items():
                if key in new:
                    self.cb.notify(ev, now)
            if "job.delivered" in new:
                if hasattr(self, "_phone_note"):              # the phone addon
                    self._phone_note("job", "flag", self.t("ph_delivered"), self.t("ph_delivered_t"), "good", 7)
                if hasattr(self, "_phone_sms_event"):
                    self._phone_sms_event("delivered")
            if "player.fined" in new:
                with session._lock:  # noqa: SLF001
                    fine = (session.last_events.get("player.fined") or {})
                # 0.74.19 (the maintainer's screenshot: an empty "Fined"): the probe's fields are fine.amount / fine.offence
                amt = fine.get("fine.amount", fine.get("fine_amount", fine.get("amount")))
                try:
                    from .ledger import OFFENCES               # Real Economy's names; Base has no ledger
                except ImportError:
                    OFFENCES = {}
                off = str(fine.get("fine.offence") or fine.get("offence") or "")
                what = OFFENCES.get(off, off.replace("_", " ")) if off else ""
                money = f"${amt:,}" if isinstance(amt, (int, float)) else ""
                if hasattr(self, "_phone_note"):
                    self._phone_note("money", "warn", self.t("ph_fined"), " - ".join(x for x in (money, what) if x), "bad", 8)
            if new & {"job.delivered", "job.cancelled"} and hasattr(self, "_quick_job_ended"):   # the needs addon
                self._quick_job_ended(force=getattr(self, "_job_market", None) == "quick_job")
            if "spf.cb_report" in new and on:
                with session._lock:  # noqa: SLF001
                    kind = str((session.last_events.get("spf.cb_report") or {}).get("kind") or "")
                tags0 = context_tags(d, st, None)
                rep = self.cb.report(kind, tags0, bool(self.settings.get("cb_report_fixed")))
                if rep is not None:
                    self._log(f"CB: you reported {kind}")
                    self._cb_play(rep)
            if "spf.game_action" in new:
                with session._lock:  # noqa: SLF001
                    act = str((session.last_events.get("spf.game_action") or {}).get("action") or "")
                if act.lower().startswith("weigh check"):
                    # 2026-11-09 (the maintainer: "am trecut pe langa weight (nu era nevoie sa opresc) si din mers, am primit iar
                    # notificare ca am cantarit"; before: twice at 60 mph): the game's event comes passing by too - the
                    # notice only when the truck was on the scale slowly, and once in two minutes
                    sp = d.get("truck.speed")
                    slow = isinstance(sp, (int, float)) and abs(sp) < 5.0       # m/s, about 11 mph
                    if not slow or now - getattr(self, "_weigh_note_at", -1e9) < 120:
                        self._log(f"Weigh station: the game's weigh check passing at {abs(sp or 0) * 2.237:.0f} mph - no notice"
                                  if not slow else "Weigh station: the same weigh check again - no second notice")
                    elif hasattr(self, "_phone_note"):
                        self._weigh_note_at = now
                        self._phone_note("road", "scale", self.t("ph_weigh"), self.t("ph_weigh_t"), "info", 6)
                    self._weigh_check = True
                    self.cb.notify("scale", now)
            self._cb_counts = counts or {"_": 0}
        gt = d.get("game.time")
        if isinstance(gt, (int, float)) and gt != self._cb_gt:
            if self._cb_gt is not None:
                self._cb_gt_moved = now
            self._cb_gt = gt
        clock_moving = now - self._cb_gt_moved < 45     # stopped: ~19 real s per game minute
        pos = d.get("truck.world.placement")
        self._cb_ticks = getattr(self, "_cb_ticks", 0) + 1
        if isinstance(pos, (list, tuple)) and len(pos) == 3 and self._cb_ticks % 10 == 0:   # heading every ~10 s
            xz = (pos[0], pos[2])
            self.cb.dir = direction(self._cb_pos, xz) or self.cb.dir
            self._cb_pos = xz
        with probe_dashboard.lock:
            connected = bool(probe_dashboard.state.get("connected"))
        has_cb = bool(self.cab.get("has_cb")) or not self.settings.get("cb_needs_item")
        testing = now < self._tests.get("cb", 0)
        live = on and (testing or (connected and clock_moving and has_cb and not d.get("game.paused")))
        self._cb_release(now)
        active = live and not self.cb_busy
        nd = getattr(self, "needs", None)                      #  S03: the needs addon may be absent
        tags = context_tags(d, st, nd.level if nd is not None and nd.config.enabled else None,
                            getattr(self.tacho.config, "speed_tolerance_kmh", 10))
        self.where.update(d.get("world.city"))
        place = {"state": self.where.state, "city": d.get("world.city")}
        if self.where.state and place != self.settings.get("last_place"):
            self.settings.set("last_place", place)            # 0.56: the storm share of the daylight mod
        tags |= self.where.tags(d)
        # 0.74.20: the sky as we know it - our fog, the game's bad weather (the CB's sun / fog / overcast lines follow it)
        if (getattr(self, "_wx_at", None) or {}).get("fog"):
            tags |= {"fog", "wx_known"}
        if isinstance(d.get("world.weather_bad"), (int, float)):
            tags.add("wx_known")
            if d.get("world.weather_bad") == 1:
                tags.add("overcast")
        self.cb.library.region = self.where.region
        self.cb.library.regional = self.settings.get("cb_regional") is not False
        self.cb.library.allow_nsfw = bool(self.settings.get("cb_nsfw"))
        if self.cb.library.arcs_changed:
            self.cb.library.arcs_changed = False
            try:
                atomic_write_json(self.data_dir / "cb_arcs.json", self.cb.library.arc_progress)
            except OSError:
                pass
        gt = d.get("game.time")
        hour = int(gt) % 1440 // 60 if isinstance(gt, (int, float)) and gt > 0 else None
        if self._cutoff_check(now, d, tags, active):
            return
        pick = self.cb.tick(now, tags, "test" if testing else (self.settings.get("cb_density") or "normal"), active, hour)
        if pick:
            self._cb_play(pick)

    def _cutoff_check(self, now, d, tags, active) -> bool:
        """Road rage: you cut somebody off (an AI vehicle at your speed braked hard right after you steered)
        or you blind people with your high beams. The angry driver lets you know on the CB."""
        if not hasattr(self, "rage"):
            from .cutoff import RoadRage
            self.rage = RoadRage()
        kind = self.rage.tick(now, d, tags)
        for note in self.rage.notes:              # 2026-11-10: the audit trail - what was seen and not blamed
            self._log(f"CB road rage: {note}")
        self.rage.notes.clear()
        if not kind:
            return False
        ev = ", ".join(f"{k} {v}" for k, v in self.rage.evidence.items() if k != "kind")
        if not active or not self.settings.get("cb_cutoff" if kind == "cutoff" else "cb_highbeam"):
            self._log(f"CB: {kind} seen, the CB is busy or this is switched off - {ev}")
            return False
        from .cutoff import reaction_chance
        # 2026-11-10: drawn per event from a range (a third of the setting .. the setting), not one fixed chance
        chance = reaction_chance(self.settings.get("cb_cutoff_chance") or 0, self.rage.rng,
                                 kind == "cutoff" and self.rage.signaled)
        if self.rage.rng.random() * 100 >= chance:
            self._log(f"CB: {kind} (nobody said anything, chance {chance:.0f}%) - {ev}")
            return False
        self._log(f"CB: {kind} fired (chance {chance:.0f}%) - {ev}")
        return self._rage_play(kind, d, tags)

    def _rage_play(self, kind, d, tags) -> bool:
        from .cutoff import brand_tag
        bt = brand_tag(d.get("truck.brand") or self.cab.get("model"))
        pick = self.cb.rage(kind, tags | ({bt} if bt else set()))
        if pick is None:
            return False
        self._log(f"CB: {kind} -> {pick.turns[0].handle}")
        self._cb_play(pick)
        return True

    def test_rage(self, kind):
        from .cb_radio import context_tags
        d = probe_dashboard.telemetry()
        if not self._rage_play(kind, d, context_tags(d, None, None)):     # 0.74.5: say so, never just nothing
            self._log(f"CB test {kind}: no line fits (the cast's recorded lines, the time, the region)")

    def _cb_release(self, now):
        """The CB is free again once the last transmission has been played (see _cb_play)."""
        if getattr(self, "cb_busy", False) and now >= getattr(self, "_cb_busy_until", 0.0):
            self.cb_busy = False

    def _cb_play(self, pick):
        import random as _random
        from .cb_radio import render
        self.cb_busy = True
        # 2026-11-10: busy until the playback ends (the clips' length, their pauses included), not only until the
        # render is done - a road-rage line can no longer start over a conversation still on the air
        self._cb_busy_until = float("inf")
        vol = int((self.settings.get("volumes") or {}).get("cb", 100)) / 100.0

        def work():
            return render(pick, _random.Random(), vol)

        def done(clips, exc):
            if exc or not clips:
                self.cb_busy = False
                if exc:
                    self._log(f"CB: {exc}")
                return
            self._cb_busy_until = time.monotonic() + clips_seconds(clips) + 1.0
            self.announcer.play_raw(clips)
            for t in pick.turns:                  # 2026-11-10: the audit trail - who said which recording
                self._log(f"CB turn [{pick.topic}]: {t.handle or '(static)'} {turn_asset(t)} \"{t.text}\"")
            for t in pick.turns:
                self.cb_lines.append(f"{t.handle}: {t.text}" if t.handle else self.t("cb_static"))
                if t.handle:
                    self.cb_feed = (getattr(self, "cb_feed", []) + [(t.handle, t.text)])[-8:]
            first = next((t for t in pick.turns if t.handle and t.handle != "You"), None)
            if first is not None:
                if hasattr(self, "_phone_note"):
                    self._phone_note("cb", "cb", first.handle, first.text, "cb", 7)
            self.cb_lines = self.cb_lines[-6:]
            if getattr(self, "cb_text", None) is not None:
                self.cb_text.configure(text="\n".join(self.cb_lines))
        self._run(work, done)

    def cb_test(self):
        import time as _time
        from .cb_radio import context_tags
        d = probe_dashboard.telemetry()
        nd = getattr(self, "needs", None)
        tags = context_tags(d, self._last_tacho or {}, nd.level if nd is not None else None)
        self._cb_play(self.cb.pick(tags, _time.monotonic()))

    # -- CB cast from the NAS pipeline (0.39) ------------------------------------------
    def _cb_nas_sync(self, manual=False):
        """Copy newly recorded NAS lines into the CB library (at start when switched on, or on the button)."""
        if not manual and not self.settings.get("cb_nas_sync"):
            return
        from . import cb_nas
        src = self.settings.get("cb_nas_path") or cb_nas.DEFAULT_SRC
        self._cb_nas_msg(self.t("cb_nas_working"))

        def done(res, exc):
            if exc:
                self._cb_nas_msg(self.t("cb_nas_fail", e=exc))
                self._log(f"CB from the NAS: not synced ({exc})")
                return
            self.cb.library.load()
            txt = self.t("cb_nas_done", n=len(res["characters"]), l=res["lines"], c=res["copied"])
            self._cb_nas_msg(txt + "\n" + ", ".join(res["characters"]))
            self._log(f"CB from the NAS: {len(res['characters'])} characters, {res['lines']} lines (+{res['copied']} new)")
        self._run(lambda: cb_nas.sync(src, self.cb_library_dir), done)

    def _cb_nas_msg(self, text):
        self.feature_status("cb_lib", text)

    def _old_voices_out(self):
        """0.74.18, once (the maintainer: "scoate toate replicile vechi, alea de dinainte de Vocalis si ElevenLabs"): the
        classic CB cast (its CSVs, the Kokoro / Qwen / local driver recordings), the old voice packs and the parked
        old need takes leave the data folder. Only the Vocalis cast and the ElevenLabs driver stay."""
        if self.settings.get("old_voices_out_v1"):
            return
        import csv
        import shutil
        lib, gone = self.cb_library_dir, []
        olds = ["characters.csv", "characters.v2.bak.csv", "lines.csv", "voices_local.json", "casting_local.wav",
                "audio", "audio_local", "audio_qwen", "audio_driver_male", "audio_driver_female", "voices_qwen",
                "batches"] + [p.name for p in lib.glob("lines_0*.csv")] + [p.name for p in lib.glob("lines_scenes*.csv")]
        for name in olds:
            p = lib / name
            try:
                if p.is_dir():
                    shutil.rmtree(p)
                elif p.is_file():
                    p.unlink()
                else:
                    continue
                gone.append(name)
            except OSError as e:
                self._log(f"Old voices: {name} not removed ({e})")
        app = lib / "lines_app.csv"          # the old cast's acks / road rage; the driver's own lines stay
        try:
            with open(app, newline="", encoding="utf-8-sig") as f:
                rd = csv.DictReader(f)
                fields, rows = rd.fieldnames, list(rd)
            keep = [r for r in rows if (r.get("character_id") or "").strip() == "DRIVER"]
            if len(keep) < len(rows):
                with open(app, "w", newline="", encoding="utf-8") as f:
                    w = csv.DictWriter(f, fields)
                    w.writeheader()
                    w.writerows(keep)
                gone.append(f"{len(rows) - len(keep)} old-cast lines in lines_app.csv")
        except (OSError, ValueError):
            pass
        for p in [self.data_dir / "cb_packs", self.data_dir / "cb_cache", self.data_dir / "cb_arcs.json",
                  self.data_dir / "sounds" / "CITESTE.txt"]:
            try:
                if p.is_dir():
                    shutil.rmtree(p)
                    gone.append(p.name)
                elif p.is_file():
                    p.unlink()
                    gone.append(p.name)
            except OSError as e:
                self._log(f"Old voices: {p.name} not removed ({e})")
        self.settings.set("old_voices_out_v1", True)
        if gone:
            self._log("Old voices removed (only Vocalis + ElevenLabs stay): " + ", ".join(gone))

    def _cb_weather_remark(self, kind: str, d: dict) -> bool:
        """2026-11-04 (moved from the needs addon): the driver's weather reaction said on the CB, answered by another
        driver. True = it was played (the needs addon then says nothing more)."""
        f = self.announcer._find(f"react_{kind}")  # noqa: SLF001 - one of the driver's recorded variants
        if not f:
            return False
        text = kind.replace("weather_", "").replace("_", " ")
        from .cb_radio import context_tags
        pick = self.cb.remark(text, str(f), "weather_remark", context_tags(d, None, None))
        if pick is not None and len(pick.turns) > 1:
            self._log(f"Driver on the CB: {text} -> {pick.turns[1].handle}")
            self._cb_play(pick)
            return True
        return False

    def _cb_init(self):
        """0.74.26: this addon's objects (moved from DesktopApp.__init__, called from there)."""
        from .cb_radio import CBRadio
        self.cb = CBRadio()
        from .cb_library import Library
        self.cb_library_dir = self.data_dir / "cb_library"
        self.cb.library = Library(self.cb_library_dir)
        try:                                               # where each story arc is (across sessions)
            self.cb.library.arc_progress = json.loads((self.data_dir / "cb_arcs.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass

    def test_report(self):
        if not hasattr(self, "cb"):                          # 0.74.26: the CB addon's
            return
        import random as _random
        from .cb_radio import context_tags
        kind = _random.choice(["police", "accident", "roadwork", "traffic", "debris", "weather"])
        d = probe_dashboard.telemetry()
        rep = self.cb.report(kind, context_tags(d, None, None))
        if rep is not None:
            if hasattr(self, "_cb_play"):
                self._cb_play(rep)


# 0.74.26 (docs/MODULAR_BASE.md): this addon's Settings cards (settings_schema loads them by name, in their
# old order - a build without this module has none of them)
def cards() -> list:
    from .settings_schema import B, C, Feature, N, T
    return [
        (81, Feature("cb", "cb", "cb_card", "cb_hint", on="s.cb_enabled",
                fields=(C("s.cb_density", "cb_density", ("rare", "normal", "chatty", "real"), "cb_"),
                        B("s.cb_needs_item", "cb_needs_item"), N("s.cb_remark_chance", "nf_cb_remark", 0, 100),
                        B("s.cb_transcript", "cb_transcript"), B("s.cb_nsfw", "cb_nsfw"),
                        B("s.cb_regional", "cb_regional"), T("s.cb_driver_name", "cb_driver_name"),
                        B("s.cb_report_fixed", "cb_report_fixed")),
                actions=(("cb_test", "cb_test"), ("test_report", "test_report")), status=True)),
        (82, Feature("cb_rage", "cb", "cb_rage_title",
                fields=(B("s.cb_cutoff", "cb_cutoff"), B("s.cb_highbeam", "cb_highbeam"),
                        N("s.cb_cutoff_chance", "nf_cutoff_chance", 0, 100)),
                actions=(("test_cutoff", "test_cutoff"), ("test_highbeam", "test_highbeam")))),
        (83, Feature("cb_lib", "cb", "cb_lib_title",
                fields=(B("s.cb_nas_sync", "cb_nas_sync"),
                        T("s.cb_nas_path", "cb_nas_path", wide=True)),
                actions=(("cb_nas_now", "cb_nas_now"), ("cb_library_open", "cb_library_open")), status=True,
                debug=True)),    # 2026-11-05: the maker's recording pipeline (a network folder) - Dev Tools only
        (84, Feature("cb_wx", "cb", "cb_wx_title", on="s.cb_wx",
                fields=(B("s.cb_wx_make", "gw_c_cb_wx_make"), N("s.cb_wx_every_min", "gw_n_cb_wx_every_min", 2, 120),
                        N("s.cb_wx_chance", "gw_n_cb_wx_chance", 0, 100)))),
    ]

    # -- CB ------------------------------------------------------------------------------------------------------------
