"""0.78.1: the cab kitchen sends its points again on a new game connection (no Get up / Get out prompts after a crash)."""
import unittest

from companion import kitchen_ui, probe_dashboard


class KitchenResendTests(unittest.TestCase):
    def test_a_new_connection_gets_the_points_again(self):
        sent = []

        class S(dict):
            def get(self, k, d=None): return dict.get(self, k, d)

        class App(kitchen_ui.KitchenMixin):
            settings = S()
            def t(self, k, **kw): return k
            def _log(self, m): pass
            def _kit_points(self): return [("door", -0.55, -0.15, -0.30, 1.1)]
            def _cab_state_tick(self): pass
            def _kit_food_tick(self): pass
            def kit_mark_tick(self): return None
        orig = probe_dashboard.send_command
        probe_dashboard.send_command = lambda c: sent.append(c) or True
        a = App()
        try:
            for connected in (True, True, False, True):
                with probe_dashboard.lock:
                    probe_dashboard.state["connected"] = connected
                try:
                    a._kit_tick()
                except Exception:            # noqa: BLE001 - the rest of the tick needs a full app; the points come first
                    pass
        finally:
            probe_dashboard.send_command = orig
            with probe_dashboard.lock:
                probe_dashboard.state["connected"] = False
        self.assertEqual(sum(1 for c in sent if c.startswith("KITCHEN points")), 2)


if __name__ == "__main__":
    unittest.main()
