"""0.73.68: the pre-trip on foot - steps from the probe's zones, a finding per step."""
import random
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

from companion import inspect_ui, probe_dashboard, ptf_ui
from companion.pretrip_findings import Findings, FindingsConfig


class S(dict):
    def get(self, k, d=None):
        return super().get(k, d)


class App(inspect_ui.InspectMixin, ptf_ui.PtfMixin):     # both the Mechanical addon's (2026-11-05)
    def __init__(self):
        self.settings = S(pretrip_foot="on")
        self.duty = SimpleNamespace(config=SimpleNamespace(pretrip_mode="quick", pretrip_key="backspace"), manual="off")
        self.lang = "en"
        self.sent, self.logs, self.toasts, self.finished = [], [], [], 0
        self._pretrip = {"foot": True, "minutes": 20, "game_t0": 100, "before": "off", "done": False}
        self.root = SimpleNamespace(after=lambda ms, fn: None)
        self.f = Findings(catalog={
            "L1": {"id": "L1", "slug": "bulb", "zone": "lights", "frequency": {}, "repair": {}, "phone": {}},
            "C1": {"id": "C1", "slug": "hose", "zone": "coupling", "frequency": {}, "repair": {}, "phone": {}}})
        self.f.save = lambda p: None
        self._ptf_path = None
        self.cfg = FindingsConfig(chance_pct=0)

    def t(self, key, **kw):
        return key

    def _log(self, text):
        self.logs.append(text)

    def _toast(self, *a):
        self.toasts.append(a)

    def _ptf(self):
        return self.f

    def _ptf_cfg(self):
        return self.cfg

    def _pretrip_finish(self):
        self.finished += 1
        self._pretrip["done"] = True

    def feature_status(self, *a):
        pass

    def ptf_status(self):
        return ""


class InspectTests(unittest.TestCase):
    def setUp(self):
        self.app = App()
        p = mock.patch.object(probe_dashboard, "send_command", side_effect=lambda c: self.app.sent.append(c) or True)
        p.start()
        self.addCleanup(p.stop)
        self.events = {}
        sess = SimpleNamespace(_lock=threading.Lock(), last_events=self.events)
        q = mock.patch.object(probe_dashboard, "session", sess)
        q.start()
        self.addCleanup(q.stop)

    def push(self, **ev):
        self.events["spf.inspect"] = {"seq": (self.events.get("spf.inspect") or {}).get("seq", 0) + 1, **ev}
        self.app._insp_tick()

    def test_walk_all_steps_then_finish(self):
        self.assertTrue(self.app.insp_start())
        self.assertTrue(self.app.sent[-1].startswith("INSPECT start "))
        self.push(started=["front", "rear"])
        self.push(zone="front", step="front", step_done=1, all=0)
        self.assertTrue(self.app.sent[-1].startswith("INSPECT note front\t0"))
        self.push(zone="rear", step="rear", step_done=1, all=1)
        self.assertEqual(self.app.finished, 1)

    def test_a_step_can_find_a_defect(self):
        self.app.cfg = FindingsConfig(chance_pct=99)
        with mock.patch.object(random, "Random", return_value=random.Random(1)):
            self.app.insp_start()
            self.push(started=["front"])
            self.push(zone="front", step="front", step_done=1, all=1)
        self.assertTrue(any(c.startswith("INSPECT note front\t1") for c in self.app.sent))
        self.assertEqual([d.id for d in self.app.f.open], ["L1"])

    def test_a_defect_the_driver_fixes_comes_with_an_f_prompt(self):
        # 0.74.25.10 (the maintainer: "no service needed -> an F prompt: washer fluid, cleaning the lights...")
        self.app.cfg = FindingsConfig(chance_pct=99)
        with mock.patch.object(random, "Random", return_value=random.Random(1)):
            self.app.insp_start()
            self.push(started=["front", "rear"])
            self.app.f.catalog.setdefault("L1", {}).update({"slug": "washer_empty", "repair": {"mode": "driver_part", "driver_can_fix_on_site": True}})
            self.push(zone="front", step="front", step_done=1, all=0)
        self.assertIn("PROMPT F	Top up the washer fluid	25", self.app.sent)
        self.assertTrue(self.app.ptf_fix_open())
        self.app.ptf_repair = lambda ids: self.app.f.repair(ids)   # duty_ui's, not in this test app
        self.app.ptf_fix_press()
        self.assertEqual(self.app.f.open, [])
        self.assertIn("PROMPT clear", self.app.sent)

    def test_a_low_tire_sounds_hollow_from_the_start(self):
        # 0.73.94: decided when the walk starts - the probe is told which tire to make sound empty; made real at the end
        self.app.f.catalog = {"T1": {"id": "T1", "slug": "tire_mildly_low", "zone": "wheels_tires", "frequency": {},
                                     "repair": {}, "phone": {}}}
        # _insp_preroll caps the per-step chance at 99 %, so chance_pct=100 alone still misses 1 run in 100: seeded RNG
        self.app.cfg = FindingsConfig(chance_pct=100)
        self.app.settings["spare_on"] = False                          # the spare (test_spare_tire) off: an open defect
        self.app.insp_start()
        with mock.patch.object(random, "Random", return_value=random.Random(1)):
            self.push(started=["drive"])
        bad = [c for c in self.app.sent if c.startswith("INSPECT bad ")]
        self.assertEqual(len(bad), 1)
        self.assertIn(bad[0][12:], ("drive_l", "drive_r"))
        self.assertEqual(self.app.f.open, [])                        # nothing kept before the step is done
        self.push(zone="drive_l", step="drive", step_done=1, all=1)
        self.assertEqual([d.id for d in self.app.f.open], ["T1"])

    def test_a_repaired_point_is_open_again_and_checks_ok(self):
        # 0.74.25.53 (the maintainer 2026-11-01: the flat changed, "but it stayed in the report with problems")
        self.app.insp_start()
        self.push(started=["drive", "rear"])
        zone = "drive_l"
        self.app._insp.setdefault("bad", set()).add(zone)              # the flat wheel (flat_on_started's INSPECT bad)
        self.push(zone=zone, step="drive", step_done=1, all=0)
        self.assertIn("drive", self.app._insp["done"])
        self.app.insp_reopen(zone, "spare on")
        self.assertIn(f"INSPECT reset {zone}", self.app.sent)
        self.assertNotIn("drive", self.app._insp["done"])
        self.assertNotIn(zone, self.app._insp["bad"])
        self.push(zone=zone, step="drive", step_done=1, all=0)          # checked once more: OK this time
        self.assertTrue(self.app.sent[-1].startswith("INSPECT note drive\t0"))


    def test_truck_moved_aborts(self):
        self.app.insp_start()
        self.push(stop="moved")
        self.assertIsNone(self.app._pretrip)



class CheckModeTests(InspectTests):
    """0.74.23.14 (the maintainer: "the check is an ACTION in the zone, not automatic; keep walking past as an easy pre-check,
    quicker but you may miss something"; "what you did not check is where problems can come from")."""

    def test_start_sends_both_and_the_key(self):
        """0.74.23.20: both ways at once - not a setting any more."""
        self.app.insp_start()
        self.assertTrue(self.app.sent[-1].startswith("INSPECT start 2.5 1.8 both F\t"))
        self.app.settings["insp_key"] = "e"                          # another key can be chosen
        self.app.insp_start()
        self.assertTrue(self.app.sent[-1].startswith("INSPECT start 2.5 1.8 both E\t"))
        self.app._walking = True                                     # our own legs: F
        self.assertEqual(self.app.insp_key_label(), "F")

    def test_key_live_while_a_pre_trip_runs_with_another_walker(self):
        self.assertFalse(self.app.insp_key_live())
        self.app.insp_start()
        self.assertTrue(self.app.insp_key_live())
        self.app.insp_key_event(True)
        self.app.insp_key_event(True)                                # held: sent once
        self.app.insp_key_event(False)
        self.assertEqual([c for c in self.app.sent if c.startswith("INSPECT key")], ["INSPECT key 1", "INSPECT key 0"])

    def test_a_glance_can_miss_a_defect(self):
        self.app.cfg = FindingsConfig(chance_pct=99)
        self.app.settings.update(insp_easy_miss=90)

        class Zero(random.Random):                                   # every draw "lucky": found, then missed
            def random(self):
                return 0.0
        with mock.patch.object(random, "Random", Zero):
            self.app.insp_start()
            self.push(started=["front"])
            self.assertIn("front", self.app._insp["miss"])
            self.push(zone="front", step="front", step_done=1, all=1, easy=1)
        self.assertTrue(any(c.startswith("INSPECT note front\t0") for c in self.app.sent))   # looked fine
        self.assertEqual([(d.id, d.hidden) for d in self.app.f.open], [("L1", True)])        # on the truck, unseen
        self.assertEqual(self.app.f.known(), [])

    def test_real_check_never_misses(self):
        """The same lucky draws, but the step was checked for real (thumped / held): what is there is found."""
        self.app.cfg = FindingsConfig(chance_pct=99)
        self.app.settings.update(insp_easy_miss=90)

        class Zero(random.Random):
            def random(self):
                return 0.0
        with mock.patch.object(random, "Random", Zero):
            self.app.insp_start()
            self.push(started=["front"])
            self.push(zone="front", step="front", step_done=1, all=1, easy=0)
        self.assertEqual([(d.id, d.hidden) for d in self.app.f.open], [("L1", False)])

    def test_leaving_early_keeps_the_checked_and_hides_the_rest(self):
        self.app.cfg = FindingsConfig(chance_pct=99)

        class Zero(random.Random):                                   # every point has a defect (no luck involved)
            def random(self):
                return 0.0
        with mock.patch.object(random, "Random", Zero):
            self.app.insp_start()
            self.push(started=["front", "coupling"])
            self.push(zone="front", step="front", step_done=1, all=0)
            self.push(stop="moved")
        self.assertEqual(self.app.finished, 1)                       # the pre-trip counts (what was done)
        self.assertEqual(self.app._pretrip["minutes"], 0)             # no clock skip while rolling
        by = {d.id: d.hidden for d in self.app.f.open}
        self.assertEqual(by, {"L1": False, "C1": True})              # front seen; the coupling never looked at
        self.assertTrue(any(t[0] == "insp_partial" for t in self.app.toasts))

    def test_moved_with_nothing_checked_still_aborts(self):
        self.app.insp_start()
        self.push(started=["front"])
        self.push(stop="moved")
        self.assertIsNone(self.app._pretrip)


class AutoStartTests(unittest.TestCase):
    def make(self, **kw):
        app = App()
        app._pretrip = None
        app.started = 0
        app._pretrip_start = lambda: setattr(app, "started", app.started + 1)
        today = kw.pop("today", False)
        app.duty.config.enabled = True
        app.duty.config.pretrip_enabled = True
        app.duty.pretrip_today = lambda gt: today
        app._walking = kw.get("out", True)
        app.settings.update(kw.get("settings", {}))
        return app

    def tick(self, app, speed=0.0):
        app._insp_auto_at = -99.0
        with mock.patch.object(probe_dashboard, "state", {"data": {"truck.speed": speed, "game.time": 600}}):
            app.insp_auto_tick()

    def test_out_at_the_stopped_truck_starts_once(self):
        app = self.make()
        self.tick(app)
        self.tick(app)
        self.assertEqual(app.started, 1)

    def test_done_today_starts_too_the_book_decides(self):
        # 0.74.25: every time out - the inspection book says what still counts
        app = self.make(today=True)
        self.tick(app)
        self.assertEqual(app.started, 1)

    def test_not_when_moving_or_switched_off(self):
        for app, sp in ((self.make(), 3.0),
                        (self.make(settings={"insp_auto_start": False}), 0.0), (self.make(out=False), 0.0)):
            self.tick(app, sp)
            self.assertEqual(app.started, 0)


class BookTests(unittest.TestCase):
    """0.74.25: the inspection book - each point keeps its check and TTL across stops."""
    def setUp(self):
        import tempfile
        from pathlib import Path
        self.app = App()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app.data_dir = Path(self.tmp.name)
        self.app._book_vid = lambda: "p|T1"
        p = mock.patch.object(probe_dashboard, "send_command", side_effect=lambda c: self.app.sent.append(c) or True)
        p.start()
        self.addCleanup(p.stop)
        self.events = {}
        q = mock.patch.object(probe_dashboard, "session", SimpleNamespace(_lock=threading.Lock(), last_events=self.events))
        q.start()
        self.addCleanup(q.stop)
        self.gt = 600
        r = mock.patch.object(probe_dashboard, "state", {"data": {"game.time": 600}})
        self.state = r.start()
        self.addCleanup(r.stop)

    def push(self, **ev):
        self.events["spf.inspect"] = {"seq": (self.events.get("spf.inspect") or {}).get("seq", 0) + 1, **ev}
        self.app._insp_tick()

    def start(self, zones):
        self.app._insp = {"seen": 0, "steps": list(inspect_ui.ORDER), "done": set(), "found": [], "until": 0}
        self.app._pretrip = {"foot": True, "minutes": 20, "game_t0": 100, "before": "off", "done": False}
        self.push(started=sorted({inspect_ui.step_of(z) for z in zones}), zones=zones, trl="")

    def test_a_check_is_kept_and_sent_back_at_the_next_stop(self):
        self.start(["steer_l", "steer_r", "front"])
        self.push(zone="steer_l", step="steer", step_done=0, all=0)
        self.assertEqual(self.app.insp_book().state("p|T1", "steer_l", 610)[0], "ok")
        # 10 km on, the next stop: steer_l still counts, the others are to do
        self.app._book = None                                             # read back from the file
        self.app.sent.clear()
        self.state["data"]["game.time"] = 640
        self.start(["steer_l", "steer_r", "front"])
        self.assertTrue(any(c.startswith("INSPECT have steer_l\t1\t") for c in self.app.sent))
        self.assertFalse(any(c.startswith("INSPECT have steer_r") for c in self.app.sent))
        self.assertIsNotNone(self.app._pretrip)                           # something left: the pre-trip goes on

    def test_everything_still_counts_no_pre_trip(self):
        for z in ("steer_l", "front"):
            self.app.insp_book().mark("p|T1", z, 590, False)
        self.start(["steer_l", "front"])
        self.assertIsNone(self.app._pretrip)                              # the diagram only
        self.assertEqual(self.app.duty.manual, "off")

    def test_a_service_repair_makes_a_red_tyre_want_a_new_look(self):
        # 0.74.25.4: the game repaired it (the wheels' wear went down, standing still) - not red for ever
        self.app.insp_book().mark("p|T1", "drive_r", 590, True, "cut")
        self.app.insp_book().mark("p|T1", "front", 590, True, "lamp")
        self.app._spare = lambda: SimpleNamespace(pending=[])
        self.app._spare_tick({"truck.wear.wheels": 0.30, "truck.speed": 0.0})
        self.app._spare_tick({"truck.wear.wheels": 0.0, "truck.speed": 0.0})
        self.assertEqual(self.app.insp_book().state("p|T1", "drive_r", 600)[0], "void")
        self.assertEqual(self.app.insp_book().state("p|T1", "front", 600)[0], "found")    # the lamp was not the tyres

    def test_a_hit_on_the_road_voids_the_tyres(self):
        for z in ("steer_l", "drive_r", "front"):
            self.app.insp_book().mark("p|T1", z, 590, False)
        self.assertEqual(sorted(self.app.book_road_hit("truck_tires", "hit")), ["drive_r", "steer_l"])
        self.assertEqual(self.app.insp_book().state("p|T1", "front", 600)[0], "ok")


if __name__ == "__main__":
    unittest.main()
