"""the maintainer .95 / 2026-11-06: "I can't get out of the cab" - F at the driver's door pressed 17 times, nothing. The F key
reaches the kitchen's door (needs addon) or Base's own (cab_door); either must end in the core's WALK start, with
every combination of the addons that carry a walk-out: the walk alone, + needs, + Hours & Logbook, + both."""
import pathlib
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from companion.test_standalone_live import _ids, _Root, _Silent


class DoorWalkOutTests(unittest.TestCase):
    def _app(self, ids, tmp):
        from companion import city_table, edition, feature_addons, host, modules
        from companion.base_app import BaseApp
        modules.ACTIVE = set(ids)
        cls = feature_addons.compose(BaseApp, ids)
        with mock.patch.object(edition, "edition", return_value="base"), \
                mock.patch.object(host, "Announcer", _Silent), \
                mock.patch.object(host.AppHost, "_style", lambda a: None), \
                mock.patch.object(host.AppHost, "_tacho_hotkey_start", lambda a: False), \
                mock.patch.object(city_table, "load", return_value={}), \
                mock.patch.object(city_table, "refresh", return_value=None):
            app = cls(_Root(), SimpleNamespace(ats_dir=pathlib.Path(tmp) / "game"), paths={"data": pathlib.Path(tmp)})
        app._log = lambda *a, **k: None
        return app

    def test_f_at_the_door_walks_out(self):
        from companion import modules, probe_dashboard
        from companion.spf_session import SpfSession
        old_state, old_session = dict(probe_dashboard.state), probe_dashboard.session
        try:
            for extra in ((), ("needs",), ("hours",), ("needs", "hours")):
                ids = set()
                for mid in ("walk",) + extra:
                    ids |= _ids(mid)
                with self.subTest(addons=extra), tempfile.TemporaryDirectory() as tmp:
                    sent = []
                    with mock.patch.object(probe_dashboard, "send_command", side_effect=lambda c: sent.append(c) or True):
                        app = self._app(ids, tmp)
                        probe_dashboard.state.update(connected=True, data={"truck.speed": 0.0, "truck.brake.parking": True,
                                                                           "game.paused": False})
                        probe_dashboard.session = SpfSession()
                        probe_dashboard.session.last_events["spf.kitchen"] = {"at": "door"}
                        app._toast = lambda *a, **k: sent.append("TOAST")
                        if hasattr(app, "kitchen_key_live") and app.kitchen_key_live():
                            app.kitchen_key_press()
                        else:
                            self.assertTrue(app.door_key_live(), f"{extra}: F is not ours at the door")
                            app.door_key_press()
                        for _ms, fn, args in list(app.root.callbacks):    # MotionCab's delayed walk-out, if any
                            if _ms >= 1000:
                                fn(*args)
                    self.assertTrue(any(c.startswith("WALK start") for c in sent), f"{extra}: no WALK start - {sent}")
        finally:
            modules.ACTIVE = None
            probe_dashboard.state.clear()
            probe_dashboard.state.update(old_state)
            probe_dashboard.session = old_session


if __name__ == "__main__":
    unittest.main()
