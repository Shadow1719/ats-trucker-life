"""dev 2026-11-07 (LAB) - the ADR course, the app side (the model: adr_course.py; the core: 0.9.68 adr_lock.hpp + quiz.hpp).

- Always (the course on, single player, the core connected): the game's ADR classes are LOCKED - picking one behaves
  exactly like having no skill points (the core's "ADR mode locked").
- In a recruitment agency's yard, on foot: "[F] ADR courses" next to the game's own drivers prompt. F: the core
  opens the game's skills screen and lets the ADR classes be picked again ("ADR mode agency") - a pick is not made,
  it is reported here (spf.adr {pick}) only when the game itself allows it (a free skill point).
- A pick = the course: paid (Real Economy's ledger when it is here), the waiting screen with the class picture and the
  clock skipped, then the test (core QUIZ): 2 questions of the class + 1 general; every answer right = passed ->
  "ADR grant <rank>": the game's own call gives the class (it is in the next save like any class). A wrong answer =
  failed; the fee stays paid, try again. The Hint box puts a marker on the right answer.
- Back on the truck / out of the yard / after 15 minutes: locked again."""
from __future__ import annotations

import random
import time

from . import probe_dashboard

PROMPT_SECS = 10
SESSION_S = 15 * 60
QUIZ_AFTER_MS = 9000        # the course's waiting screen first, then the test


class AdrCourseMixin:
    def _adr_cfg(self):
        from .adr_course import CourseConfig
        from .release_scope import lab_value
        s, d = self.settings, CourseConfig()
        on = s.get("adr_course") if s.get("adr_course") is not None else d.enabled
        return CourseConfig(enabled=bool(lab_value(s, "s.adr_course", on)),
                            hint=bool(s.get("adr_hint") if s.get("adr_hint") is not None else d.hint),
                            fee=s.get("adr_fee") if s.get("adr_fee") is not None else d.fee,
                            hours=s.get("adr_hours") if s.get("adr_hours") is not None else d.hours).clean()

    def _adr_events(self, name: str) -> dict:
        return probe_dashboard.core_event(f"spf.{name}")

    def _adr_mode(self, mode: str):
        if getattr(self, "_adr_mode_sent", None) == mode:
            return
        if probe_dashboard.send_command(f"ADR mode {mode}"):
            self._adr_mode_sent = mode
            self._log(f"ADR course: the game's ADR classes {'locked' if mode == 'locked' else mode}")

    def _adr_tick(self, d: dict):
        now = time.monotonic()
        if now - getattr(self, "_adr_at", 0.0) < 1.0:
            return
        self._adr_at = now
        cfg = self._adr_cfg()
        connected = bool(probe_dashboard.state.get("connected"))
        if not connected:
            self._adr_mode_sent = None                 # a new game connection: the mode again
            return
        if not cfg.enabled:
            self._adr_prompt_close()
            if getattr(self, "_adr_mode_sent", None) not in (None, "off"):
                self._adr_mode("off")
            return
        self._adr_read_events()
        sess = getattr(self, "_adr_session", None)
        walking = bool(getattr(self, "_walking", False))
        pos = d.get("truck.world.placement") or [None, None, None]
        from .adr_course import agency_near
        here = agency_near(pos[0], pos[2])
        if sess is not None and (now > sess["until"] or (not walking and not getattr(self, "_adr_test", None))
                                 or (here is None and not getattr(self, "_adr_test", None))):
            self._adr_session = sess = None
            self._log("ADR course: left the agency - the classes locked again")
        self._adr_mode("agency" if sess is not None else "locked")
        if sess is None and walking and here is not None:
            if getattr(self, "_adr_offer", None) is None or now - getattr(self, "_adr_prompt_at", 0.0) > PROMPT_SECS - 2:
                probe_dashboard.send_command(f"PROMPT F\t{self.t('adr_prompt')}\t{PROMPT_SECS}")
                self._adr_prompt_at = now
                if getattr(self, "_adr_offer", None) is None:
                    self._log(f"ADR course: at the agency in {here.get('city')} - offered")
            self._adr_offer = here
        else:
            self._adr_prompt_close()

    def _adr_prompt_close(self):
        if getattr(self, "_adr_offer", None) is not None:
            self._adr_offer = None
            probe_dashboard.send_command("PROMPT clear")

    def adr_open(self) -> bool:
        return getattr(self, "_adr_offer", None) is not None

    def _adr_game_min(self):
        with probe_dashboard.lock:
            return (probe_dashboard.state.get("data") or {}).get("game.time")

    def adr_press(self):
        here = getattr(self, "_adr_offer", None)
        if here is None:
            return
        self._adr_prompt_close()
        from .adr_course import is_open, next_open
        gm = self._adr_game_min()
        if not isinstance(gm, (int, float)):
            self._log("ADR course: no game time - cannot tell the agency's hours")
            return
        if not is_open(gm):                            # closed: wait until the next course start, or not now
            wait, when = next_open(gm)
            self._adr_ask = {"wait": wait, "here": here}
            probe_dashboard.send_command(f"QUIZ show\t{self.t('adr_title')}\t{self.t('adr_closed', w=when, h=self._adr_hm(wait))}"
                                         f"\t{self.t('adr_wait_yes', w=when)}|{self.t('adr_wait_no')}\t-1\t")
            self._log(f"ADR course: the agency is closed - next course start {when} (in {self._adr_hm(wait)}) - asked")
            return
        self._adr_session_start(here)

    @staticmethod
    def _adr_hm(minutes: int) -> str:
        h, m = divmod(int(minutes), 60)
        return f"{h} h {m:02d} min" if h else f"{m} min"

    def _adr_session_start(self, here: dict):
        self._adr_session = {"until": time.monotonic() + SESSION_S, "city": here.get("city")}
        self._adr_mode("agency")
        probe_dashboard.send_command("ADR open")
        self._toast(self.t("adr_pick_one"), "road", "user", self.t("adr_title"), "info")
        self._log(f"ADR course: the agency in {here.get('city')} - the game's skills screen, pick a class")

    def _adr_read_events(self):
        ev = self._adr_events("adr")
        seq = ev.get("seq")
        if seq is not None and seq != getattr(self, "_adr_seq", None):
            first = getattr(self, "_adr_seq", None) is None
            self._adr_seq = seq
            if not first:
                self._adr_core_event(ev)
        q = self._adr_events("quiz")
        seq = q.get("seq")
        if seq is not None and seq != getattr(self, "_adr_quiz_seq", None):
            first = getattr(self, "_adr_quiz_seq", None) is None
            self._adr_quiz_seq = seq
            if not first:
                self._adr_quiz_event(q)

    def _adr_core_event(self, ev: dict):
        if "pick" in ev and getattr(self, "_adr_session", None) is not None and not getattr(self, "_adr_test", None):
            from .adr_course import is_open, next_open
            gm = self._adr_game_min()
            if not is_open(gm):                        # past 13:00 on the screen: no course started now
                when = next_open(gm)[1] if isinstance(gm, (int, float)) else "?"
                self._toast(self.t("adr_too_late", w=when), "road", "warn", self.t("adr_title"), "warn")
                self._log(f"ADR course: a class picked after the last course start - next {when}")
                return
            self._adr_course_start(int(ev["pick"]))
        elif "granted" in ev:
            from .adr_course import CLASS_NAME, RANK_CLASS
            cls = RANK_CLASS.get(int(ev.get("rank") or 0), "?")
            if ev.get("granted"):
                self._toast(self.t("adr_granted", c=cls, n=CLASS_NAME.get(cls, "")), "road", "good", self.t("adr_title"), "good")
                self._log(f"ADR course: class {cls} is yours (the game's own call)")
            else:
                self._toast(self.t("adr_grant_failed"), "road", "warn", self.t("adr_title"), "warn")
                self._log(f"ADR course: class {cls} could not be given ({ev})")
        elif "opened" in ev and not ev.get("opened"):
            self._toast(self.t("adr_open_failed"), "road", "warn", self.t("adr_title"), "warn")

    def _adr_course_start(self, rank: int):
        from .adr_course import CLASS_NAME, RANK_CLASS, questions_for
        cfg = self._adr_cfg()
        cls = RANK_CLASS.get(rank)
        if cls is None:
            return
        test = questions_for(rank, rng=random.Random())
        if not test:
            self._log("ADR course: no questions for this class - nothing charged")
            return
        self._adr_test = {"rank": rank, "cls": cls, "test": test, "picks": [], "hint": cfg.hint}
        with probe_dashboard.lock:
            gt = (probe_dashboard.state.get("data") or {}).get("game.time")
        if cfg.fee and hasattr(self, "_ow_expense"):
            self._ow_expense("misc", int(cfg.fee) * 100, f"ADR course - class {cls}", gt)
        elif cfg.fee:
            self._log("ADR course: no Real Economy here - not charged")
        minutes = int(round(cfg.hours * 60))
        title = self.t("adr_course_title", c=cls)
        text = self.t("adr_course_text", n=CLASS_NAME.get(cls, ""), h=f"{cfg.hours:g}", p=cfg.fee)
        if hasattr(probe_dashboard, "skip_screen"):
            probe_dashboard.skip_screen("wait", title, text, minutes, picture="wait_class")
            probe_dashboard.skip_screen_off_later(getattr(self, "root", None), QUIZ_AFTER_MS - 500)
        if not probe_dashboard.send_command(f"SKIP {minutes}"):
            self._log("ADR course: the clock could not be moved (no Trucker Life Core)")
        self._log(f"ADR course: class {cls} - ${cfg.fee}, {cfg.hours:g} h, then the test ({len(test)} questions)")
        root = getattr(self, "root", None)
        if root is not None:
            root.after(QUIZ_AFTER_MS, self._adr_quiz_show)
        else:
            self._adr_quiz_show()

    def _adr_quiz_show(self):
        t = getattr(self, "_adr_test", None)
        if t is None:
            return
        i = len(t["picks"])
        q = t["test"][i]
        hint = q["right"] if t["hint"] else -1
        answers = "|".join(a.replace("|", "/").replace("\t", " ") for a in q["a"])
        probe_dashboard.send_command(f"QUIZ show\t{self.t('adr_exam_title', c=t['cls'])}\t{q['q']}\t{answers}\t{hint}"
                                     f"\t{i + 1} / {len(t['test'])}")

    def _adr_quiz_event(self, ev: dict):
        ask = getattr(self, "_adr_ask", None)
        if ask is not None and getattr(self, "_adr_test", None) is None:
            self._adr_ask = None
            probe_dashboard.send_command("QUIZ hide")
            if ev.get("pick") == 0:                    # wait until the agency opens: the clock skips, then the screen
                title = self.t("adr_title")
                from .adr_course import opening_wait_screen
                kind, pic = opening_wait_screen(ask["wait"])
                if hasattr(probe_dashboard, "skip_screen"):
                    probe_dashboard.skip_screen(kind, title, self.t("adr_waiting"), ask["wait"], picture=pic)
                    probe_dashboard.skip_screen_off_later(getattr(self, "root", None), QUIZ_AFTER_MS - 500)
                if not probe_dashboard.send_command(f"SKIP {ask['wait']}"):
                    self._log("ADR course: the clock could not be moved (no Trucker Life Core)")
                    return
                self._log(f"ADR course: waited {self._adr_hm(ask['wait'])} for the agency to open")
                root = getattr(self, "root", None)
                if root is not None:
                    root.after(QUIZ_AFTER_MS, lambda: self._adr_session_start(ask["here"]))
                else:
                    self._adr_session_start(ask["here"])
            else:
                self._log("ADR course: not now (the agency is closed)")
            return
        t = getattr(self, "_adr_test", None)
        if t is None:
            return
        if ev.get("act") == "done":
            self._adr_test = None
            probe_dashboard.send_command("QUIZ hide")
            return
        if "pick" not in ev:
            return
        t["picks"].append(int(ev["pick"]))
        q = t["test"][len(t["picks"]) - 1]
        if t["picks"][-1] != q["right"] or len(t["picks"]) == len(t["test"]):
            from .adr_course import grade
            ok = grade(t["test"], t["picks"])
            key = "adr_passed" if ok else "adr_failed"
            probe_dashboard.send_command(f"QUIZ result\t{self.t('adr_exam_title', c=t['cls'])}\t{self.t(key, c=t['cls'])}"
                                         f"\t{1 if ok else 0}")
            self._log(f"ADR course: class {t['cls']} test {'PASSED' if ok else 'failed'} ({len(t['picks'])} answered)")
            if ok:
                probe_dashboard.send_command(f"ADR grant {t['rank']}")
            t["done"] = True
            return
        self._adr_quiz_show()
