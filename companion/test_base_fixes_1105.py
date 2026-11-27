"""2026-11-05 evening, the maintainer's .91 test: a background answer that raised stopped every later one ("Packing the
diagnostics zip" for ever), Mechanical's service book lived in Hours & Logbook ('_maint_init'), Pre-trip's switch had
no store in Base ("unknown setting"), the About window's views."""
import queue
import unittest
from types import SimpleNamespace
from unittest import mock

from companion import settings_store


class DrainJobsTests(unittest.TestCase):
    def test_one_failing_answer_does_not_stop_the_others(self):
        from companion.host import AppHost
        got, logs, later = [], [], []
        app = SimpleNamespace(jobs=queue.Queue(), _log=logs.append, _toast=lambda *a, **k: None,
                              root=SimpleNamespace(after=lambda ms, fn: later.append(ms)))
        app._drain_jobs = lambda: None

        def bad(_r, _e):
            raise AttributeError("'BaseApp' object has no attribute 'diag_val'")
        app.jobs.put((bad, None, None))
        app.jobs.put((lambda r, e: got.append(r), "zip ready", None))
        AppHost._drain_jobs(app)
        self.assertEqual(got, ["zip ready"])
        self.assertEqual(later, [150])                    # the loop goes on
        self.assertTrue(any("diag_val" in x for x in logs))


class StoreKnownTests(unittest.TestCase):
    def test_the_host_stores_and_registered_ones(self):
        for k in ("s.x", "sys.autostart", "kb.radio.toggle", "in.list.item"):
            self.assertTrue(settings_store.store_known(k), k)
        with mock.patch.dict(settings_store.OBJ_STORES, {}, clear=True):
            self.assertFalse(settings_store.store_known("duty.pretrip_enabled"))
        with mock.patch.dict(settings_store.OBJ_STORES, {"duty": (None, None, None)}):
            self.assertTrue(settings_store.store_known("duty.pretrip_enabled"))
        self.assertFalse(settings_store.store_known(""))


class MaintMixinTests(unittest.TestCase):
    def test_the_service_book_is_the_mechanical_addons(self):
        from companion import duty_ui, modules
        from companion.maint_ui import MaintMixin
        for name in ("_maint_init", "_maint_tick", "_maint_pretrip_note", "maint_service", "maint_rows"):
            self.assertTrue(hasattr(MaintMixin, name), name)
            self.assertFalse(hasattr(duty_ui.DutyMixin, name), name)
        self.assertIn("maint_ui.MaintMixin", modules.BY_ID["mechanical"].mixins)

    def test_the_full_app_still_has_it(self):
        from companion.desktop_ui import DesktopApp
        self.assertTrue(hasattr(DesktopApp, "_maint_init"))


class AboutTests(unittest.TestCase):
    def app(self, view):
        from companion.promo_ui import PromoMixin

        class A(PromoMixin):
            _web_about = view

            def promo_supporter(self):
                return False
        return A()

    def test_views(self):
        a = self.app("open").about_info()
        self.assertEqual(a["view"], "open")
        self.assertIsNone(a["whats_new"])
        n = self.app("new").about_info()
        self.assertTrue(n["whats_new"] and n["whats_new"][0]["lines"])
        r = self.app("real").about_info()
        self.assertTrue(any(x["name"] == "Tachograph" and x["sources"] for x in r["real"]))
        self.assertIsNotNone(self.app("notices").about_info()["notices"])

    def test_whats_new_newest_first(self):
        from companion import whats_new
        from companion.updater import parse_version
        vs = [r["version"] for r in whats_new.entries()]
        self.assertEqual(vs, sorted(vs, key=parse_version, reverse=True))
        self.assertTrue(whats_new.notes_for(vs[0]).startswith("- "))
        self.assertEqual(whats_new.notes_for("0.0.0"), "")

    def test_no_closed_source_line(self):
        from pathlib import Path
        js = (Path(__file__).parent / "web" / "common" / "core.js").read_text(encoding="utf-8")
        self.assertNotIn("closed-source software", js)


if __name__ == "__main__":
    unittest.main()


class GripLabTests(unittest.TestCase):
    """the maintainer: the wheel pulls with no visible / audible wind are LAB-only; the ice warnings stay."""

    def test_the_wheel_effects_are_off_outside_the_lab(self):
        from companion import release_scope as rs
        from companion.grip_ui import GripMixin
        s = {"grip_fx": True, "grip_wind": True, "grip_warn": True}
        app = SimpleNamespace(settings=SimpleNamespace(get=lambda k, d=None: s.get(k, d)))
        with mock.patch.object(rs, "lab_shown", return_value=False):
            cfg = GripMixin._grip_cfg(app)
            self.assertFalse(cfg.effects)
            self.assertFalse(cfg.wind)
            self.assertTrue(cfg.warn)
        with mock.patch.object(rs, "lab_shown", return_value=True):
            cfg = GripMixin._grip_cfg(app)
            self.assertTrue(cfg.effects and cfg.wind)

    def test_the_lab_fields_are_hidden_from_settings(self):
        from companion import release_scope as rs
        self.assertTrue(rs.lab_field("s.grip_fx") and rs.lab_field("s.grip_wind"))
        self.assertFalse(rs.lab_field("s.grip_warn"))


class AppDirTests(unittest.TestCase):
    """The full core (licensed PCs) read the dev app's phone frames on Base: the app names its folder each connection."""

    def test_sent_once_per_connection_and_again_after(self):
        from companion import edition, feature_addons, probe_dashboard
        sent, app = [], SimpleNamespace()
        old = dict(probe_dashboard.state)
        try:
            with mock.patch.object(edition, "edition", return_value="base"):
                probe_dashboard.state["connected"] = True
                feature_addons.app_dir_tick(app, lambda line: sent.append(line) or True)
                feature_addons.app_dir_tick(app, lambda line: sent.append(line) or True)
                probe_dashboard.state["connected"] = False
                feature_addons.app_dir_tick(app, lambda line: sent.append(line) or True)
                probe_dashboard.state["connected"] = True
                feature_addons.app_dir_tick(app, lambda line: sent.append(line) or True)
            self.assertEqual(sent, ["APPDIR base", "APPDIR base"])
            with mock.patch.object(edition, "edition", return_value="dev"):
                app2 = SimpleNamespace()
                feature_addons.app_dir_tick(app2, lambda line: sent.append(line) or True)
            self.assertEqual(sent[-1], "APPDIR dev")
        finally:
            probe_dashboard.state.clear()
            probe_dashboard.state.update(old)


class CabCameraHeldOffTests(unittest.TestCase):
    """Regression (the maintainer, .94): the needs' cab features that move the head / its limits were held off in Base.
    0.80.0 (the maintainer 2026-11-07: "what worked before the split into addons must work again, as it was - then we take
    things out one by one"; he asked for the cab's prompts): with Driver's needs here they are on again; without it,
    still off."""

    def test_the_cab_switches_follow_driver_s_needs(self):
        from companion import modules, tiers
        old = modules.ACTIVE
        try:
            modules.ACTIVE = {"needs", "walk", "weather"}
            for k in ("s.kitchen_on", "s.cab_points_on", "s.bunk_point_on", "s.cab_anim_on",
                      "s.inv_on", "s.radial_on", "s.daylight_mod"):
                self.assertFalse(tiers.key_locked(k, "base"), k)
            modules.ACTIVE = {"walk", "weather"}
            for k in ("s.kitchen_on", "s.cab_points_on", "s.bunk_point_on", "s.cab_anim_on"):
                self.assertTrue(tiers.key_locked(k, "base"), k)
        finally:
            modules.ACTIVE = old


class RadioGeoBlockTests(unittest.TestCase):
    """the maintainer near Edmonton: a Canadian station played its "not outside Canada" loop - detected by its ICY title."""

    def test_the_loop_is_skipped_a_real_title_plays(self):
        from companion import radio_player as rp
        rp._GEO_SEEN.clear()
        self.assertTrue(rp.geo_blocked("u1", lambda u: "stingray-loop.aac"))
        self.assertFalse(rp.geo_blocked("u2", lambda u: ". - 880 CHED - Crystal Glass Sports Desk Intro ~ "))
        self.assertFalse(rp.geo_blocked("u3", lambda u: None))           # no metadata: let it play
        self.assertFalse(rp.geo_blocked("u4", lambda u: (_ for _ in ()).throw(OSError("down"))))
        calls = []
        rp.geo_blocked("u1", lambda u: calls.append(u))                  # once per URL
        self.assertEqual(calls, [])
