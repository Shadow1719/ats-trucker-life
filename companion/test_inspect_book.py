import tempfile
import unittest
from pathlib import Path

from companion.inspect_book import Book, step_of, ttl_minutes

V = "p|TRK1"


class InspectBookTest(unittest.TestCase):
    def test_step_of(self):
        self.assertEqual(step_of("drive_l2"), "drive")
        self.assertEqual(step_of("trailer_tires_r1"), "trailer_tires")
        self.assertEqual(step_of("trailer_l"), "trailer")
        self.assertEqual(step_of("steer_r"), "steer")
        self.assertEqual(step_of("front"), "front")

    def test_each_point_keeps_its_own_ttl(self):
        # the maintainer: the left steer tyre at km 0, the right one 10 km on - each counts from its own check
        b = Book()
        b.mark(V, "steer_l", 600, False)
        b.mark(V, "steer_r", 615, False)
        tires = ttl_minutes("steer")
        self.assertEqual(b.state(V, "steer_l", 600 + tires - 1)[0], "ok")
        self.assertEqual(b.state(V, "steer_l", 600 + tires + 1)[0], "expired")
        self.assertEqual(b.state(V, "steer_r", 600 + tires + 1)[0], "ok")      # the later check is not cut short
        self.assertEqual(b.state(V, "drive_l", 600)[0], "never")

    def test_ttl_from_settings(self):
        b = Book()
        b.mark(V, "front", 0, False)
        self.assertEqual(b.state(V, "front", 90, ttl_h={"lights": 1})[0], "expired")
        self.assertEqual(b.state(V, "front", 90, ttl_h={"lights": 2})[0], "ok")

    def test_another_trailer_does_not_count(self):
        b = Book()
        b.mark(V, "coupling", 0, False, trailer="flatbed|AB12")
        b.mark(V, "steer_l", 0, False, trailer="flatbed|AB12")
        self.assertEqual(b.state(V, "coupling", 10, "flatbed|AB12")[0], "ok")
        self.assertEqual(b.state(V, "coupling", 10, "reefer|ZZ9")[0], "never")
        self.assertEqual(b.state(V, "steer_l", 10, "reefer|ZZ9")[0], "ok")       # the truck's own tyres stay

    def test_found_stays_red_and_a_repair_voids_it(self):
        b = Book()
        b.mark(V, "drive_r", 0, True, "cut sidewall")
        self.assertEqual(b.state(V, "drive_r", 5000)[0], "found")
        self.assertEqual(b.after_repair(V), ["drive_r"])
        self.assertEqual(b.state(V, "drive_r", 10)[0], "void")

    def test_road_hit_voids_the_tyres_only(self):
        b = Book()
        for z in ("steer_l", "drive_l2", "trailer_tires_r1", "front"):
            b.mark(V, z, 0, False)
        out = b.void(V, prefix=("steer_", "drive_"), why="a hit")
        self.assertEqual(sorted(out), ["drive_l2", "steer_l"])
        self.assertEqual(b.state(V, "trailer_tires_r1", 10)[0], "ok")
        self.assertEqual(b.state(V, "front", 10)[0], "ok")

    def test_valid_steps_and_all_valid(self):
        b = Book()
        b.mark(V, "steer_l", 0, False)
        zones = ["steer_l", "steer_r", "front"]
        self.assertEqual(b.valid_steps(V, zones, 10), set())
        b.mark(V, "steer_r", 0, False)
        self.assertEqual(b.valid_steps(V, zones, 10), {"steer"})
        self.assertFalse(b.all_valid(V, zones, 10))
        b.mark(V, "front", 0, True, "a lamp out")
        self.assertTrue(b.all_valid(V, zones, 10))

    def test_save_load(self):
        b = Book()
        b.mark(V, "engine", 42, False, how="easy")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "book.json"
            b.save(p)
            c = Book.load(p)
        self.assertEqual(c.state(V, "engine", 50)[0], "ok")
        self.assertEqual(c.trucks[V]["engine"]["how"], "easy")
        self.assertEqual(Book.load(Path("nope/none.json")).trucks, {})


if __name__ == "__main__":
    unittest.main()
