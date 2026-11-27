"""0.73.60: the shared status file (%LOCALAPPDATA%/ATS-Interop) - ours written, others read when fresh."""
import json
import tempfile
import time
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from companion import interop


class S:
    def __init__(self, **kw):
        self.d = kw

    def get(self, k):
        return self.d.get(k)


class App(interop.InteropMixin):
    def __init__(self):
        self.settings = S(supplies=True)
        self.needs = types.SimpleNamespace(config=types.SimpleNamespace(enabled=True))
        self.duty = types.SimpleNamespace(config=types.SimpleNamespace(enabled=True, sleep_enabled=False,
                                                                       pretrip_enabled=True))
        self.logs = []

    def _log(self, m):
        self.logs.append(m)


class InteropTests(unittest.TestCase):
    def test_state_owns_and_events_from_our_needs(self):
        app = App()
        app._interop_actions(["act_water", "act_after_drink", "act_water", "act_coffee"])
        st = app._interop_state()
        self.assertEqual(st["schema"], "ats-interop/1")
        self.assertEqual(st["owns"], {"needs": True, "sleep": False, "food_stock": True, "cab_camera": False,
                                      "pretrip": True})
        self.assertEqual([e["kind"] for e in st["events"]], ["drink", "coffee"])
        self.assertEqual([e["id"] for e in st["events"]], [1, 2])
        self.assertNotIn("keys", st)
        for _ in range(30):
            app._interop_event("snack")
        self.assertEqual(len(app._interop_state()["events"]), 20)

    def test_write_and_read_only_fresh_running_others(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            interop.write(App()._interop_state(), d)
            self.assertTrue((d / "trucker_life.json").is_file())
            now = datetime.now(timezone.utc)
            fresh = {"schema": "ats-interop/1", "tool": "other_tool", "running": True, "heartbeat_s": 5,
                     "updated": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "owns": {"needs": False}}
            (d / "other_tool.json").write_text(json.dumps(fresh))
            old = dict(fresh, tool="old_tool", updated=(now - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ"))
            (d / "old_tool.json").write_text(json.dumps(old))
            (d / "junk.json").write_text("{not json")
            got = interop.others(d, now=time.time())
        self.assertEqual(list(got), ["other_tool"])

    def test_off_switch_writes_nothing(self):
        app = App()
        app.settings.d["interop_on"] = False
        with mock.patch.object(interop, "write") as w:
            app._interop_tick()
        w.assert_not_called()


if __name__ == "__main__":
    unittest.main()
