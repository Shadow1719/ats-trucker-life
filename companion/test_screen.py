"""0.74.25.32: the app page over the game - the shared frames, the core's mouse, the ring entry."""
import mmap
import struct
import unittest
from types import SimpleNamespace

from companion import radial_ui, screen_cast, screen_ui


class FrameTests(unittest.TestCase):
    def test_frames_alternate_slots_and_the_header_says_which(self):
        share = screen_cast.ScreenShare.__new__(screen_cast.ScreenShare)
        share.mem = mmap.mmap(-1, screen_cast.ScreenShare.HEAD_SIZE + 2 * screen_cast.ScreenShare.SLOT)
        share.seq = 0
        self.assertTrue(share.put(b"\xff\xd8one", 1600, 900))
        self.assertTrue(share.put(b"\xff\xd8two!", 1600, 900))
        magic, seq, n, w, h = struct.unpack_from("<4sIIHH", share.mem, 0)
        self.assertEqual((magic, seq, n, w, h), (b"TLSC", 2, 6, 1600, 900))
        slot = screen_cast.ScreenShare.HEAD_SIZE + (seq % 2) * screen_cast.ScreenShare.SLOT
        self.assertEqual(share.mem[slot:slot + n], b"\xff\xd8two!")
        other = screen_cast.ScreenShare.HEAD_SIZE + 1 * screen_cast.ScreenShare.SLOT
        self.assertEqual(share.mem[other:other + 5], b"\xff\xd8one")
        self.assertFalse(share.put(b"x" * (screen_cast.ScreenShare.SLOT + 1), 1, 1))

    def test_websocket_masking_round_trips(self):
        data, mask = bytes(range(256)) * 20, b"\x01\x02\x03\x04"
        self.assertEqual(screen_cast._mask(screen_cast._mask(data, mask), mask), data)
        self.assertEqual(screen_cast._mask(b"\x00\x00\x00\x00\x00", mask), b"\x01\x02\x03\x04\x01")


class Cast:
    def __init__(self):
        self.calls = []

    def mouse(self, kind, x, y):
        self.calls.append((kind, round(x), round(y)))

    def wheel(self, x, y, dy):
        self.calls.append(("wheel", round(x), round(y), dy))


class App(screen_ui.ScreenMixin):
    def __init__(self):
        self.logs = []

    def _log(self, m):
        self.logs.append(m)


class MouseTests(unittest.TestCase):
    def test_each_action_once_in_page_pixels_and_esc_marks_closed(self):
        app = App()
        st = app._screen_state()
        st["cast"] = cast = Cast()
        ev = {"last": 3, "acts": [[1, "m", 0.5, 0.5, 0], [2, "d", 0.5, 0.5, 0], [3, "u", 0.5, 0.5, 0]]}
        app._screen_input(ev)
        app._screen_input(ev)                                     # sent again by the core: nothing twice
        self.assertEqual(cast.calls, [("move", 800, 450), ("down", 800, 450), ("up", 800, 450)])
        app._screen_input({"acts": [[4, "w", 0.25, 0.1, 240.0], [5, "x", 0, 0, 0]]})
        self.assertEqual(cast.calls[-1], ("wheel", 400, 90, 240.0))
        self.assertIsNotNone(st["closed_at"])

    def test_bad_actions_are_skipped(self):
        app = App()
        app._screen_state()["cast"] = cast = Cast()
        app._screen_input({"acts": [["x"], None, [1, "m", "a", 0, 0], [2, "m", 0.1, 0.1, 0]]})
        self.assertEqual(cast.calls, [("move", 160, 90)])


class RingTests(unittest.TestCase):
    def test_laptop_joins_a_ring_once_at_the_end(self):
        vals = {"radial_x_items": ["cb_police", "-weigh"]}
        s = SimpleNamespace(get=vals.get, set=vals.__setitem__)
        radial_ui.add_laptop_to_ring(s)
        radial_ui.add_laptop_to_ring(s)
        self.assertEqual(vals["radial_x_items"], ["cb_police", "-weigh", "laptop"])
        self.assertIn("laptop", radial_ui.ACTIONS)


if __name__ == "__main__":
    unittest.main()
