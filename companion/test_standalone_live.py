"""2026-11-05 ( review): each addon alone on the REAL Base app - AppHost.__init__ with a stub Tk root - and
its live paths: the tachograph tick (every addon's per-second work rides on it), the services, the state blocks.
test_standalone_addons built the app by hand and missed what only __init__ / the tacho tick reach (S01 / S02: the
needs and the CB drew on the dev window's Tk panel and failed every tick in Base)."""
import pathlib
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock


class _Root:
    def __init__(self):
        self.callbacks = []

    def after(self, ms, fn, *args):
        self.callbacks.append((ms, fn, args))
        return len(self.callbacks)

    def after_cancel(self, *a):
        pass

    def title(self, *a):
        pass

    geometry = minsize = attributes = title

    def configure(self, *a, **k):
        pass


class _Silent:
    def __init__(self, *a, **k):
        self.driver_dir, self.driver_dirs, self.extra_dirs, self.volumes = None, [], [], {}

    def _find(self, *a):
        return None

    def play(self, *a, **k):
        pass

    play_raw = play


def _ids(mid):
    from companion import modules
    ids, todo = set(), [mid]
    while todo:
        x = todo.pop()
        if x not in ids:
            ids.add(x)
            todo += list(modules.BY_ID[x].requires)
    return ids


class EachAddonLiveTests(unittest.TestCase):
    def test_every_addon_alone_live(self):
        from companion import city_table, edition, feature_addons, host, modules, probe_dashboard, ui_state
        from companion.base_app import BaseApp
        from companion.spf_session import SpfSession
        d0 = {"game.time": 600000, "game.paused": False, "truck.speed": 20.0, "truck.odometer": 1000.0,
              "truck.brake.parking": False, "truck.world.placement": [0, 0, 0], "truck.brand": "Volvo",
              "truck.name": "VNL", "world.temperature": 5.0, "job.on": False}
        old_state, old_session = dict(probe_dashboard.state), probe_dashboard.session
        try:
            for m in modules.MODULES:
                ids = _ids(m.id)
                with self.subTest(addon=m.id), tempfile.TemporaryDirectory() as tmp, \
                        mock.patch.object(edition, "edition", return_value="base"), \
                        mock.patch.object(host, "Announcer", _Silent), \
                        mock.patch.object(host.AppHost, "_style", lambda a: None), \
                        mock.patch.object(host.AppHost, "_tacho_hotkey_start", lambda a: False), \
                        mock.patch.object(city_table, "load", return_value={}), \
                        mock.patch.object(city_table, "refresh", return_value=None), \
                        mock.patch.object(probe_dashboard, "send_command", return_value=True):
                    modules.ACTIVE = set(ids)
                    cls = feature_addons.compose(BaseApp, ids)
                    app = cls(_Root(), SimpleNamespace(ats_dir=pathlib.Path(tmp) / "game"), paths={"data": pathlib.Path(tmp)})
                    app._log = lambda *a, **k: None
                    probe_dashboard.state.update(connected=True, data=dict(d0))
                    probe_dashboard.session = SpfSession()
                    ui_state.schema(app)
                    d = dict(d0)
                    for _ in range(3):                      # the tachograph tick: needs, CB, tacho voice, services...
                        app._update_tacho(d)
                        d["game.time"] += 1
                    app._services_tick(d)
                    app.all_levels("real")
                    for _ms, fn, args in list(app.root.callbacks):
                        self.assertTrue(callable(fn), f"{m.id}: a scheduled callback is not callable")
        finally:
            modules.ACTIVE = None
            probe_dashboard.state.clear()
            probe_dashboard.state.update(old_state)
            probe_dashboard.session = old_session


if __name__ == "__main__":
    unittest.main()
