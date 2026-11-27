"""0.79.1 (the maintainer, TL-QQX8): the view on foot swayed like on an elastic, growing - the walk step re-measured the free
camera's origin from a free position the drawn frames had just written and a world position from the last drawn frame.
Core 0.9.63 holds the origin while walking (taken again only after a real move of more than 20 m, or a new walk)."""
import re
import unittest
from pathlib import Path
from companion.core_src import core_source   # 2026-11-10: the core with its cut-out blocks

SRC = core_source()


class HeldOriginTests(unittest.TestCase):
    def test_the_walk_step_uses_the_held_origin(self):
        self.assertIn("if (!walk_offset(&woff)) woff = {0, 0, 0};", SRC)
        self.assertNotIn("if (!free_cam_offset(&woff)) woff = {0, 0, 0};", SRC)

    def test_the_origin_is_taken_again_only_on_a_real_move_or_a_new_walk(self):
        body = SRC[SRC.index("bool walk_offset(walk::V3* off) {"):]
        body = body[:body.index("\n}\n")]
        self.assertEqual(len(re.findall(r"> 20\.0", body)), 3)
        self.assertIn('"origin moved: offset ("', body)
        frame = SRC[SRC.index("void walk_frame() {"):]
        frame = frame[:frame.index("g_walk_world_changed")]
        self.assertIn("g_woff_have = false;", frame)

    def test_the_drawn_frames_still_place_the_eye(self):
        self.assertIn("out->OnUpdate = OnUpdateFrame;", SRC)
        self.assertRegex(SRC, r'api->Info_SetVersion\(h, "0\.9\.(6[3-9]|[7-9]\d)"\);')   # 0.9.63 or later


class DockFacilityTests(unittest.TestCase):
    """the maintainer, TL-QQX8: "a big time skip for no reason" - 8 h 52 min "loading at a port" for a waste paper quick job
    from Portland: "port" was found inside the city's name."""

    def test_a_city_never_makes_the_facility(self):
        from companion import waits as w
        for city in ("Portland", "Sandpoint", "Logan", "Haywood"):       # inside a word: never ("Port Angeles" =
            # the word "port" - which is why the callers pass no city at all, checked below)
            self.assertEqual(w.facility_of(city), "manufacturing", city)
        self.assertNotIn('d.get("job.from")', (Path(__file__).parent / "waits_ui.py").read_text(encoding="utf-8")
                         .split("def _wait_start")[1].split("def waits_no_loads")[0])
        self.assertNotIn('facility_of(d.get("job.to")', (Path(__file__).parent / "knock_ui.py").read_text(encoding="utf-8"))

    def test_words_still_match_as_words(self):
        from companion import waits as w
        cases = {"waste_paper": "retail_dc", "port_oak": "port", "container": "port", "logs": "lumber",
                 "diesel": "fuel_terminal", "chemicals": "chemical", "fertilizer": "chemical", "frozen_food": "grocery_dc",
                 "ice_cream": "grocery_dc", "steel_beams": "construction", "hazardous_waste": "chemical",
                 "wood_chips": "lumber", "woodchips": "lumber", "sport_cars": "manufacturing", "sandwich": "manufacturing"}
        for cargo, fac in cases.items():
            self.assertEqual(w.facility_of(cargo), fac, cargo)


if __name__ == "__main__":
    unittest.main()
