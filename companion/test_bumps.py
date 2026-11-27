"""0.56: jolt detector + road-event CB lines."""
import math
import unittest

from companion import bumps as b

HZ = 50
DT = 1 / HZ


def road(seconds, speed=20.0, hits=(), defl_hits=None, noise=0.6, gap_at=None):
    """Samples of a smooth road (small vibration) with jolts at ``hits`` (time, m/s2)."""
    out = []
    for i in range(int(seconds * HZ)):
        t = i * DT
        if gap_at is not None and gap_at <= t < gap_at + 1.0:
            continue
        a = -9.81 + noise * math.sin(t * 37.0)
        defl = [0.05, 0.05, 0.05, 0.05]
        for ht, amp in hits:
            if 0 <= t - ht < 0.06:
                a += amp
        for ht in (defl_hits if defl_hits is not None else [h for h, _ in hits]):
            if 0 <= t - ht < 0.04:
                defl = [0.05, 0.05 + 0.03 * ((t - ht) / 0.04), 0.05, 0.05]
        out.append((t, speed, a, defl))
    return out


def run(det, samples, wheels=True):
    return [h for t, s, a, d in samples if (h := det.feed(t, s, a, d if wheels else None))]


class DetectorTests(unittest.TestCase):
    def test_smooth_road_no_hits(self):
        self.assertEqual(run(b.BumpDetector(), road(60)), [])

    def test_a_jolt_is_one_hit_with_its_strength(self):
        hits = run(b.BumpDetector(), road(20, hits=[(5.0, 4.5), (12.0, 9.0)]))
        self.assertEqual([h.kind for h in hits], ["rough", "hard"])
        self.assertTrue(4.0 < hits[0].strength < 6.0)

    def test_debounce_five_seconds(self):
        hits = run(b.BumpDetector(), road(20, hits=[(5.0, 5.0), (6.0, 5.0), (11.5, 5.0)]))
        self.assertEqual(len(hits), 2)                                     # 6.0 is inside the 5 s

    def test_slow_or_parked_never(self):
        self.assertEqual(run(b.BumpDetector(), road(10, speed=3.0, hits=[(5.0, 8.0)])), [])

    def test_wheels_must_agree_when_known(self):
        samples = road(10, hits=[(5.0, 6.0)], defl_hits=[])                # the cab jolts, no wheel moves
        self.assertEqual(run(b.BumpDetector(), samples), [])
        self.assertEqual(len(run(b.BumpDetector(), samples, wheels=False)), 1)   # without wheel data: accel only

    def test_gap_resets_no_false_hit_after_pause(self):
        samples = road(10, gap_at=4.0)
        jump = [(t, s, a + (4.0 if t >= 5.0 else 0.0), d) for t, s, a, d in samples]   # level changes over a pause
        self.assertEqual(run(b.BumpDetector(), jump), [])


class EventTests(unittest.TestCase):
    def test_cb_lines_never_invent_a_marker_or_direction(self):
        self.assertEqual(b.cb_lines("minor", None, None), ["Two cars tangled up; right lane's blocked."])
        lines = b.cb_lines("minor", "eastbound", 187)
        self.assertIn("Fender bender eastbound, marker 187.", lines)
        self.assertIn("Eastbound, wreck on your side.", lines)
        for stem in b.EVENTS:
            for text in b.cb_lines(stem, "westbound", 12):
                self.assertNotIn("{", text)

    def test_reports_need_evidence(self):
        self.assertFalse(b.may_report("minor", set()))
        self.assertTrue(b.may_report("minor", {"standing_ai"}))
        self.assertFalse(b.may_report("rough", {"standing_ai"}))
        self.assertTrue(b.may_report("rough", {"jolt"}))

    def test_table_shape(self):
        for stem, (w, where, hours, blocks, reaction, lines) in b.EVENTS.items():
            self.assertGreaterEqual(w, 0)
            self.assertTrue(set(where) <= set("IURC"))
            self.assertEqual(len(lines), 3, stem)
            self.assertIn(stem, b.EVIDENCE)


if __name__ == "__main__":
    unittest.main()
