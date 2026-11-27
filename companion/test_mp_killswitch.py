"""0.38: multiplayer kill-switch on the app side (probe 0.5.9 reports "mp")."""
import unittest

from companion import probe_dashboard as pd
from companion.spf_adapter import adapt


class FakeConn:
    def __init__(self):
        self.sent = []

    def sendall(self, data):
        self.sent.append(data.decode().strip())


class KillSwitchTests(unittest.TestCase):
    def setUp(self):
        self.conn = FakeConn()
        pd.current_conn = self.conn

    def tearDown(self):
        pd.current_conn = None
        with pd.lock:
            pd.state["mp"] = None

    def _mp(self, value):
        with pd.lock:
            pd.state["mp"] = value

    def test_single_player_sends_everything(self):
        self._mp("None")
        for cmd in ("CHARGE a:b 5 100", "TRAFFIC 2", "SKIP 30", "CAM 1 1 1 1 1", "HUD x=1", "PHONE toggle"):
            self.assertTrue(pd.send_command(cmd), cmd)
        self.assertEqual(len(self.conn.sent), 6)
        self.assertIsNone(pd.multiplayer())

    def test_multiplayer_blocks_writes_but_not_the_phone(self):
        for mp in ("Convoy", "TruckersMP", "unknown", None):
            self.conn.sent.clear()
            self._mp(mp)
            for cmd in ("CHARGE a:b 5 100", "TRAFFIC 2", "SKIP 30", "CAM 1 1 1 1 1"):
                self.assertFalse(pd.send_command(cmd), (mp, cmd))
            self.assertTrue(pd.send_command("HUD x=1"))
            self.assertTrue(pd.send_command("TOAST a\tb\tc\t5\tsms"))
            self.assertEqual(self.conn.sent, ["HUD x=1", "TOAST a\tb\tc\t5\tsms"], mp)
            self.assertEqual(pd.multiplayer(), mp or "unknown")

    def test_adapter_reads_mp_and_its_event(self):
        msg = adapt({"schema": 2, "event": "mp_status", "event_data": {"mp": "Convoy", "writes": False}, "mp": "Convoy"})
        self.assertFalse(msg.warnings)
        self.assertEqual(msg.telemetry.get("game.multiplayer"), "Convoy")
        self.assertEqual(msg.event, {"_": "spf.mp_status", "mp": "Convoy", "writes": False})


if __name__ == "__main__":
    unittest.main()
