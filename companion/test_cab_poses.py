"""0.74.25.58: the camera poses in the cab (the couch, the bunk - the VNL 860's top bunk)."""
import unittest

from companion.cab_poses import TOP_BUNK, bunk, command, couch


class PoseTests(unittest.TestCase):
    def test_couch_ends_seated_facing_the_front(self):
        keys = couch((0.504, -0.422, 1.354))
        self.assertEqual(len(keys), 2)
        x, y, z, yaw, pitch = keys[-1]
        self.assertAlmostEqual(yaw, 0.0)
        self.assertLess(pitch, 0)                                    # eyes on the table
        self.assertGreater(z, 1.0)                                   # back in the sleeper
        self.assertLess(z, 1.354 - 0.15)                             # 2026-11-09: in front of the back wall, not in it
        self.assertLess(x, 0.504)                                    # in from the side wall

    def test_the_vnl_860_climbs_into_the_top_bunk(self):
        model = next(iter(TOP_BUNK))
        keys, top = bunk((1.539, -0.263, 1.811), model)
        self.assertTrue(top)
        self.assertEqual(len(keys), 3)
        self.assertGreater(keys[-1][1], 0.4)                         # above the seated eye: up top
        keys, top = bunk((1.539, -0.263, 1.811), "/some/other/cab.pmd")
        self.assertFalse(top)
        self.assertLess(keys[-1][1], 0)                              # the lower bunk

    def test_command_format(self):
        line = command([(0.1, 0.2, 0.3, 0.0, -0.1)], 2.0)
        self.assertEqual(line, "CABPOSE go 2.00\t0.100 0.200 0.300 0.000 -0.100")


if __name__ == "__main__":
    unittest.main()
