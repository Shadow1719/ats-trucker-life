"""0.74.25.29: Base vs the paid addons (docs/BASE_FEATURES.md) - what a Base build shows and holds off."""
import importlib.util
import unittest
from types import SimpleNamespace
from unittest import mock

from companion import edition, settings_schema as ss, tiers, ui_state


def fake_app(lab=False):
    return SimpleNamespace(t=lambda k, **kw: k, settings={"scope_lab": lab}, _profile_name="")


class TierTableTests(unittest.TestCase):
    def test_every_tagged_card_exists_and_is_not_a_debug_card(self):
        ids = {f.id: f for f in ss.features()}
        for fid, t in tiers.TIER.items():
            self.assertIn(fid, ids, fid)
            self.assertFalse(ids[fid].debug, fid)
            self.assertIn(t, tiers.ADDONS + ("none",), fid)

    def test_free_forever_and_base_promises(self):
        # the maintainer 2026-10-31: radio + live weather (+ alerts) free forever; sleep anywhere, walk, pre-trip in Base
        for fid in ("radio", "live_wx", "alerts", "game_wx", "wx_fog", "climate_live", "sleep", "pretrip", "needs",
                    "duty", "tacho", "cb", "bundle", "econ_mod", "rain_mod", "light_mod", "daylight"):
            self.assertEqual(tiers.tier(fid), "base", fid)

    def test_premium_as_decided(self):
        for fid in ("flat_tyres", "grip", "maint"):
            self.assertEqual(tiers.tier(fid), "road", fid)
        self.assertEqual(tiers.tier("hold"), "cab_life")
        self.assertEqual(tiers.tier("bank"), "career")
        self.assertEqual(tiers.tier("skies"), "none")


class EditionTests(unittest.TestCase):
    def test_a_dev_build_locks_nothing(self):
        self.assertFalse(any(tiers.locked(fid, "dev") for fid in tiers.TIER))
        self.assertFalse(tiers.key_locked("s.kitchen_on", "dev"))

    def test_a_base_build_locks_every_addon_card(self):
        from companion.modules import features_of
        base = features_of("base")
        self.assertTrue(all(tiers.locked(fid, "base") for fid in tiers.TIER if fid not in base))
        self.assertFalse(tiers.locked("hold", "base"))                  # 0.74.26: MotionCab's cabin walk is in Base
        self.assertTrue(tiers.key_locked("s.kitchen_on", "base"))

    def test_a_base_build_holds_only_the_base_modules(self):
        # 0.74.26 (the maintainer 2026-11-02): weather, radio, cabin walk, walking, the radio ring, the promo - nothing else
        from companion.modules import features_of
        shown = {f.id for f in ss.features() if not f.debug and not tiers.locked(f.id, "base")}
        self.assertEqual(shown, features_of("base"))
        for k in ("s.shop_doors_on", "s.cab_points_on", "s.radial_on", "s.phone_web", "s.ledger_on"):
            self.assertTrue(tiers.key_locked(k, "base"), k)
            self.assertFalse(tiers.key_locked(k, "dev"), k)
        self.assertFalse(tiers.key_locked("s.hud_toasts", "base"))     # the phone's banners: Base (the maintainer 2026-11-02)

    def test_base_settings_show_no_addon_card(self):
        with mock.patch.object(edition, "edition", return_value="base"):
            sch = ui_state.schema(fake_app(lab=True))                    # every card, the lab's too
        ids = {f["id"] for f in sch["features"]}
        from companion.modules import features_of
        self.assertFalse(ids - features_of("base"))                     # 0.74.26: only the Base modules' cards
        self.assertFalse(ids & {"needs", "cab_kitchen", "flat_tyres", "pretrip", "phone_web"})
        self.assertIn("radio", ids)
        self.assertIn("phone", ids)                                       # the drawn phone (the maintainer 2026-11-02)
        with mock.patch.object(edition, "edition", return_value="base"):
            self.assertFalse([f for f, _x, _t in ss.search("flat", lambda k, **kw: k) if f.id == "flat_tyres"])

    def test_enforce_holds_the_switches_off_only_in_base(self):
        vals = {"s.flat_on": True, "s.door_exit_on": True, "needs.enabled": True, "s.kitchen_on": True}
        store = SimpleNamespace(get=vals.get, set=vals.__setitem__)
        self.assertEqual(tiers.enforce(store, ss.features(), "dev"), [])
        off = tiers.enforce(store, ss.features(), "base")
        self.assertIn("s.flat_on", off)
        self.assertIn("s.kitchen_on", off)
        self.assertTrue(vals["s.door_exit_on"])                      # 0.74.26: the walk is in Base
        self.assertFalse(vals["needs.enabled"])                     # the needs are not (the maintainer 2026-11-02)


class BaseFirstRunTests(unittest.TestCase):
    def test_base_turns_its_features_on_once(self):
        class S(dict):
            def set(self, k, v):
                self[k] = v
        s = S(radio_on=False, wx_apply=False)
        self.assertEqual(tiers.base_first_run(s, "dev"), [])
        on = tiers.base_first_run(s, "base")
        self.assertIn("radio_on", on)
        self.assertTrue(s["radio_on"] and s["wx_apply"])
        s["radio_on"] = False                                          # the player turned it off: stays off
        self.assertEqual(tiers.base_first_run(s, "base"), [])
        self.assertFalse(s["radio_on"])


class PublishTests(unittest.TestCase):
    def test_a_base_build_has_no_dev_tools(self):
        spec = importlib.util.spec_from_file_location("publish_test", edition.ROOT / "tools" / "deploy" / "publish_test.py")
        pt = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(pt)
        self.assertTrue(pt.ship_filter("devtools/devtools.py", "dev"))
        self.assertFalse(pt.ship_filter("devtools/devtools.py", "base"))
        self.assertTrue(pt.ship_filter("companion/tiers.py", "base"))


class BaseTryTests(unittest.TestCase):
    def test_prepare_unpacks_the_build_and_copies_the_data_without_media(self):
        import io
        import json
        import tempfile
        import zipfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            nas, data, dst = d / "nas", d / "data", d / "out"
            (nas / "base" / "0.74.25.1").mkdir(parents=True)
            (nas / "base" / "latest.json").write_text(json.dumps({"version": "0.74.25.1"}))
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as z:
                z.writestr("app/companion/ade.py", "VERSION = '0.74.25.1'")
            (nas / "base" / "0.74.25.1" / "app.zip").write_bytes(buf.getvalue())
            (data / "driver_voices").mkdir(parents=True)
            (data / "driver_voices" / "big.wav").write_bytes(b"x")
            (data / "ledger").mkdir()
            (data / "ledger" / "a.json").write_text("{}")
            (data / "settings.json").write_text(json.dumps({"update_channel": "test", "flat_on": True}))
            version, app, copy = tiers.base_try_prepare(nas, data, dst)
            self.assertEqual(version, "0.74.25.1")
            self.assertTrue((app / "companion" / "ade.py").is_file())
            self.assertTrue((copy / "ledger" / "a.json").is_file())
            self.assertFalse((copy / "driver_voices").exists())
            st = json.loads((copy / "settings.json").read_text())
            self.assertEqual(st["update_channel"], "stable")
            self.assertTrue(st["flat_on"])                                   # the copy as it was; Base holds it off
            self.assertEqual(json.loads((data / "settings.json").read_text())["update_channel"], "test")   # real one untouched


if __name__ == "__main__":
    unittest.main()
