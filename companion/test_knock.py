"""0.56: knock on the window ( cast) and the illegal-parking decision."""
import random
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from companion import knock as k

CAST = k.load_cast()


class CastTests(unittest.TestCase):
    def test_the_delivery_is_complete_and_clean(self):
        chars, lines = CAST
        self.assertEqual(len(chars), 16)
        self.assertEqual(len(lines), 192)
        self.assertEqual(len({ln["id"] for ln in lines}), 192)
        texts = [" ".join(ln["text"].lower().split()) for ln in lines]
        self.assertEqual(len(texts), len(set(texts)))                       # no line said twice
        for cid in chars:
            starts = [" ".join(ln["text"].lower().split()[:3]) for ln in lines if ln["char"] == cid]
            self.assertEqual(len(starts), len(set(starts)), cid)            # no repeated opening per speaker
        for ln in lines:
            self.assertLessEqual(len(ln["text"].split()), 20)
        nonpolice = {cid for cid, c in chars.items() if c["role"] not in k.POLICE}
        self.assertFalse([ln for ln in lines if ln["char"] in nonpolice and ln["reason"] == "ticket"])

    def test_every_place_has_speakers_with_fitting_lines(self):
        chars, lines = CAST
        for place, roles in k.WHO.items():
            ok = [r for r in roles if any(c["role"] == r for c in chars.values())]
            self.assertTrue(ok, place)
            have = {ln["reason"] for ln in lines if chars[ln["char"]]["role"] in ok}
            self.assertTrue(have & set(k.REASONS[place]), place)


class PlaceTests(unittest.TestCase):
    def test_where(self):
        self.assertEqual(k.place_of(90, spot_kind="truck_stop"), "legal")
        self.assertEqual(k.place_of(400, at_job_company=True), "company_lot")
        self.assertEqual(k.place_of(None, at_job_company=True, dock_closed=True), "closed_dock")
        self.assertEqual(k.place_of(900, on_road=True), "road")
        self.assertEqual(k.place_of(None), "off_road")


class SceneTests(unittest.TestCase):
    def knocker(self, seed=1, **cfg):
        return k.Knocker(k.KnockConfig(**cfg), CAST, random.Random(seed))

    def test_legal_spot_nobody_comes_road_often(self):
        kn = self.knocker()
        self.assertIsNone(kn.maybe("legal"))
        came = sum(kn.maybe("road") is not None for _ in range(2000)) / 20
        self.assertAlmostEqual(came, 60, delta=4)
        came = sum(kn.maybe("company_lot") is not None for _ in range(2000)) / 20
        self.assertAlmostEqual(came, 10, delta=2.5)
        self.assertIsNone(self.knocker(enabled=False).maybe("road"))

    def test_who_comes_fits_the_place_and_only_police_fine(self):
        kn = self.knocker(2)
        roles, fines = Counter(), []
        for _ in range(1500):
            s = kn.scene("road")
            roles[s.role] += 1
            if s.fine_dollars:
                fines.append(s.fine_dollars)
                self.assertIn(s.role, k.POLICE)
            self.assertTrue(s.lines)
        self.assertTrue(set(roles) <= set(k.WHO["road"]))
        self.assertTrue(fines and all(100 <= f <= 300 for f in fines))
        lot = {kn.scene("company_lot").role for _ in range(300)}
        self.assertTrue(lot <= {"guard", "night_guard", "police"})
        self.assertFalse(any(kn.scene("truck_stop").fine_dollars for _ in range(300)))

    def test_lines_fit_the_reason_and_lights_only_at_night_with_lights_on(self):
        kn = self.knocker(3)
        for _ in range(400):
            s = kn.scene("closed_dock")
            reasons = {ln["reason"] for ln in s.lines}
            self.assertTrue(reasons <= {"closed_dock", "early_arrival", "move_on", "welfare_check"}, reasons)
            s = kn.scene("road", night=False)
            self.assertNotIn("lights_off", {ln["reason"] for ln in s.lines})

    def test_variety_no_line_again_soon(self):
        kn = self.knocker(4)
        heard = []
        for _ in range(12):
            heard += [ln["id"] for ln in kn.scene("truck_stop").lines]
        last = heard[-10:]
        self.assertEqual(len(last), len(set(last)))

    def test_stand_limit_is_drawn_from_the_range(self):
        kn = self.knocker(5)
        lim = {kn.stand_limit() for _ in range(300)}
        self.assertTrue(min(lim) >= 20 and max(lim) <= 45 and len(lim) > 10)

    def test_audio_lookup(self):
        d = Path(tempfile.mkdtemp())
        (d / "KNOCK_001_L0001.wav").write_bytes(b"RIFF")
        self.assertEqual(k.audio_for("KNOCK_001_L0001", [d / "missing", d]), d / "KNOCK_001_L0001.wav")
        self.assertIsNone(k.audio_for("KNOCK_001_L0002", [d]))


if __name__ == "__main__":
    unittest.main()
