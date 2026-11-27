import csv
import io
import random
import tempfile
import unittest
import wave
from pathlib import Path

from companion.cb_library import Library, generic_ack


def _wav(path: Path, frames: int = 1600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(bytes([16, 0]) * frames)


def voiced(root, chars: str, lines: str, app: str = "", unvoiced=()) -> Path:
    """0.74.18 layout: <root>/cb_library/{characters_nas,lines_nas,lines_app}.csv + audio_nas/, the driver's lines in
    <root>/driver_voices/elevenlabs/cb. Every line gets a recording unless it is in ``unvoiced``."""
    lib = Path(root) / "cb_library"
    lib.mkdir(parents=True, exist_ok=True)
    (lib / "characters_nas.csv").write_text(chars, encoding="utf-8")
    (lib / "lines_nas.csv").write_text(lines, encoding="utf-8")
    if app:
        (lib / "lines_app.csv").write_text(app, encoding="utf-8")
    for text in (lines, app):
        for r in csv.DictReader(io.StringIO(text)):
            aid = (r.get("asset_id") or r.get("line_id") or "").split("~")[0]
            if aid and aid not in unvoiced:
                folder = Path(root) / "driver_voices" / "elevenlabs" / "cb" if r["character_id"] == "DRIVER" \
                    else lib / "audio_nas"
                _wav(folder / f"{aid}.wav")
    return lib

CHARS = """character_id,name,sex,age,origin,personality,pace,humor(0-3),swearing(0-3),favorite_topics,speech_notes,elevenlabs_voice_id
A,Ann,female,30,x,x,quick,1,1,x,x,
B,Bob,male,60,x,x,slow,1,1,x,x,
C,Cy,male,40,x,x,steady,1,1,x,x,
"""
LINES = """asset_id,character_id,semantic_event,kind,text,requires,provides,response_probability,when,mood
A_Q,A,question.road_ahead,question,How's it look up ahead?,road_conditions_requested,,1.0,moving,neutral
B_RAIN,B,road.ahead.rain,answer,Raining pretty good here.,road_conditions_requested,rain_present,1.0,rain|moving,calm
C_CLEAR,C,road.ahead.clear,answer,Wide open where I am.,road_conditions_requested,moving_fine,1.0,moving|fine,calm
B_TRAF,B,road.ahead.traffic,answer,Getting busy up there.,road_conditions_requested,heavy_traffic,1.0,moving,calm
A_ACK,A,ack,ack,Copy that. Thanks.,road_conditions_requested,,0,,neutral
C_NIGHT,C,social.night,statement,Quiet night out here.,,,0.2,night,calm
B_FOG,B,road.visibility.fog,statement,Fog's sitting low.,,,0.2,fog,calm
"""


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.lib = Library(voiced(self.td.name, CHARS, LINES))

    def tearDown(self):
        self.td.cleanup()

    def test_only_recorded_lines_and_no_old_cast(self):
        # 0.74.18 (the maintainer: the old lines out): a line without a recording is never heard, the old cast's files and
        # speakers are ignored
        d = Path(self.td.name)
        lib = voiced(d / "x", CHARS, LINES, unvoiced=("B_FOG",))
        (lib / "characters.csv").write_text("character_id,name\nOLD,Old\n", encoding="utf-8")
        (lib / "lines.csv").write_text(LINES.splitlines()[0] + "\nO1,OLD,statement,statement,Old one.,,,0,,calm\n",
                                       encoding="utf-8")
        _wav(lib / "audio_local" / "O1.wav")
        (lib / "lines_app.csv").write_text(LINES.splitlines()[0] + "\nAPP_CUT_01,OLD,react.cutoff,cutoff,x,,cut_off,0.1,,angry\n",
                                           encoding="utf-8")
        got = Library(lib)
        ids = {ln.asset_id for ln in got.lines}
        self.assertNotIn("B_FOG", ids)
        self.assertFalse(ids & {"O1", "APP_CUT_01"})
        self.assertNotIn("OLD", got.characters)
        self.assertTrue(all("audio_nas" in ln.file for ln in got.lines))

    def test_load_fixes_and_files(self):
        lib = self.lib
        self.assertEqual((len(lib.characters), len(lib)), (3, 7))
        q = next(l for l in lib.lines if l.asset_id == "A_Q")
        self.assertEqual((q.requires, q.provides), ([], ["road_conditions_requested"]))   # question fixed
        clear = next(l for l in lib.lines if l.asset_id == "C_CLEAR")
        self.assertNotIn("fine", clear.when)                                             # not the ticket event
        self.assertTrue(clear.file.endswith("C_CLEAR.wav"))

    def test_the_sky_rules_the_cb_too(self):
        # 0.74.20 (the maintainer: "sun overhead" in a dense fog - "the CB too must keep that rule")
        head = LINES.splitlines()[0]
        with tempfile.TemporaryDirectory() as td:
            lib = Library(voiced(td, CHARS, head + chr(10) + chr(10).join([
                "S1,A,statement.sky,statement,Sun's out and the road is dry.,,said,0.1,,calm",
                "F1,B,statement.fog,statement,Can't see a thing in this soup.,,said,0.1,fog,calm",
                "N1,C,statement.road,statement,Steady going out here.,,said,0.1,,calm"]) + chr(10)))
            rng = random.Random(1)
            def heard(tags):
                return {l.asset_id for _ in range(200) for l in lib.compose(tags, rng) if not lib.recent.clear()}
            self.assertEqual(heard({"moving", "fog", "wx_known"}) & {"S1"}, set())          # no sun in the fog
            self.assertIn("F1", heard({"moving", "fog", "wx_known"}))
            clear = heard({"moving", "wx_known"})
            self.assertIn("S1", clear)
            self.assertNotIn("F1", clear)                                                   # no fog under a clear sky

    def test_generic_acks(self):
        for t in ("Copy that.", "Ten-four, I'll watch for it.", "Appreciate the heads-up.", "Copy. Thanks for the update."):
            self.assertTrue(generic_ack(t), t)
        for t in ("Copy, tarp check soon.", "Cooler's set; I'll settle in.", "Copy that, coffee."):
            self.assertFalse(generic_ack(t), t)

    def test_compose_fits_the_moment(self):
        rng = random.Random(1)
        for _ in range(200):
            conv = self.lib.compose({"day", "moving"}, rng)
            ids = [l.asset_id for l in conv]
            self.assertNotIn("B_RAIN", ids)                    # no rain report when it is dry
            self.assertNotIn("C_NIGHT", ids)
            if len(conv) > 1:
                self.assertEqual(ids[0], "A_Q")
                self.assertNotEqual(conv[1].cid, "A")          # nobody answers their own question
            if "A_ACK" in ids:
                self.assertEqual(ids[-1], "A_ACK")
        for _ in range(200):                                  # raining: never "wide open", never fog
            ids = [l.asset_id for l in self.lib.compose({"day", "moving", "rain"}, rng)]
            self.assertNotIn("C_CLEAR", ids)
            self.assertNotIn("B_FOG", ids)

    def test_sometimes_nobody_answers(self):
        rng = random.Random(4)
        alone = sum(1 for _ in range(300) if [l.asset_id for l in self.lib.compose({"moving"}, rng)] == ["A_Q"])
        self.assertGreater(alone, 10)


class DriverOnCBTests(unittest.TestCase):
    def test_driver_lines_are_unfiltered_in_his_voice(self):
        from companion.cb_radio import CBRadio, render
        with tempfile.TemporaryDirectory() as td:
            head = LINES.splitlines()[0] + "\n"
            lib = Library(voiced(td, CHARS, head +
                                 "B_TRAF,B,road.ahead.traffic,answer,Getting busy up there.,road_conditions_requested,heavy_traffic,0,,calm\n",
                                 app=head + "D_Q,DRIVER,question.road_ahead,question,Anybody know what's up ahead?,,road_conditions_requested,1.0,,neutral\n"))
            self.assertIn("DRIVER", lib.characters)
            cb = CBRadio(rng=random.Random(1))
            cb.library = lib
            p = cb.pick({"moving"}, 0)
            self.assertEqual((p.turns[0].handle, p.turns[0].radio), ("You", False))
            self.assertIn("elevenlabs", p.turns[0].file)
            if len(p.turns) > 1:
                self.assertTrue(p.turns[1].radio)
            p.turns = p.turns[:1]                             # the driver's own line (a file, no Windows voice)
            clips = render(p, random.Random(1))
            self.assertTrue(clips and clips[0][:4] == b"RIFF")


class ReportTests(unittest.TestCase):
    def test_driver_report_with_heading_and_thanks(self):
        with tempfile.TemporaryDirectory() as td:
            head = LINES.splitlines()[0]
            lib = Library(voiced(td, CHARS, LINES + "K1,B,ack.report,ack,Appreciate it.,driver_report,,0,,grateful\n",
                                 app=head + "\n" + "\n".join([
                "R1,DRIVER,report.police,report,Police got somebody pulled over.,,driver_report|police_reported,1.0,,alert",
                'R2,DRIVER,report.police,report,"Heads up eastbound, police on the shoulder.",,driver_report|police_reported,1.0,eastbound,alert'])
                + "\n"))
            rng = random.Random(3)
            seen = set()
            for _ in range(60):
                conv = lib.compose_report("police", {"moving", "westbound"}, rng)
                self.assertEqual(conv[0].cid, "DRIVER")
                self.assertNotEqual(conv[0].asset_id, "R2")          # never "eastbound" while heading west
                seen.add(tuple(l.asset_id for l in conv))
            self.assertIn(("R1", "K1"), seen)                         # somebody thanks you
            got = {lib.compose_report("police", {"moving", "eastbound"}, rng)[0].asset_id for _ in range(60)}
            self.assertEqual(got, {"R1", "R2"})
            self.assertEqual(lib.compose_report("accident", {"moving"}, rng), [])
            self.assertNotIn("R1", [l.asset_id for _ in range(100) for l in lib.compose({"moving"}, rng)])   # never random

    def test_without_report_acks_the_cast_thanks_with_its_short_acks(self):
        with tempfile.TemporaryDirectory() as td:
            head = LINES.splitlines()[0]
            lib = Library(voiced(td, CHARS, head + "\n" + "\n".join([
                "G1,B,ack.road,ack,Copy that. Much obliged.,answered,,0,,calm",
                'G2,C,ack.food,ack,"Copy, cooler is secure.",answered,,0,,calm']) + "\n",
                app=head + "\nR1,DRIVER,report.police,report,Police up here.,,driver_report|police_reported,1.0,,alert\n"))
            rng = random.Random(2)
            acks = {l.asset_id for _ in range(80) for l in lib.compose_report("police", {"moving"}, rng)[1:]}
            self.assertEqual(acks, {"G1"})                           # never "cooler is secure" after a report


if __name__ == "__main__":
    unittest.main()
