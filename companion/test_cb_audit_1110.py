"""2026-11-10 (the maintainer: "vreau sa verifici fiecare personaj din CB, ce si in ce circumstante spune. am auzit de foarte multe
ori numere random / am fost certat chiar daca nu am gresit cu nimic"): the CB audit's regressions.

A. the in-cab device voices of the NAS cast (tachograph, navigator, dispatch) and the player's own driver are never
   CB voices; a number read out never opens a CB talk.
B. road rage: a keyboard tap or a curve is not a lane change; the braking must follow a real lane change; no blame when
   you slow yourself or sit in a jam; pauses and chances drawn from ranges; high beams only at night on busy roads;
   the CB stays busy until the playback ends; every turn and every rage fire is logged.
"""
import csv
import json
import math
import os
import random
import tempfile
import time
import unittest
import wave
from pathlib import Path

from companion import cb_nas, cutoff
from companion.cb_library import Library, number_only, on_cb
from companion.cutoff import RoadRage, lane_change, reaction_chance


def _wav(path: Path, seconds: float = 0.1) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes(b"\x10\x00" * int(16000 * seconds))


# -- A: the NAS cast -----------------------------------------------------------------------------------------------
NAS_CHARS = [
    {"id": "CHAR_001", "name": "Ann Lee", "handle": "Dusty", "gender": "f", "age": 40, "archetype": "normal",
     "presence": {"mountain": 0.7}},
    {"id": "CHAR_002", "name": "Bob Ray", "handle": "Hammer", "gender": "m", "age": 50, "archetype": "talker",
     "presence": {"mountain": 0.7}},
    {"id": "CHAR_252", "name": "Dispatch", "handle": "Switch", "gender": "f", "age": 67, "archetype": "professional",
     "presence": {"mountain": 0.7}, "role": "dispatch"},
    {"id": "CHAR_253", "name": "Tachograph", "handle": "Switch", "gender": "m", "age": 38, "archetype": "device",
     "presence": {"mountain": 0.7}, "role": "tachograph"},
    {"id": "CHAR_254", "name": "Navigator", "handle": "Switch", "gender": "f", "age": 32, "archetype": "device",
     "presence": {"mountain": 0.7}, "role": "tachograph"},
    {"id": "BASE_DRV_101", "name": "Driver (male)", "gender": "m", "age": 45, "handle": "", "archetype": "driver"},
    {"id": "CHAR_300", "name": "Off Air", "handle": "Quiet", "gender": "m", "age": 30, "archetype": "normal",
     "cb": False},
]
DEVICES = {"CHAR_252", "CHAR_253", "CHAR_254", "BASE_DRV_101", "CHAR_300"}
NAS_LINES = {
    "CHAR_001": ["Anybody got a read on the pass?", "Quiet night on the old highway.", "Coffee's gone cold again."],
    "CHAR_002": ["Wind's picking up out here, hold on to it.", "Who's running the hill tonight?"],
    "CHAR_252": ["Let me get your location and equipment details first."],
    "CHAR_253": ["seven hours, fifty minutes.", "Remaining this week:", "Slow down, you're speeding."],
    "CHAR_254": ["Speed limit: seventy.", "Over the limit by", "In ten minutes, you must stop driving."],
    "BASE_DRV_101": ["Wreck up here, take it easy."],
    "CHAR_300": ["Nobody hears this one."],
}


def nas_source(root: Path) -> Path:
    src = root / "nas"
    (src / "inbox" / "lines").mkdir(parents=True)
    with open(src / "inbox" / "characters.jsonl", "w", encoding="utf-8") as f:
        for c in NAS_CHARS:
            f.write(json.dumps(c) + "\n")
    old = time.time() - 3600                        # recorded an hour ago (not "still being written")
    for cid, texts in NAS_LINES.items():
        with open(src / "inbox" / "lines" / f"{cid}.jsonl", "w", encoding="utf-8") as f:
            for i, text in enumerate(texts):
                lid = f"{cid}_L{i}"
                f.write(json.dumps({"id": lid, "char": cid, "kind": "starter", "intent": "inform", "topic": "road",
                                    "text": text}) + "\n")
                _wav(src / "out" / "raw" / f"{lid}.wav")
                os.utime(src / "out" / "raw" / f"{lid}.wav", (old, old))
    return src


class DeviceCastTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.root = Path(self.td.name)

    def tearDown(self):
        self.td.cleanup()

    def test_sync_leaves_the_device_voices_out(self):
        lib = self.root / "data" / "cb_library"
        res = cb_nas.sync(nas_source(self.root), lib)
        with open(lib / "characters_nas.csv", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual({r["character_id"] for r in rows}, {"CHAR_001", "CHAR_002"})
        self.assertEqual({r["archetype"] for r in rows}, {"normal", "talker"})        # carried into the CSV
        with open(lib / "lines_nas.csv", encoding="utf-8") as f:
            self.assertFalse({r["character_id"] for r in csv.DictReader(f)} & DEVICES)
        self.assertNotIn("Switch", res["characters"])
        self.assertFalse(any(p.name.startswith(("CHAR_25", "BASE_DRV")) for p in (lib / "audio_nas").iterdir()))

    def test_sync_version_bumped_so_every_pc_resyncs(self):
        # a library synced by the old version (signature with version 2) must be rebuilt at the next start
        self.assertGreaterEqual(cb_nas.SYNC_VERSION, 3)
        src, lib = nas_source(self.root), self.root / "data" / "cb_library"
        cb_nas.sync(src, lib)
        state = json.loads((lib / "nas_sync.json").read_text(encoding="utf-8"))
        state["sig"] = state["sig"].replace(f"[{cb_nas.SYNC_VERSION},", "[2,", 1)
        (lib / "nas_sync.json").write_text(json.dumps(state), encoding="utf-8")
        self.assertFalse(cb_nas.sync(src, lib).get("unchanged"))

    def test_no_device_line_and_no_number_opens_a_talk(self):
        lib = Library(self.root / "data" / "cb_library") if cb_nas.sync(nas_source(self.root),
                                                                        self.root / "data" / "cb_library") else None
        self.assertEqual(set(lib.characters), {"CHAR_001", "CHAR_002"})
        rng = random.Random(7)
        lib.region = "rockies"
        for _ in range(300):
            said = lib.compose({"night", "moving", "rockies"}, rng)
            for ln in said:
                self.assertNotIn(ln.cid, DEVICES)
            if said:
                self.assertFalse(number_only(said[0].text), said[0].text)

    def test_already_synced_library_without_archetype_drops_the_devices(self):
        # a PC that synced before 2026-11-10 (no archetype column) and cannot reach the NAS: the load guard
        lib = self.root / "old" / "cb_library"
        lib.mkdir(parents=True)
        (lib / "characters_nas.csv").write_text(
            "character_id,name,sex,age,pace,voice_description,region,full_name,presence\n"
            "CHAR_001,Dusty,female,40,steady,,any,Ann Lee,mountain:0.7\n"
            "CHAR_253,Switch,male,38,steady,,any,Tachograph,mountain:0.7\n"
            "CHAR_254,Switch,female,32,steady,,any,Navigator,mountain:0.7\n"
            "CHAR_252,Switch,female,67,steady,,any,Dispatch,mountain:0.7\n", encoding="utf-8")
        (lib / "lines_nas.csv").write_text(
            "asset_id,character_id,semantic_event,kind,text,requires,provides,response_probability,when,mood,nsfw\n"
            "A1,CHAR_001,statement.road,statement,Quiet night on the old highway.,,t.road|said,0.2,,,0\n"
            "T1,CHAR_253,statement.road,statement,\"seven hours, fifty minutes.\",,t.road|said,0.2,,,0\n"
            "N1,CHAR_254,statement.road,statement,\"Slow down, you're speeding.\",,t.road|said,0.2,,,0\n"
            "D1,CHAR_252,statement.road,statement,Let me get your location.,,t.road|said,0.2,,,0\n", encoding="utf-8")
        for aid in ("A1", "T1", "N1", "D1"):
            _wav(lib / "audio_nas" / f"{aid}.wav")
        got = Library(lib)
        self.assertEqual(set(got.characters), {"CHAR_001"})
        self.assertEqual([ln.asset_id for ln in got.lines], ["A1"])

    def test_number_only_lines_never_open(self):
        lib = self.root / "n" / "cb_library"
        lib.mkdir(parents=True)
        (lib / "characters_nas.csv").write_text("character_id,name,archetype\nC1,Dusty,normal\n", encoding="utf-8")
        (lib / "lines_nas.csv").write_text(
            "asset_id,character_id,semantic_event,kind,text,requires,provides,response_probability,when,mood\n"
            "X1,C1,statement.road,statement,\"seven hours, fifty minutes.\",,said,0,,\n"
            "X2,C1,statement.road,statement,Speed limit: forty-five.,,said,0,,\n"
            "X3,C1,statement.road,statement,Remaining this week:,,said,0,,\n"
            "X4,C1,statement.road,statement,Long haul tonight.,,said,0,,\n", encoding="utf-8")
        for aid in ("X1", "X2", "X3", "X4"):
            _wav(lib / "audio_nas" / f"{aid}.wav")
        got, rng = Library(lib), random.Random(3)
        firsts = {got.compose({"moving"}, rng)[0].asset_id for _ in range(50)}
        self.assertEqual(firsts, {"X4"})

    def test_number_only_and_on_cb(self):
        for t in ("seven hours, fifty minutes.", "Speed limit: forty-five.", "seventy-five hours.", "75", "Left over two weeks:"):
            self.assertTrue(number_only(t), t)
        for t in ("Ten-four.", "10-4, good buddy.", "Breaker one-nine.", "Two trucks at the scale.", "Slow down, folks.",
                  "Quiet night on the old highway."):
            self.assertFalse(number_only(t), t)
        self.assertFalse(on_cb({"archetype": "device"}))
        self.assertFalse(on_cb({"archetype": "Professional"}))
        self.assertFalse(on_cb({"archetype": "driver"}))
        self.assertFalse(on_cb({"archetype": "normal", "cb": False}))
        self.assertFalse(on_cb({"full_name": "Tachograph"}))                 # old CSV, no archetype column
        self.assertTrue(on_cb({"archetype": "normal", "full_name": "Ann Lee"}))
        self.assertTrue(on_cb({"full_name": "Ann Lee"}))


# -- B: road rage --------------------------------------------------------------------------------------------------
V = 25.0          # m/s, ~56 mph


def drive(rage, t0, seconds, lateral=lambda t: 0.0, heading_rate=0.0, tags=frozenset({"moving", "day"}), dt=1.0,
          extra=None, x0=0.0):
    """Feed the detector one sample per ``dt`` along +x (sideways = z); returns the kinds it fired and the last x.
    ``lateral(t)`` is the sideways offset (m) at t s into this stretch, ``heading_rate`` deg/s turns one way (a curve).
    ``extra(t)`` -> extra telemetry at that time (brakes, pedals ...)."""
    fired, x = [], x0
    n = int(round(seconds / dt))
    for i in range(n + 1):
        t = i * dt
        if heading_rate:                                  # a curve: radius V / rate, turning one way all along
            ang, radius = math.radians(heading_rate * t), V / math.radians(heading_rate)
            x, z = x0 + radius * math.sin(ang), radius * (1 - math.cos(ang))
            head = heading_rate * t
        else:
            x = x0 + V * t
            z = lateral(t)
            slope = (lateral(t + 0.05) - lateral(t - 0.05)) / (0.1 * V)
            head = math.degrees(math.atan(slope))
        d = {"truck.speed": V, "truck.world.placement": [x, 0.0, z], "truck.heading": head / 360.0,
             "truck.input.steering": 0.0, "truck.input.brake": 0.0, "truck.cruise": V}
        if extra:
            d.update(extra(t) or {})
        k = rage.tick(t0 + t, d, set(tags))
        if k:
            fired.append(k)
    return fired, x


def smooth_lane(start, length, width=3.5):
    def f(t):
        u = min(1.0, max(0.0, (t - start) / length))
        return width * (3 * u * u - 2 * u * u * u)
    return f


class Brakes:
    """world.hard_brakes counting up at the given times (s into the stretch)."""

    def __init__(self, at, **more):
        self.at, self.more = list(at), more

    def __call__(self, t):
        d = {"world.hard_brakes": sum(1 for a in self.at if a <= t + 1e-9)}
        for k, v in self.more.items():
            d.update(v(t) if callable(v) else {})
        return d


class LaneChangeTests(unittest.TestCase):
    def test_s_shape_is_a_lane_change_curve_is_not(self):
        track = [(t, V * t, smooth_lane(2, 5)(t), None) for t in range(0, 9)]
        got = lane_change(track)
        self.assertIsNotNone(got)
        self.assertTrue(got["counted"])
        self.assertAlmostEqual(got["offset"], 3.5, delta=0.3)
        r = 1500.0                                                           # a long highway curve
        curve = [(t, r * math.sin(V * t / r), r * (1 - math.cos(V * t / r)), None) for t in range(0, 12)]
        self.assertTrue(all(lane_change(curve[:k]) is None for k in range(3, 13)))
        drift = [(t, V * t, 0.45 * t, None) for t in range(0, 10)]           # a straight sideways drift: no S
        self.assertTrue(all(lane_change(drift[:k]) is None for k in range(3, 11)))

    def test_too_small_or_too_big_is_not_counted(self):
        small = [(t, V * t, smooth_lane(2, 5, 1.0)(t), None) for t in range(0, 9)]
        self.assertIsNone(lane_change(small))
        two = [(t, V * t, smooth_lane(1, 6, 5.5)(t), None) for t in range(0, 9)]
        got = lane_change(two)
        self.assertTrue(got is None or not got["counted"])


class RoadRageTests(unittest.TestCase):
    def test_keyboard_taps_and_a_hard_brake_are_not_a_cut_off(self):
        # his session: keyboard steering (+-1 on every lane-keeping tap) and AI braking around him - 4 false cut-offs
        rage = RoadRage(random.Random(1))

        def taps(t):
            return {"truck.input.steering": 1.0 if int(t) % 2 else -1.0, "world.hard_brakes": int(t // 7)}
        fired, _ = drive(rage, 0, 60, lateral=lambda t: 0.15 * math.sin(t), extra=taps)
        self.assertEqual(fired, [])

    def test_a_curve_and_a_hard_brake_are_not_a_cut_off(self):
        rage = RoadRage(random.Random(1))
        fired, _ = drive(rage, 0, 30, heading_rate=0.9, extra=Brakes([10, 14, 20]))
        self.assertEqual(fired, [])

    def test_real_lane_change_then_their_braking(self):
        rage = RoadRage(random.Random(1))
        fired, _ = drive(rage, 0, 16, lateral=smooth_lane(2, 5), extra=Brakes([10]))
        self.assertEqual(fired, ["cutoff"])
        ev = rage.evidence
        self.assertAlmostEqual(ev["offset_m"], 3.5, delta=0.3)
        self.assertTrue(0.5 <= ev["brake_after_s"] <= 4.0)
        self.assertFalse(ev["blinker"])

    def test_braking_too_early_or_too_late_is_not_yours(self):
        for brake_at in (5, 20):                                             # during the lane change / 10 s later
            rage = RoadRage(random.Random(1))
            fired, _ = drive(rage, 0, 25, lateral=smooth_lane(2, 5), extra=Brakes([brake_at]))
            self.assertEqual(fired, [], brake_at)

    def test_no_blame_when_you_slow_yourself_or_in_a_jam(self):
        cases = {
            "pedal": lambda t: {"truck.input.brake": 0.6} if 8 <= t <= 9 else {},
            "cruise": lambda t: {"truck.cruise": V - 5} if t >= 8 else {},
        }
        for name, own in cases.items():
            rage = RoadRage(random.Random(1))
            fired, _ = drive(rage, 0, 16, lateral=smooth_lane(2, 5), extra=Brakes([10], own=own))
            self.assertEqual(fired, [], name)
            self.assertTrue(any("slowed down yourself" in n for n in rage.notes), name)
        rage = RoadRage(random.Random(1))
        fired, _ = drive(rage, 0, 16, lateral=smooth_lane(2, 5), extra=Brakes([10]), tags={"moving", "jam"})
        self.assertEqual(fired, [])
        # your own deceleration (> 1.5 m/s2) without the pedal: engine brake / retarder
        rage = RoadRage(random.Random(1))
        speeds = {9: V - 3.0}

        def decel(t):
            return {"truck.speed": speeds.get(int(t), V)}
        fired, _ = drive(rage, 0, 16, lateral=smooth_lane(2, 5), extra=Brakes([10], own=decel))
        self.assertEqual(fired, [])

    def test_blinker_is_remembered(self):
        rage = RoadRage(random.Random(1))
        fired, _ = drive(rage, 0, 16, lateral=smooth_lane(2, 5),
                         extra=Brakes([10], own=lambda t: {"truck.lights.left": 1 <= t <= 4}))
        self.assertEqual(fired, ["cutoff"])
        self.assertTrue(rage.signaled)

    def test_cooldown_is_drawn_from_a_range(self):
        pauses = {RoadRage(random.Random(s)).cooldown for s in range(30)}
        self.assertTrue(all(360 <= p <= 1200 for p in pauses))
        self.assertGreater(len(pauses), 20)                                  # not one fixed number
        rage = RoadRage(random.Random(1))
        fired, x = drive(rage, 0, 16, lateral=smooth_lane(2, 5), extra=Brakes([10]))
        self.assertEqual(fired, ["cutoff"])
        first_pause = rage.cooldown
        self.assertTrue(360 <= first_pause <= 1200)
        # a second real cut-off 1 minute later: in the pause, nobody says anything
        fired, _ = drive(rage, 60, 16, lateral=lambda t: 3.5 + smooth_lane(2, 5)(t), extra=Brakes([0, 10]), x0=x)
        self.assertEqual(fired, [])

    def test_reaction_chance_drawn_from_a_range(self):
        rng = random.Random(4)
        got = [reaction_chance(45, rng) for _ in range(200)]
        self.assertTrue(all(15 <= p <= 45 for p in got))
        self.assertGreater(max(got) - min(got), 20)
        self.assertTrue(all(7.5 <= reaction_chance(45, rng, True) <= 22.5 for _ in range(100)))
        self.assertEqual(reaction_chance(0, rng), 0.0)

    def test_high_beams_only_at_night_on_a_busy_road_for_a_while(self):
        def beams(cars):
            return lambda t: {"truck.lights.high": True, "world.vehicles": cars}
        rage = RoadRage(random.Random(2))
        self.assertEqual(drive(rage, 0, 400, extra=beams(20), tags={"evening", "moving"})[0], [])   # evening: no
        rage = RoadRage(random.Random(2))
        self.assertEqual(drive(rage, 0, 400, extra=beams(7), tags={"night", "moving"})[0], [])      # 7 cars: no
        rage = RoadRage(random.Random(2))
        on_after = rage.beam_after
        self.assertTrue(60 <= on_after <= 180)
        times = []
        for t in range(0, 400):
            d = {"truck.speed": V, "truck.lights.high": True, "world.vehicles": 20}
            if rage.tick(float(t), d, {"night", "moving"}):
                times.append(t)
        self.assertEqual(len(times), 1)                                      # then the pause between drivers
        self.assertGreaterEqual(times[0], 60)


# -- the app side: busy until the playback ends, the audit trail ------------------------------------------------------
class PlaybackTests(unittest.TestCase):
    def _app(self):
        from companion.actions_cb import CbActionsMixin

        class Settings(dict):
            def set(self, k, v):
                self[k] = v

        class Ann:
            def __init__(self):
                self.played = []

            def play_raw(self, clips):
                self.played.append(clips)

        class App(CbActionsMixin):
            def __init__(self):
                self.settings, self.announcer, self.cb_lines, self.logs = Settings(), Ann(), [], []
                self.cb_busy = False

            def _run(self, work, done):
                done(work(), None)

            def _log(self, msg):
                self.logs.append(msg)

            def t(self, key, **kw):
                return key
        return App()

    def test_busy_until_the_playback_ends(self):
        from companion.actions_cb import clips_seconds
        from companion.cb_radio import Pick, Turn
        app = self._app()
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "LINE_7.wav"
            _wav(f, 2.0)
            pick = Pick("road", [Turn("Dusty", "Long haul tonight.", 1.5, "strong", str(f))])
            app._cb_play(pick)
        self.assertEqual(len(app.announcer.played), 1)
        length = clips_seconds(app.announcer.played[0])
        self.assertGreaterEqual(length, 3.0)                                 # the voice + the pause before it
        now = time.monotonic()
        app._cb_release(now)
        self.assertTrue(app.cb_busy)                                         # still on the air
        app._cb_release(now + length + 2.0)
        self.assertFalse(app.cb_busy)
        self.assertTrue(any("CB turn" in m and "Dusty" in m and "LINE_7" in m and "Long haul tonight." in m
                            for m in app.logs), app.logs)

    def test_rage_fire_is_logged_with_its_evidence(self):
        app = self._app()
        app.settings.update(cb_cutoff=True, cb_cutoff_chance=100)
        app.rage = RoadRage(random.Random(1))
        app._rage_play = lambda kind, d, tags: True
        lat = smooth_lane(2, 5)
        for i in range(17):
            d = {"truck.speed": V, "truck.world.placement": [V * i, 0.0, lat(i)], "truck.heading": None,
                 "world.hard_brakes": 1 if i >= 10 else 0}
            app._cutoff_check(float(i), d, {"moving"}, True)
        line = next(m for m in app.logs if m.startswith("CB: cutoff"))      # fired, or "nobody said anything"
        self.assertIn("chance", line)
        for word in ("offset_m", "lane_s", "brake_after_s", "speed", "blinker"):
            self.assertIn(word, line)


class SettingsTests(unittest.TestCase):
    def test_old_fixed_chances_move_to_the_range_once(self):
        from companion.migrations import startup_migrations

        class S(dict):
            def set(self, k, v):
                self[k] = v
        for old, new in ((85, 45), (70, 30), (50, 15), (60, 60)):
            s = S(cb_cutoff_chance=old)
            startup_migrations(s)
            self.assertEqual(s["cb_cutoff_chance"], new)
            s["cb_cutoff_chance"] = 85                                       # set again by the player: stays
            startup_migrations(s)
            self.assertEqual(s["cb_cutoff_chance"], 85)

    def test_presets_are_ranges_tops(self):
        from companion.presets import PAGES
        tops = [PAGES["st_cb"][p]["s.cb_cutoff_chance"] for p in ("easy", "medium", "real")]
        self.assertEqual(tops, [15, 30, 45])
        self.assertNotIn("evening", cutoff.DARK)


if __name__ == "__main__":
    unittest.main()
