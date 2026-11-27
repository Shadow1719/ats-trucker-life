"""dev 2026-11-07 LAB: the ADR course at a recruitment agency (adr_course.py, adr_course_ui.py, core 0.9.68)."""
import random
import unittest
from pathlib import Path
from unittest import mock

from companion import adr_course, adr_course_ui, probe_dashboard
from companion.core_src import core_source   # 2026-11-10: the core with its cut-out blocks

ROOT = Path(__file__).resolve().parents[1]


class Settings(dict):
    def set(self, k, v):
        self[k] = v


class App(adr_course_ui.AdrCourseMixin):
    def __init__(self, **s):
        self.settings = Settings({"scope_lab": True, "adr_course": True, **s})
        self.logs, self.toasts, self.paid = [], [], []
        self._walking = False

    def t(self, key, **kw):
        return key + (str(sorted(kw.items())) if kw else "")

    def _log(self, text):
        self.logs.append(text)

    def _toast(self, *a):
        self.toasts.append(a)

    def _ow_expense(self, cat, cents, reason, gt):
        self.paid.append((cat, cents, reason))


class ModelTests(unittest.TestCase):
    def test_agencies_from_the_map(self):
        rows = adr_course.agencies()
        self.assertGreaterEqual(len(rows), 70)
        a = rows[0]
        self.assertEqual(adr_course.agency_near(a["x"] + 30, a["z"] - 40, rows), a)
        self.assertIsNone(adr_course.agency_near(a["x"] + 400, a["z"], rows))
        self.assertIsNone(adr_course.agency_near(None, 1.0, rows))

    def test_every_class_has_questions_shuffled_and_graded(self):
        for rank, cls in adr_course.RANK_CLASS.items():
            test = adr_course.questions_for(rank, rng=random.Random(rank))
            self.assertEqual(len(test), 3, cls)
            for q in test:
                self.assertIn(q["right"], range(len(q["a"])))
            self.assertTrue(adr_course.grade(test, [q["right"] for q in test]))
            self.assertFalse(adr_course.grade(test, [q["right"] for q in test][:-1] + [(test[-1]["right"] + 1) % 3]))
            self.assertFalse(adr_course.grade(test, [q["right"] for q in test][:2]))

    def test_answers_are_shuffled_not_always_first(self):
        rights = {q["right"] for s in range(40) for q in adr_course.questions_for(3, rng=random.Random(s))}
        self.assertGreater(len(rights), 1)


class HoursTests(unittest.TestCase):
    def test_monday_to_friday_9_to_13(self):
        self.assertTrue(adr_course.is_open(9 * 60))                       # Mon 09:00
        self.assertTrue(adr_course.is_open(4 * 1440 + 13 * 60))           # Fri 13:00, the last start
        self.assertFalse(adr_course.is_open(13 * 60 + 1))                 # Mon 13:01
        self.assertFalse(adr_course.is_open(8 * 60 + 59))
        self.assertFalse(adr_course.is_open(5 * 1440 + 10 * 60))          # Sat 10:00
        self.assertFalse(adr_course.is_open(None))

    def test_next_opening(self):
        self.assertEqual(adr_course.next_open(14 * 60), (1440 - 14 * 60 + 9 * 60, "Tue 09:00"))
        self.assertEqual(adr_course.next_open(4 * 1440 + 14 * 60)[1], "Mon 09:00")   # Fri afternoon -> Monday
        self.assertEqual(adr_course.next_open(7 * 1440 + 8 * 60), (60, "Mon 09:00"))   # the next week's Monday
        self.assertEqual(adr_course.next_open(600)[0], 0)


class OpeningWaitPictureTests(unittest.TestCase):
    def test_never_the_classroom_a_night_is_the_bunk(self):
        self.assertEqual(adr_course.opening_wait_screen(37 * 60), ("sleep", "wait_sleep"))
        seen = {adr_course.opening_wait_screen(90, random.Random(s)) for s in range(30)}
        self.assertEqual(seen, {("rest", "wait_rest"), ("wait", "wait_noload")})


class FlowTests(unittest.TestCase):
    def setUp(self):
        self.sent = []
        patches = [mock.patch.object(probe_dashboard, "send_command", side_effect=lambda l: self.sent.append(l) or True),
                   mock.patch.dict(probe_dashboard.state, {"connected": True, "data": {"game.time": 600}}),   # Mon 10:00
                   mock.patch.object(probe_dashboard, "skip_screen", return_value=True),
                   mock.patch.object(probe_dashboard, "skip_screen_off_later")]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.agency = adr_course.agencies()[0]

    def tick(self, app, at_agency=True):
        app._adr_at = 0.0
        pos = [self.agency["x"] + 20, 0, self.agency["z"]] if at_agency else [0.0, 0, 0.0]
        with mock.patch.object(app, "_adr_events", return_value={}):
            app._adr_tick({"truck.world.placement": pos})

    def test_locked_always_off_without_the_lab(self):
        app = App()
        self.tick(app, at_agency=False)
        self.assertIn("ADR mode locked", self.sent)
        app2 = App(scope_lab=False)
        self.sent.clear()
        self.tick(app2, at_agency=False)
        self.assertNotIn("ADR mode locked", self.sent)

    def test_prompt_only_on_foot_in_the_yard_then_the_skills_screen(self):
        app = App()
        self.tick(app)
        self.assertFalse(app.adr_open())                      # in the truck: no prompt
        app._walking = True
        self.tick(app)
        self.assertTrue(app.adr_open())
        self.assertTrue(any(l.startswith("PROMPT F\tadr_prompt") for l in self.sent))
        app.adr_press()
        self.assertEqual(self.sent[-2:], ["ADR mode agency", "ADR open"])
        self.assertFalse(app.adr_open())

    def test_a_pick_is_the_course_then_the_test_then_the_grant(self):
        app = App(adr_fee=400, adr_hours=6)
        app._walking = True
        self.tick(app)
        app.adr_press()
        app._adr_core_event({"pick": 3, "points": 2})
        self.assertEqual(app.paid, [("misc", 40000, "ADR course - class 3")])
        self.assertIn("SKIP 360", self.sent)
        test = app._adr_test["test"]
        self.assertTrue(self.sent[-1].startswith("QUIZ show\t"))
        self.assertTrue(self.sent[-1].endswith("\t-1\t1 / 3"))   # no Hint: no marker
        for q in test:
            app._adr_quiz_event({"pick": q["right"]})
        self.assertIn("ADR grant 3", self.sent)
        self.assertTrue(any(l.startswith("QUIZ result\t") and l.endswith("\t1") for l in self.sent))
        app._adr_quiz_event({"act": "done"})
        self.assertIsNone(app._adr_test)

    def test_a_wrong_answer_fails_and_nothing_is_granted(self):
        app = App(adr_hint=True)
        app._walking = True
        self.tick(app)
        app.adr_press()
        app._adr_core_event({"pick": 1})
        q = app._adr_test["test"][0]
        self.assertTrue(self.sent[-1].endswith(f"\t{q['right']}\t1 / 3"))   # the Hint marker on the right one
        app._adr_quiz_event({"pick": (q["right"] + 1) % len(q["a"])})
        self.assertFalse(any(l.startswith("ADR grant") for l in self.sent))
        self.assertTrue(self.sent[-1].startswith("QUIZ result\t") and self.sent[-1].endswith("\t0"))

    def test_a_pick_outside_an_agency_session_is_ignored(self):
        app = App()
        app._adr_core_event({"pick": 2})
        self.assertIsNone(getattr(app, "_adr_test", None))
        self.assertEqual(app.paid, [])

    def at_agency_press(self, app):
        app._walking = True
        self.tick(app)
        app.adr_press()

    def test_closed_asks_wait_or_not_now(self):
        probe_dashboard.state["data"] = {"game.time": 5 * 1440 + 20 * 60}     # Sat 20:00
        app = App()
        self.at_agency_press(app)
        self.assertIsNone(getattr(app, "_adr_session", None))
        self.assertTrue(self.sent[-1].startswith("QUIZ show\tadr_title\tadr_closed"))
        self.assertIn("adr_wait_yes", self.sent[-1])
        app._adr_quiz_event({"pick": 1})                                       # not now
        self.assertIsNone(getattr(app, "_adr_session", None))
        self.assertFalse(any(l.startswith("SKIP") for l in self.sent))

    def test_closed_wait_skips_to_monday_9_then_the_screen(self):
        probe_dashboard.state["data"] = {"game.time": 5 * 1440 + 20 * 60}     # Sat 20:00 -> Mon 09:00 = 37 h
        app = App()
        self.at_agency_press(app)
        app._adr_quiz_event({"pick": 0})
        self.assertIn(f"SKIP {37 * 60}", self.sent)
        self.assertEqual(self.sent[-2:], ["ADR mode agency", "ADR open"])
        self.assertIsNotNone(app._adr_session)

    def test_a_pick_after_13_starts_no_course(self):
        app = App()
        self.at_agency_press(app)
        probe_dashboard.state["data"] = {"game.time": 14 * 60}                # the screen left open past 13:00
        app._adr_core_event({"pick": 2})
        self.assertIsNone(getattr(app, "_adr_test", None))
        self.assertEqual(app.paid, [])
        self.assertIn("adr_too_late", str(app.toasts[-1]))

    def test_leaving_the_yard_locks_again(self):
        app = App()
        app._walking = True
        self.tick(app)
        app.adr_press()
        app._walking = False
        self.tick(app)
        self.assertIsNone(app._adr_session)
        self.assertEqual(self.sent[-1], "ADR mode locked")


class CoreTests(unittest.TestCase):
    def test_core_finds_the_vtable_at_run_time_and_keeps_the_games_rule(self):
        src = (ROOT / "tools" / "spf-probe" / "adr_lock.hpp").read_text(encoding="ascii")
        for part in ("kCanToggle[109]", "kToggle[165]", "kSetRank[146]", "put(0x50", "put(0x58",
                     "g_set(obj, (unsigned)r, 2)", "writes_allowed()", '"screen.skills"'):
            self.assertIn(part, src)
        plugin = core_source()
        self.assertIn('line.rfind("ADR ", 0) == 0', plugin)
        self.assertIn("adrlock::tick()", plugin)
        self.assertIn('line.rfind("QUIZ show\\t", 0) == 0', plugin)


if __name__ == "__main__":
    unittest.main()
