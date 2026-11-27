"""2026-11-06 (the maintainer: "all the addons ready for the next update"): Skies & tornadoes - the storm / tornado skies,
moved word for word out of actions_visuals.py (the lab's light, climate, season and ReShade buttons stay there), so the
free addon ships only the skies. sky_mod builds them from the game's bad weather into our one mod (mod_bundle); the
weather's alerts hold them (sky_alert, from live_ui), the weather tick shows them (_sky_tick, from game_weather_ui)."""
from __future__ import annotations

import random
import threading
import time

from . import probe_dashboard


def sky_is_ours(cur: int, ours: range, held: bool, nice_max: int | None) -> bool:
    """2026-11-10 (the maintainer: "verifica si vremea. inca mai are jump-uri"): in nice weather an index in our range is OUR
    storm sky only when we put it there (held). The game picks nice skies 10-12 itself (vanilla has 13), and 10-29
    with a weather mod that has ~30 nice variations; "giving those back" swapped his sky 255 times in one session.
    After an app restart (held unknown) an index no nice profile has (>= the most nice variations) can only be ours;
    with that count unknown (nice.sii not read yet / unreadable) such an index is left to the game."""
    return cur in ours and (held or (isinstance(nice_max, int) and cur >= nice_max))


def sky_resend(target: int, cur: int, last_to, last_from) -> bool:
    """2026-11-10: SKY fade only sets the game's NEXT variation - in an unchanged weather no blend starts and the
    readback keeps the old index until the game's own next swap. So one send per game variation: not again while the
    target is the same and the game still shows the index we faded from (a time guard re-sent it every ~46 s)."""
    return not (target == last_to and cur == last_from)


class SkiesMixin:
    ACTION_HANDLERS = ((1060, '_act_visuals_1060'), (1141, '_act_visuals_1141'),)

    def _skies_start(self):
        """At start, with ATS closed: the skies built (only when the game's bad weather changed). With the Game mods
        addon its own start does it (actions_mods._bundle_start)."""
        if hasattr(self, "_bundle_start") or self.settings.get("sky_on") is False:
            return
        from . import updater
        if updater.ats_running():
            self.root.after(300000, self._skies_start)
            return
        self.skies_build()

    def _act_visuals_1060(self, fid, action, arg):
        if not (action == "sky_hd"):
            return False
        s = self.settings
        status = lambda text: self.feature_status(fid, text)            # noqa: E731
        from . import probe_dashboard
        i = s.get("sky_index_hd")
        d = probe_dashboard.telemetry()
        if i is None:
            status(self.t("sky_hd_none"))
        elif not d.get("world.weather_bad") and not float(d.get("world.bad_factor") or 0) > 0.3:
            status(self.t("sky_hd_fair"))                  # 0.74.25.5: the fair sky has 7 - the game crashed
        else:
            ok = probe_dashboard.send_command(f"SKY var {int(i)}")
            status(self.t("sky_sent", c=f"SKY var {int(i)}") if ok else self.t("sky_no_probe"))
        return True

    def _act_visuals_1141(self, fid, action, arg):
        if not (action == "skies_build"):
            return False
        self.skies_build(manual=True)
        return True

    def skies_build(self, manual: bool = False):
        """0.69.12: the storm / tornado skies (sky_mod) - built from the game's bad weather as the game sees it now;
        written only when it changed. Off: removed from the bundle (Build button only)."""
        from . import sky_mod
        s = self.settings
        if not manual and s.get("sky_on") is False:
            return
        on = s.get("sky_on") is not False

        def work():
            if not on:
                return {"removed": sky_mod.remove()}
            folder = (s.get("sky_tex_dir") or "").strip().strip('"') or None
            if not folder and not (sky_mod.ASSETS / "sky_storm_a.dds").is_file():
                # 0.78.3 (the maintainer's purple sky): no pictures on this PC - our sky part out of the mod, and say why
                sky_mod.remove()
                raise RuntimeError(self.t("skies_no_pack"))
            if folder and not sky_mod.own_pairs(folder):   # 0.69.21: say so - never fall back to 4k without a word
                raise RuntimeError(self.t("skies_bad_dir", d=folder, n=len(sky_mod.PAIRS), f=", ".join(sky_mod.PAIRS[:3])))
            light = None
            if s.get("mod_light") and hasattr(self, "_sky_light"):   # 0.74.23: the light part's dials (Game mods)
                light = self._sky_light()
            rep = sky_mod.apply(last_sig=s.get("sky_sig"), folder=folder,
                                steps=sky_mod.fade_steps(s.get("sky_fade_n") if s.get("sky_gradual") is not False else 0),
                                tod=s.get("sky_tod") is not False, compress=s.get("sky_compress") is not False, light=light,
                                only_folder=bool(s.get("sky_tex_only")))     # 0.74.25.57: only the folder's pairs
            if rep["written"]:
                from . import mod_bundle as mb
                mb.merge()
            return rep

        def done(rep, exc):
            if isinstance(exc, sky_mod.Busy):                   # 0.73.25: the running build will report
                self.feature_status("skies", self.t("skies_busy"))
                return
            # 0.74.23.25: finished (written, the same as before or failed) - Generate's bar waited for a new file, and
            # an unchanged sky writes none (the maintainer: "13 / 14 parts - building: Storm skies" for minutes)
            self._bundle_done_ids = set(getattr(self, "_bundle_done_ids", None) or ()) | {"skies"}
            if exc:
                self._log(f"Storm skies: {exc}")
                self.feature_status("skies", str(exc))
                return
            if "removed" in rep:
                s.set("sky_index", None)
                s.set("sky_pairs", None)
                s.set("sky_fade", None)
                s.set("sky_sig", None)
                self.feature_status("skies", self.t("skies_removed"))
                return
            s.set("sky_index", rep["index_a"])
            s.set("sky_pairs", rep.get("pairs", 1))
            s.set("sky_fade", rep.get("fade_steps", 0))              # 0.73.6: the gradual-funnel steps after the pairs
            s.set("sky_sig", rep["sig"])
            s.set("sky_index_hd", rep.get("index_hd"))                # 0.74.6: the 16K sky (data pack), None = not in
            key = "skies_built" if rep["written"] else "skies_same"
            self.feature_status("skies", self.t(key, a=rep["index_a"],
                                               b=rep["index_a"] + 2 * rep.get("pairs", 1) + rep.get("fade_steps", 0) - 1,
                                               n=rep.get("pairs", 1), f=rep.get("fade_steps", 0), p=rep["profiles"]) + (" " + self.t("skies_vols", v=", ".join(rep["volumes"]))
                                                                        if len(rep.get("volumes") or ()) > 1 else "") + " " + self.t("skies_tex", t=rep.get("textures")))
            if rep["written"]:
                self._log(f"Storm skies: textures {rep.get('textures')}")
                self._log(f"Storm skies: built, variations {rep['index_a']} / {rep['index_b']} in {rep['profiles']} "
                          f"profiles ({rep['day']} by day), from {rep['sources']}")
        if on:
            self.feature_status("skies", self.t("skies_busy"))       # 0.73.25: it takes minutes - say so at once
        self._run(work, done)

    def dbg_sky(self, which: str | None):
        """Debug tools: the storm sky 'a' / tornado sky 'b' now (with a forced storm, the skies belong to bad
        weather), None = back to the alerts. Each 'storm sky' press moves to the next pair (to see all seven);
        the first 'tornado sky' press keeps the pair, so A -> B shows only the funnel appearing, and every further
        'tornado sky' press moves to the next pair's tornado (0.73.85, the maintainer: "I can only get one storm sky")."""
        n = max(1, int(self.settings.get("sky_pairs") or 1))
        if which == "a" or (which == "b" and getattr(self, "_dbg_sky", None) == "b"):
            self._sky_pair = (getattr(self, "_sky_pair", -1) + 1) % n
        self._dbg_sky = which if which in ("a", "b") else None
        if self._dbg_sky:
            self.dbg_weather("storm")
        self._log(f"Debug sky: {which or 'off'}")

    def sky_mods_inactive(self) -> list[str]:
        """0.73.85: our storm-sky archives that the last game session did NOT load (game.log). Without them the game
        has only its own skies and every request falls on the same vanilla storm. [] = all active, or unknown."""
        from .game_files import MODS, active_mods
        active = active_mods()
        if not active:
            return []
        ours = sorted(p.stem.lower() for p in MODS.glob("zz_trucker_life_sky*.scs"))
        return [n for n in ours if n not in active]

    def dbg_sky_fade(self, appear: bool):
        """Weather tests: the current pair's funnel appears / goes step by step (the same path real alerts take)."""
        if not int(self.settings.get("sky_fade") or 0):
            self._log(self.t("skies_no_fade"))
            if hasattr(self, "feature_status"):
                self.feature_status("dbg_wx", self.t("skies_no_fade"))
            return
        if appear:
            self._sky_level = 0                        # start from the storm sky without the funnel
        self._dbg_sky = "b" if appear else "a"
        self.dbg_weather("storm")
        self._log(f"Debug sky: funnel {'appears' if appear else 'goes'} step by step")

    def _sky_step(self, want: str, idx: int, pairs: int, pair: int, now: float) -> int:
        """0.73.8: the sky index for `want` - straight to A / B, or (gradual on, the mod has the steps) one step at a
        time: level 0 = A, 1-4 = the funnel at 15/30/50/75 %, 5 = B; a step every sky_step_s seconds."""
        n = int(self.settings.get("sky_fade") or 0)
        a, b = idx + 2 * pair, idx + 2 * pair + 1
        if not n or self.settings.get("sky_gradual") is False:
            self._sky_level = None
            return a if want == "a" else b
        goal = 0 if want == "a" else n + 1
        lvl = getattr(self, "_sky_level", None)
        if lvl is None:
            lvl = 0 if want == "b" else goal               # a tornado warning starts from the storm sky
            self._sky_step_at = now
        try:
            step_s = max(1.0, min(30.0, float(self.settings.get("sky_step_s") or 5)))
        except (TypeError, ValueError):
            step_s = 5.0
        if lvl != goal and now - getattr(self, "_sky_step_at", 0) >= step_s:
            lvl += 1 if goal > lvl else -1
            self._sky_step_at = now
        self._sky_level = lvl
        if lvl == 0:
            return a
        if lvl == n + 1:
            return b
        return idx + 2 * pairs + n * pair + (lvl - 1)

    def sky_alert(self, a: dict):
        """An alert that changes the sky: a tornado warning -> B; a tornado watch / severe thunderstorm warning -> A.
        Held until the alert's end (at most 2 h; 45 min when it has none)."""
        ev = str(a.get("event") or "").lower()
        if a.get("kind") not in ("tornado", "thunderstorm") or not ("warning" in ev or "watch" in ev):
            return
        if a.get("kind") == "thunderstorm" and "watch" in ev:
            return
        until = time.monotonic() + 45 * 60
        ends = a.get("ends")
        if isinstance(ends, str) and ends:
            try:
                from datetime import datetime, timezone
                left = (datetime.fromisoformat(ends.replace("Z", "+00:00")) - datetime.now(timezone.utc)).total_seconds()
                if left > 0:
                    until = time.monotonic() + min(2 * 3600, left)
            except ValueError:
                pass
        if a.get("kind") == "tornado" and "warning" in ev:
            self._tornado_until = max(getattr(self, "_tornado_until", 0), until)
        else:
            self._tstorm_until = max(getattr(self, "_tstorm_until", 0), until)

    def sky_clear_alerts(self):
        self._tornado_until = self._tstorm_until = 0

    def _sky_tick(self, d: dict):
        """Hold the storm (A) / tornado (B) sky while its alert lasts and it rains in game; else give the sky back."""
        from . import sky_mod
        s = self.settings
        if getattr(self, "_dbg_handsoff", False):
            self._sky_state = "watch: the game's own sky"
            return
        idx = s.get("sky_index")
        cur = d.get("world.skyvar")
        if not isinstance(idx, int) or not isinstance(cur, (int, float)):
            self._sky_state = "no_mod" if not isinstance(idx, int) else "no_probe"
            return
        pairs = max(1, int(s.get("sky_pairs") or 1))
        cur, ours = int(cur), range(idx, idx + 2 * pairs + pairs * int(s.get("sky_fade") or 0))
        now = time.monotonic()
        raining = d.get("world.weather_bad") == 1
        want = None
        if s.get("sky_on") is not False:
            forced = getattr(self, "_dbg_sky", None)
            if forced and self._dbg_wx_now() is None:
                self._dbg_sky = forced = None              # the forced storm ran out
            want = sky_mod.wanted(now < getattr(self, "_tornado_until", 0) or forced == "b",
                                  now < getattr(self, "_tstorm_until", 0) or forced == "a", raining)
        if want and not getattr(self, "_sky_want", None) and getattr(self, "_dbg_sky", None) is None:
            self._sky_pair = random.randrange(pairs)          # a new storm: one of the pairs, at random
        self._sky_want = want
        pair = getattr(self, "_sky_pair", 0) % pairs
        target = None
        # 2026-11-10: held = we sent a storm / tornado sky and it may still be on screen or on its way (the last target
        # we sent is ours). Cleared once the game shows a sky outside our range and nothing of ours is pending.
        held = bool(getattr(self, "_sky_held", False))
        sent_to = getattr(self, "_sky_to", None)
        if held and not want and cur not in ours and not (isinstance(sent_to, int) and sent_to in ours):
            held = self._sky_held = False
        if want:
            target = self._sky_step(want, idx, pairs, pair, now)
        elif cur in ours and raining:
            # in rain the game never picks an index of ours (weight 0, the bad profiles end below it); one there is our
            # picture on screen - also a high nice index carried into the rain - so it goes back whoever set it
            target = getattr(self, "_sky_prev", None)
            target = target if isinstance(target, int) and target not in ours else sky_mod.TEMPLATE
        elif cur in ours and sky_is_ours(cur, ours, held, self._sky_nice_max()):
            # 0.73.5: the rain stopped while our sky was held - the game went nice with index 10+, which some nice
            # profiles have and some not (the maintainer saw two skies blended). Back to an index every nice profile has.
            n = self._sky_nice_min()
            prev = getattr(self, "_sky_prev", None)
            back = getattr(self, "_sky_back", None)
            # 2026-11-08 (TL-P4FT: a new random fade every 5 s, the blend restarted, the rainy sky held): one sky, kept
            target = prev if isinstance(prev, int) and prev < n else back if isinstance(back, int) and back < n else random.randrange(n)
            self._sky_back = target
        from .radar_weather import game_night
        night = game_night(d.get("game.time"))
        # the state for the status line; our skies exist by day only (by night they are the game's own night sky)
        tod = s.get("sky_tod") is not False
        self._sky_state = (f"{want} (pair {pair + 1}/{pairs})" + (", night: the game's sky" if night and not tod else
                                                                   ", night version" if night else "")) if want else "game"
        # instant: the game does not blend into a "next" variation (0.69.15 / 0.69.18 tests: it waits, then jumps)
        if not want:
            self._sky_level = None
        lvl = getattr(self, "_sky_level", None)
        if want and lvl is not None:
            self._sky_state += f", funnel step {lvl}"
        gap = 1.0 if lvl is not None else 5.0
        if target is None or target == cur or now - getattr(self, "_sky_sent", -1e9) < gap:
            return
        if cur not in ours:
            self._sky_prev = cur
        # 0.74.23.13 (SPF 1.2.7 climate API): the storm sky arrives / leaves as the game's own blend over N game minutes
        # (probe "SKY fade": CL_SetTransitionDuration + next variation) when sky_blend_min > 0; the funnel steps and 0
        # stay instant. The probe reports the ACTIVE variation until the blend ends; 2026-11-10: the same target is not
        # re-sent while the game still shows the index it was sent from (sky_resend), however long that takes.
        mins = self._sky_blend_min() if lvl is None else 0
        if mins and not sky_resend(target, cur, getattr(self, "_sky_fade_to", None), getattr(self, "_sky_fade_from", None)):
            return
        self._sky_sent = now
        cmd = f"SKY fade {target} {mins}" if mins else f"SKY var {target}"
        if probe_dashboard.send_command(cmd):
            self._sky_to = target
            if want:
                self._sky_held = True
            if mins:
                self._sky_fade_to, self._sky_fade_from = target, cur
            self._log(f"Sky: variation {cur} -> {target}" + (f" over {mins} game min" if mins else "")
                      + f" ({self._sky_state if want else 'the game again'})")

    def _sky_blend_min(self) -> int:
        """0.74.23.13: the storm sky's blend (game minutes; 0 = the instant jump of before SPF 1.2.7)."""
        try:
            v = self.settings.get("sky_blend_min")
            return max(0, min(60, int(v if v is not None else 5)))
        except (TypeError, ValueError):
            return 5

    def _sky_nice_min(self) -> int:
        """The fewest variations of the nice profiles (read once, in the background; 7 until then - vanilla has 7+)."""
        n = getattr(self, "_nice_min", None)
        if n is None:
            self._nice_min = 7

            def work():
                try:
                    from . import sky_mod
                    lo, hi = sky_mod.nice_counts()
                    self._nice_min, self._nice_max = max(1, lo), hi     # 2026-11-10: the most too (sky_is_ours)
                except Exception as e:  # noqa: BLE001
                    self._log(f"Sky: nice.sii not read ({e})")
            threading.Thread(target=work, daemon=True).start()
            n = 7
        return n

    def _sky_nice_max(self) -> int | None:
        """2026-11-10: the most variations of the nice profiles; None until read (read with _sky_nice_min)."""
        self._sky_nice_min()
        return getattr(self, "_nice_max", None)


# this addon's Settings card (settings_schema loads it by name; a build without this module has none of it)
def cards() -> list:
    from .settings_schema import B, Feature, N, T
    return [
        (74, Feature("skies", "weather", "skies_title", "skies_hint", on="s.sky_on",
                fields=(T("s.sky_tex_dir", "skies_tex_dir", wide=True), B("s.sky_tex_only", "skies_c_tex_only"), B("s.sky_tod", "skies_c_tod"), B("s.sky_gradual", "skies_c_gradual"),
                        B("s.sky_compress", "skies_c_compress"),
                        N("s.sky_fade_n", "skies_n_steps", 2, 9), N("s.sky_step_s", "skies_n_step", 1, 30, 1, "s"),
                        # 0.74.23.13 (SPF 1.2.7): the storm sky arrives / leaves as the game's own blend over N game minutes
                        N("s.sky_blend_min", "skies_n_blend", 0, 60, 1, "min")),
                actions=(("skies_build", "skies_build"),), mod=True, status=True,
                tags=("tornado", "storm", "skybox", "sky"))),
    ]
