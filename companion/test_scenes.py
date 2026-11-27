"""0.73.19: police / DOT / gate scenes."""
import random
import types
import unittest
from pathlib import Path
from unittest import mock

from companion import probe_dashboard, scenes_ui
from companion.app_settings import DEFAULTS
from companion.scenes import RESULTS, TROUBLE, Director


class DirectorTests(unittest.TestCase):
    def setUp(self):
        self.d = Director(rng=random.Random(4))

    def test_steps_in_order_one_speaker_and_the_result_asked(self):
        sc = self.d.build("roadside_inspection", result="result_ticket")
        self.assertEqual([ln.step for ln in sc.lines], ["greet", "ask", "check", "result_ticket", "release"])
        self.assertEqual(len({ln.char for ln in sc.lines}), 1)

    def test_country_routing(self):
        for _ in range(30):
            us = self.d.build("speeding_stop", result="result_ticket", speed=74, limit=65)
            ca = self.d.build("speeding_stop", result="result_ticket", canada=True, speed=118, limit=100)
            self.assertNotIn(self.d.chars[us.char]["home_state"], ("ON", "QC", "NB"))
            self.assertIn(self.d.chars[ca.char]["home_state"], ("ON", "QC", "NB"))
        self.assertIsNone(self.d.build("hos_violation", result="result_ticket", canada=True))   # US rules only

    def test_an_all_well_scene_never_speaks_of_a_problem(self):
        for i in range(200):
            for reason in ("scale_inspection", "roadside_inspection", "gate_checkin", "gate_checkout"):
                sc = self.d.build(reason, result="result_ok", night=bool(i % 2))
                for ln in sc.lines if sc else ():
                    if ln.step not in RESULTS:
                        self.assertFalse(any(w in ln.text.lower() for w in TROUBLE), ln.text)

    def test_placeholders_and_follow_up_keeps_the_officer(self):
        sc = self.d.build("defect_writeup", result="result_warning", defect="left headlamp")
        self.assertTrue(any("left headlamp" in ln.text for ln in sc.lines))
        self.assertFalse(any("{" in ln.text for ln in sc.lines))
        first = self.d.build("roadside_inspection", result="result_ticket")
        nxt = self.d.build("defect_writeup", result="result_ticket", defect="mud flap", prefer=first.char)
        if first.char in self.d.speakers("defect_writeup", False, False, ("greet", "ask", "check", "result_ticket", "release")):
            self.assertEqual(nxt.char, first.char)


class S:
    def __init__(self, **kw):
        self.d = kw

    def get(self, k):
        return self.d.get(k, DEFAULTS.get(k))


class App(scenes_ui.ScenesMixin):
    def __init__(self, **kw):
        kw.setdefault("scenes_pullover", False)          # the stop itself: PullOverTests
        kw.setdefault("scenes_police_pct", 100)          # 0.74.19: every fine stops you here (the roll: its own test)
        self.settings = S(**kw)
        import tempfile
        self.data_dir = tempfile.mkdtemp()                  # never the repo folder (a stray knock_audio there)
        self.where = types.SimpleNamespace(state="texas")
        self.notes, self.logs = [], []

    def _phone_note(self, *a, **k):
        self.notes.append(a)

    def _log(self, m):
        self.logs.append(m)

    def t(self, key, **kw):
        return key

    def _ow_expense(self, cat, cents, reason, gt):
        self.charged = getattr(self, "charged", []) + [(cat, cents, reason)]


class PlaybackTests(unittest.TestCase):
    def test_a_long_line_pushes_the_next_one(self):
        # 0.74.20 (the maintainer: "the officer's lines overlap a little"): the next line waits for the recording to end
        clock = [100.0]
        with mock.patch.object(scenes_ui.time, "monotonic", side_effect=lambda: clock[0]), \
                mock.patch.object(probe_dashboard, "send_command", return_value=True):
            app = App()
            app.scene_fine("speeding", {"truck.speed": 33.0, "truck.navigation.speed.limit": 29.06})
            said = []
            app._scene_say = lambda ln: said.append(clock[0]) or 9.0       # every recording 9 s long
            for _ in range(120):
                clock[0] += 0.5
                app._scenes_tick()
            gaps = [b - a for a, b in zip(said, said[1:])]
            self.assertTrue(gaps and min(gaps) >= 9.5, gaps)

    def test_each_line_in_the_dialogue_box_with_its_face(self):
        # 0.74.22 (the maintainer: an overlay with the officer, a man or a woman by the voice)
        clock = [100.0]
        sent = []
        with mock.patch.object(scenes_ui.time, "monotonic", side_effect=lambda: clock[0]),                 mock.patch.object(probe_dashboard, "send_command", side_effect=lambda c: sent.append(c) or True):
            app = App()
            from pathlib import Path as _P
            pics = _P(app.data_dir) / "portraits"
            pics.mkdir()
            for i in range(1, 27):
                for e in ("neutral", "stern", "friendly"):
                    (pics / f"KNOCK_{i:03d}_{e}.png").write_bytes(b"png")
            app.scene_fine("speeding", {"truck.speed": 33.0, "truck.navigation.speed.limit": 29.06})
            for _ in range(80):
                clock[0] += 1
                app._scenes_tick()
        shows = [c.split("	") for c in sent if c.startswith("DIALOG show")]
        self.assertTrue(shows)
        self.assertTrue(all(len(x) == 7 for x in shows))
        self.assertTrue(all(x[5] == "-" for x in shows))                 # no police stop: no button
        self.assertTrue(all(x[6] in ("L", "R") for x in shows))          # 0.74.25.56: his side (the Window button)
        self.assertTrue(any(x[1].endswith("_stern.png") for x in shows), shows[:2])   # a ticket: stern
        off = App(scenes_dialog=False)
        sent.clear()
        with mock.patch.object(probe_dashboard, "send_command", side_effect=lambda c: sent.append(c) or True):
            off._dialog_show(types.SimpleNamespace(line_id="KNOCK_001_L0001", name="X", text="hi"), 2.0)
        self.assertEqual(sent, [])

    def test_lines_come_one_by_one_on_the_phone(self):
        clock = [100.0]
        with mock.patch.object(scenes_ui.time, "monotonic", side_effect=lambda: clock[0]), \
                mock.patch.object(probe_dashboard, "send_command", return_value=True):
            app = App()
            app.scene_fine("speeding", {"truck.speed": 33.0, "truck.navigation.speed.limit": 29.06})
            app._scenes_tick()
            self.assertEqual(len(app.notes), 0)
            clock[0] += 1.0
            app._scenes_tick()
            self.assertEqual(len(app.notes), 1)
            clock[0] += 60
            app._scenes_tick()
            self.assertEqual(len(app.notes), 5)
            self.assertTrue(any("74 mph" in n[3] or "65" in n[3] for n in app.notes), app.notes)
            off = App(scenes_on=False)
            self.assertFalse(off.scene_play("pretrip_seen"))


class OneSceneAtATimeTests(unittest.TestCase):
    """0.73.30: entering a yard must not pile gate in + gate out + pickup + knock on top of each other."""

    def run_app(self, **kw):
        clock = [100.0]
        self.clock = clock
        p1 = mock.patch.object(scenes_ui.time, "monotonic", side_effect=lambda: clock[0])
        p2 = mock.patch.object(probe_dashboard, "send_command", return_value=True)
        p1.start(), p2.start()
        self.addCleanup(p1.stop), self.addCleanup(p2.stop)
        return App(**{"scenes_audio_src": "", **kw})     # no copies from the NAS into the work folder

    def drain(self, app, secs=120):
        for _ in range(secs):
            self.clock[0] += 1
            app._scenes_tick()

    def test_a_pile_up_plays_one_scene(self):
        app = self.run_app()
        self.assertTrue(app.scene_play("gate_checkin"))
        self.assertFalse(app.scene_play("gate_checkout"))
        self.assertFalse(app.scene_play("gate_checkin"))
        self.assertFalse(app.scene_free("knock"))
        self.drain(app)
        self.assertEqual(len({n[2] for n in app.notes}), 1, app.notes)     # one speaker
        self.assertLessEqual(len(app.notes), 5)

    def test_the_pause_then_the_place(self):
        app = self.run_app(scenes_gap_s=90, scenes_place_min=30)
        app.scene_play("gate_checkin")
        self.drain(app, 40)
        self.assertFalse(app.scene_play("gate_checkout"))           # inside the quiet pause
        self.drain(app, 120)
        self.assertTrue(app.scene_play("gate_checkout"))            # a different scene after the pause
        self.drain(app, 200)
        self.assertFalse(app.scene_play("gate_checkout"))           # the same one, same place, too soon
        self.clock[0] += 31 * 60
        self.assertTrue(app.scene_play("gate_checkout"))

    def test_the_officer_goes_on_and_the_switch(self):
        app = self.run_app()
        app.scene_fine("roadside", {})
        self.assertTrue(app.scene_play("defect_writeup", "result_warning", follow=True, defect="left headlamp"))
        free = self.run_app(scenes_limit=False)
        self.assertTrue(free.scene_play("gate_checkin"))
        self.assertTrue(free.scene_play("gate_checkout"))

    def test_at_most_n_lines_keeps_the_goodbye(self):
        app = self.run_app(scenes_max_lines=2)
        app.scene_fine("roadside", {})
        self.drain(app)
        self.assertEqual(len(app.notes), 2)


class PullOverTests(unittest.TestCase):
    """0.73.38 (the maintainer): siren -> you stop with the parking brake -> the driver's line -> the officer. No stop: a fine."""

    def setUp(self):
        self.clock = [100.0]
        self.sent = []
        for p in (mock.patch.object(scenes_ui.time, "monotonic", side_effect=lambda: self.clock[0]),
                  mock.patch.object(probe_dashboard, "send_command", side_effect=lambda c: self.sent.append(c) or True)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(probe_dashboard.state.pop, "data", None)
        import tempfile
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.app = App(scenes_pullover=True, scenes_audio_src="")
        self.app.data_dir = t.name

    def drive(self, speed, brake):
        probe_dashboard.state["data"] = {"truck.speed": speed, "truck.brake.parking": brake, "game.time": 5000}

    def test_nobody_talks_while_driving_then_the_stop(self):
        self.drive(25.0, False)
        self.app.scene_fine("roadside", {})
        self.app.scene_defect("left headlamp", True)          # the officer goes on with it - after the stop
        for _ in range(30):
            self.clock[0] += 1
            self.app._scenes_tick()
        # 0.74.4: only the loudspeaker while you drive ("Name (po_pa)"); nobody comes to the window yet
        pa = [n for n in self.app.notes if n[0] == "road" and "(po_pa)" in str(n[2])]
        self.assertEqual([n for n in self.app.notes if n[0] == "road" and n[2] != "po_title" and n not in pa], [])
        self.assertTrue(pa)
        self.assertLessEqual(len(pa), 3)
        self.assertTrue(any(c.startswith("SND play") and "pullover_yelp" in c for c in self.sent))
        self.drive(0.0, False)
        self.app._scenes_tick()
        self.assertIsNotNone(self.app._pullover)               # stopped, but no parking brake yet
        self.assertNotIn("SPAWN vehicle police", self.sent)     # 0.74.19: never while you drive
        self.drive(0.0, True)
        self.app._scenes_tick()
        self.assertIsNone(self.app._pullover)
        self.assertEqual(self.sent.count("SPAWN vehicle police"), 1)   # once, as the parking brake goes on
        for _ in range(120):
            self.clock[0] += 1
            self.app._scenes_tick()
        speakers = [n[2] for n in self.app.notes if n[2] != "po_title" and n not in pa]
        self.assertEqual(speakers[0], "po_driver")             # the driver first
        officer = pa[0][2].replace(" (po_pa)", "")
        self.assertIn(officer, speakers)                       # the one on the loudspeaker comes to the window
        self.assertGreater(len(speakers), 3)
        self.assertTrue(any("left headlamp" in n[3] for n in self.app.notes))

    def test_no_stop_is_a_fine_and_the_driver_says_so(self):
        self.drive(25.0, False)
        self.app.scene_fine("speeding", {"truck.speed": 33.0, "truck.navigation.speed.limit": 29.06})
        self.clock[0] += 91
        self.app._scenes_tick()
        self.assertEqual(self.app.charged, [("fines", 150000, "Failure to yield to police")])
        self.assertIsNone(self.app._pullover)
        self.clock[0] += 5
        self.app._scenes_tick()
        self.assertTrue(any(n[2] == "po_driver" for n in self.app.notes))

    def test_driving_off_during_the_talk_restarts_the_chase(self):
        # 0.74.19 (the maintainer): drive off while the officer talks -> the chase again, a short timer, a bonus on the fine
        self.drive(25.0, False)
        self.app.scene_fine("roadside", {})
        self.app._scenes_tick()
        self.drive(0.0, True)
        self.app._scenes_tick()
        self.assertIsNone(self.app._pullover)
        self.clock[0] += 5
        self.app._scenes_tick()
        self.assertIsNotNone(self.app._po_talk)
        self.drive(10.0, False)                                # off he goes
        self.app._scenes_tick()
        po = self.app._pullover
        self.assertIsNotNone(po)
        self.assertEqual(po["fine_extra"], 1000)
        self.assertAlmostEqual(po["deadline"] - self.clock[0], 20.0)
        self.assertEqual([x for x in self.app._scene_queue if x[0] >= self.clock[0]], [])   # the talk was cut
        self.clock[0] += 21
        self.app._scenes_tick()
        self.assertEqual(self.app.charged[-1], ("fines", 250000, "Failure to yield to police (drove off during the stop)"))

    def test_pay_and_skip_ends_the_talk(self):
        # 0.74.22 (the maintainer: "a pay & skip button - no waiting through the whole talk"; the cursor while it shows)
        self.drive(25.0, False)
        self.app.scene_fine("roadside", {})
        self.app._scenes_tick()
        self.drive(0.0, True)
        self.app._scenes_tick()
        talk = self.app._po_talk
        self.assertIsNotNone(talk)
        self.assertTrue(talk["ticket"])
        self.assertTrue(self.app._scene_queue)
        with mock.patch.object(self.app, "_dialog_last", return_value={"seq": 7, "act": "skip"}):
            self.clock[0] += 1
            self.app._scenes_tick()
        self.assertIsNone(self.app._po_talk)
        self.assertEqual(self.app._scene_queue, [])
        self.assertIn("DIALOG hide", self.sent)
        self.assertTrue(any("paid & skipped" in x for x in self.app.logs))
        self.assertEqual(getattr(self.app, "charged", []), [])   # the game's ticket was the fine: nothing more

    def test_stopping_again_costs_the_extra(self):
        self.drive(25.0, False)
        self.app.scene_fine("roadside", {})
        self.app._scenes_tick()
        self.drive(0.0, True)
        self.app._scenes_tick()
        self.clock[0] += 5
        self.drive(10.0, False)
        self.app._scenes_tick()
        self.clock[0] += 5
        self.drive(0.0, True)
        self.app._scenes_tick()
        self.assertIsNone(self.app._pullover)
        self.assertEqual(self.app.charged, [("fines", 100000, "Drove off during a police stop")])

    def test_the_chance_of_a_stop(self):
        # 0.74.19 (the maintainer): "75 % that the police stop you, not every time"
        never = App(scenes_pullover=True, scenes_audio_src="", scenes_police_pct=0)
        never.data_dir = self.app.data_dir
        never.scene_fine("red_signal", {})
        self.assertIsNone(getattr(never, "_pullover", None))
        self.assertTrue(any("none this time" in x for x in never.logs))
        with mock.patch.object(scenes_ui.random, "random", return_value=0.5):
            half = App(scenes_pullover=True, scenes_audio_src="", scenes_police_pct=75)
            half.data_dir = self.app.data_dir
            half.scene_fine("red_signal", {})
        self.assertIsNotNone(half._pullover)

    def test_a_pause_stops_the_clock(self):
        # 0.74.19 (the maintainer): the fine for not stopping came while the game was paused
        self.drive(25.0, False)
        self.app.scene_fine("speeding", {"truck.speed": 33.0, "truck.navigation.speed.limit": 29.06})
        self.app._scenes_tick()
        probe_dashboard.state["data"] = {"truck.speed": 0.0, "truck.brake.parking": False, "game.paused": True}
        for _ in range(300):                                   # five minutes in the pause menu
            self.clock[0] += 1
            self.app._scenes_tick()
        self.assertEqual(getattr(self.app, "charged", []), [])
        self.assertIsNotNone(self.app._pullover)
        self.drive(25.0, False)
        self.clock[0] += 91
        self.app._scenes_tick()
        self.assertEqual(len(self.app.charged), 1)             # 90 s of driving on, then the fine


class GlassTests(unittest.TestCase):
    """0.74.4 (the maintainer): outside voices muffled behind a shut window, louder through an open one; the scale on the right."""

    def setUp(self):
        import math, struct, tempfile, wave
        self.sent = []
        p = mock.patch.object(probe_dashboard, "send_command", side_effect=lambda c: self.sent.append(c) or True)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(probe_dashboard.state.pop, "data", None)
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.f = Path(t.name) / "KNOCK_X_L0001.wav"
        with wave.open(str(self.f), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
            w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(i / 3))) for i in range(4000)))
        self.app = App(scenes_volume=100)
        self.app.data_dir = t.name

    def play(self, side, wl, wr, out=0.0):
        probe_dashboard.state["data"] = {"cab.window_left": wl, "cab.window_right": wr, "cab.camera_out": out}
        self.sent.clear()
        self.app._outside_play(self.f, side)
        parts = self.sent[0].split(" ", 6)
        return float(parts[2]), float(parts[5]), parts[6]                     # x, volume, file

    def test_shut_is_muffled_and_quieter_open_is_louder(self):
        x, vol, f = self.play("left", 0.0, 0.0)
        self.assertTrue(f.endswith("_muf.wav") and Path(f).is_file())
        self.assertLess(vol, 1.0)
        x, vol, f = self.play("left", 1.0, 0.0)
        self.assertTrue(f.endswith("L0001.wav"))
        self.assertGreater(vol, 1.0)
        self.assertLess(x, 0)                                                # the driver's side
        x, vol, f = self.play("right", 1.0, 0.0)                              # left open, the scale talks on the right
        self.assertTrue(f.endswith("_muf.wav"))
        self.assertGreater(x, 0)
        x, vol, f = self.play("right", 0.0, 0.0, out=1.0)                     # the camera outside: no glass
        self.assertTrue(f.endswith("L0001.wav"))

    def test_the_loudspeaker_carries_through_a_shut_cab(self):
        # 0.74.18 (the maintainer: lights behind, a fine, but no voice): the 700 Hz glass copy at 0.63 was a mumble
        probe_dashboard.state["data"] = {"cab.window_left": 0.0, "cab.window_right": 0.0, "cab.camera_out": 0.0}
        self.sent.clear()
        self.app._outside_play(self.f, "behind", loud=True)
        parts = self.sent[0].split(" ", 6)
        self.assertTrue(parts[6].endswith("_muf2200.wav") and Path(parts[6]).is_file())
        self.assertGreaterEqual(float(parts[5]), 1.5)

    def test_older_probe_or_switched_off_as_before(self):
        probe_dashboard.state["data"] = {}
        self.app._outside_play(self.f, "left")
        self.assertTrue(self.sent[-1].endswith("L0001.wav"))
        off = App(scenes_glass=False)
        off.data_dir = self.app.data_dir
        probe_dashboard.state["data"] = {"cab.window_left": 0.0, "cab.window_right": 0.0, "cab.camera_out": 0.0}
        off._outside_play(self.f, "left")
        self.assertTrue(self.sent[-1].endswith("L0001.wav"))

    def test_the_scale_speaks_from_the_right(self):
        app = App(scenes_audio_src="")
        app.scene_play("scale_inspection", "result_ok")
        self.assertTrue(set(app._scene_side.values()) == {"right"})


class PoliceLightsTests(PullOverTests):
    """0.73.52: the light bar on the screen edges - on with the siren, on while he talks, off on a flight."""

    def test_on_with_the_stop_longer_after_it_off_when_fined(self):
        self.drive(25.0, False)
        self.app.scene_fine("roadside", {})
        on = [c for c in self.sent if c.startswith("LIGHTS on")]
        self.assertEqual(len(on), 1)
        self.assertTrue(on[0].startswith("LIGHTS on 95 "))
        self.assertEqual(on[0].split()[4:], ["0", "1"])                       # soft by default, streaks on
        self.drive(0.0, True)
        self.app._scenes_tick()
        self.assertTrue(self.sent[-1].startswith("LIGHTS on 60") or any(c.startswith("LIGHTS on 60") for c in self.sent))
        self.app._pullover = None
        self.sent.clear()
        self.drive(25.0, False)
        self.app.scene_fine("speeding", {"truck.speed": 33.0, "truck.navigation.speed.limit": 29.06})
        self.clock[0] += 91
        self.app._scenes_tick()
        self.assertIn("LIGHTS off", self.sent)

    def test_night_brighter_than_day_and_the_switch(self):
        def alpha(gt):
            self.sent.clear()
            probe_dashboard.state["data"] = {"game.time": gt}
            self.app._po_lights(10)
            return float(self.sent[-1].split()[3])
        self.assertGreater(alpha(23 * 60), alpha(12 * 60))
        self.app.settings.d["po_lights"] = False
        self.sent.clear()
        self.app._po_lights(10)
        self.assertEqual(self.sent, ["LIGHTS off"])
        self.app.settings.d.update(po_lights=True, po_lights_style="flash")
        self.app._po_lights(10)
        self.assertTrue(self.sent[-1].endswith(" 1"))


class FetchTests(unittest.TestCase):
    def test_recordings_come_from_the_vocalis_folder(self):
        import tempfile
        import time as _t
        from pathlib import Path
        with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as data:
            (Path(src) / "KNOCK_017_L0001.wav").write_bytes(b"RIFF....WAVE")
            a = App(scenes_audio_src=src)
            a.data_dir = data
            a._scene_fetch(["KNOCK_017_L0001", "KNOCK_017_L0002"])
            for _ in range(50):
                if (Path(data) / "knock_audio" / "KNOCK_017_L0001.wav").is_file():
                    break
                _t.sleep(0.02)
            self.assertTrue((Path(data) / "knock_audio" / "KNOCK_017_L0001.wav").is_file())
            self.assertFalse((Path(data) / "knock_audio" / "KNOCK_017_L0002.wav").exists())   # not recorded yet


if __name__ == "__main__":
    unittest.main()
