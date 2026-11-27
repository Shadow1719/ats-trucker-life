"""0.74.25.6: every event the core sends reaches the app (the cab points' events were dropped in game)."""
import re
import unittest
from pathlib import Path

from .spf_adapter import APP_EVENTS, GAMEPLAY_EVENTS, LIFECYCLE_EVENTS, STATE_ONLY_EVENTS

CORE = Path(__file__).resolve().parent.parent / "tools" / "spf-probe"
# handled by name in adapt() before APP_EVENTS
NAMED = {"charge_result", "credit_result", "cb_report", "game_action", "shop", "weigh", "skip_result",
         "traffic_result", "weather_result", "mp_status"}


class CoreEventsTests(unittest.TestCase):
    def test_every_core_event_is_known_to_the_app(self):
        names = set()
        for f in list(CORE.glob("*.hpp")) + list(CORE.glob("*.cpp")):
            names |= set(re.findall(r'snapshot_and_queue\("([a-z_0-9]+)"', f.read_text(encoding="utf-8", errors="replace")))
        self.assertIn("kitchen", names)
        known = set(APP_EVENTS) | set(GAMEPLAY_EVENTS) | set(LIFECYCLE_EVENTS) | set(STATE_ONLY_EVENTS) | NAMED
        self.assertEqual(sorted(names - known), [])


if __name__ == "__main__":
    unittest.main()
