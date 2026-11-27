"""2026-11-05 (the maintainer: "go through the code several times and make sure every addon is standalone; if not, fix it"):
every addon alone on the Base app - with only the addons it declares in requires.

1. static (tools/deploy/standalone_audit.py): no call into another addon without hasattr / getattr, no Settings key
   whose store another addon registers (a card like that is hidden, by design - store_known);
2. dynamic: the app class composes, Base's Settings build, every shown setting reads back, every card goes to Custom
   and back to Default, and the per-second services run - all without any other addon."""
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "deploy"))


def _with_requires(mid):
    from companion import modules
    ids, todo = set(), [mid]
    while todo:
        x = todo.pop()
        if x not in ids:
            ids.add(x)
            todo += list(modules.BY_ID[x].requires)
    return ids


class StaticAuditTests(unittest.TestCase):
    def test_no_addon_reaches_into_another(self):
        import io
        from contextlib import redirect_stdout
        import standalone_audit
        out = io.StringIO()
        with redirect_stdout(out):
            rc = standalone_audit.audit()
        self.assertEqual(rc, 0, out.getvalue())


class EachAddonAloneTests(unittest.TestCase):
    def make(self, ids, tmp):
        from companion import feature_addons as fa
        from companion.app_settings import Settings
        from companion.base_app import BaseApp
        from companion.tachograph import Tachograph
        app = fa.compose(BaseApp, ids).__new__(fa.compose(BaseApp, ids))
        app.data_dir = Path(tmp)
        app.settings = Settings(Path(tmp) / "settings.json")
        app.lang = "en"
        app.root = SimpleNamespace(after=lambda *a, **k: None, after_cancel=lambda *a: None)
        app.paths = {}
        app._log = lambda *a, **k: None
        app._toast = lambda *a, **k: None
        app.feature_status = lambda *a, **k: None
        app.tacho_path = Path(tmp) / "tachograph.json"
        app.tacho = Tachograph.load(app.tacho_path)
        for hook in ("_duty_init", "_live_init", "_gw_init", "_needs_init", "_parking_init", "_loyalty_init", "_ow_init",
                     "_surfaces_init", "_cb_init"):           # the host's __init__ order (host.AppHost.__init__)
            if hasattr(app, hook):
                getattr(app, hook)()
        return app

    def test_every_addon_alone(self):
        from companion import edition, modules, ui_state
        from companion.host import AppHost
        d = {"game.time": 600000, "game.paused": False, "truck.speed": 0.0, "truck.odometer": 1000.0, "job.on": False,
             "truck.world.placement": [0, 0, 0]}
        try:
            for m in modules.MODULES:
                ids = _with_requires(m.id)
                with self.subTest(addon=m.id), tempfile.TemporaryDirectory() as tmp, \
                        mock.patch.object(edition, "edition", return_value="base"):
                    modules.ACTIVE = set(ids)
                    app = self.make(ids, tmp)
                    sch = ui_state.schema(app)
                    ui_state.settings_values(app)
                    st = app.settings_store()
                    for f in sch["features"]:
                        for k in ([f["on"]] if f.get("on") else []) + [x["key"] for x in f["fields"]]:
                            st.get(k)
                        app.feature_level(f["id"], "custom")
                    app.all_levels("real")                  # the maintainer's '_maint_init' error came from here
                    AppHost._services_tick(app, d)
        finally:
            modules.ACTIVE = None


if __name__ == "__main__":
    unittest.main()
