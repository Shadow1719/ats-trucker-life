"""0.78.1: the crash after a sleep - no snapshot is queued while g_pl_mutex is held; the frame callback catches."""
import re
import unittest
from pathlib import Path

from companion.core_src import core_source   # 2026-11-10: with the cut-out blocks

SRC = Path(__file__).resolve().parent.parent / "tools" / "spf-probe" / "probe_plugin.cpp"


class CoreNoRelockTests(unittest.TestCase):
    def test_no_snapshot_while_holding_the_player_mutex(self):
        lines = core_source().split("\n")
        lock = re.compile(r"lock_guard<std::mutex>\s+\w+\(\s*(g_pl_mutex|g_state_mutex)\s*\)")
        stack, depth, bad = [], 0, []
        for i, line in enumerate(lines):
            for m in lock.finditer(line):
                pre = line[:m.start()]
                stack.append((depth + pre.count("{") - pre.count("}"), m.group(1)))
            if "snapshot_and_queue(" in line and "void snapshot_and_queue" not in line and stack:
                bad.append((i + 1, [s[1] for s in stack]))
            depth += line.count("{") - line.count("}")
            stack = [s for s in stack if s[0] <= depth]
        self.assertEqual(bad, [])

    def test_the_frame_callback_catches(self):
        src = core_source()
        body = src[src.index("void game_thread_work() {"):]
        body = body[:body.index("\n}\n")]
        self.assertIn("try {", body)
        self.assertIn("catch (const std::exception& e)", body)
        self.assertIn("catch (...)", body)


if __name__ == "__main__":
    unittest.main()
