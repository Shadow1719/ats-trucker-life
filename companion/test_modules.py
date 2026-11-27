"""0.74.26 (docs/MODULAR_BASE.md): the module list is consistent with the app - every card, radial item and file it
names exists, no card belongs to two modules, and the Base holds exactly the maintainer's list."""
import importlib.util
import sys
import unittest
from pathlib import Path

from companion import modules as md
from companion import radial_ui
from companion import settings_schema as ss

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "deploy"))


class ModuleListTests(unittest.TestCase):
    def test_every_named_part_exists(self):
        ids = set(ss.by_id())
        for m in (md.HOST,) + md.MODULES:
            for f in m.features:
                self.assertIn(f, ids, f"{m.id}: card {f}")
            for r in m.radial:
                self.assertIn(r, radial_ui.ACTIONS, f"{m.id}: ring item {r}")
            for f in m.files:
                self.assertIsNotNone(importlib.util.find_spec("companion." + f), f"{m.id}: file {f}")

    def test_a_card_has_one_owner(self):
        seen = {}
        for m in (md.HOST,) + md.MODULES:
            for f in m.features:
                self.assertNotIn(f, seen, f"{f}: {seen.get(f)} and {m.id}")
                seen[f] = m.id

    def test_base_is_bogdans_list(self):
        base = {m.id for m in md.edition_modules("base")}
        # 2026-11-03: + Light & visuals (the maintainer: "graphics close to Snowymoon"), + Open world (cities and dealers open)
        # 2026-11-04 (the maintainer: "a clean Framework"): the ring is the Radio addon's, MotionCab's camera Walking's
        # 2026-11-05 (the maintainer: "the dev app's free addons in Base for the next update"): + Hours & Logbook
        # 2026-11-06 (the maintainer: "all the addons ready"): + Sleep anywhere, Save editor & new profile, Game mods, Skies
        self.assertEqual(base, {"weather", "radio", "walk", "tacho", "phone", "physics", "gamesettings",
                                "openworld", "qol", "visuals", "promo", "hours", "sleep", "save_editor", "game_mods",
                                "skies", "economy"})
        self.assertEqual({m.id for m in md.MODULES if not m.removable}, {"promo"})   # all that is left in the Framework
        # the ring: each addon's own items (2026-11-05: Walking's MotionCab seat, Hours' pre-trip / no loads;
        # 2026-11-06: Sleep anywhere's Sleep)
        self.assertEqual(set(md.radial_of("base")), {"radio", "radio_next", "radio_prev", "mc_seat", "pretrip", "noloads",
                                                     "sleep", "cab_light",    # 2026-11-07: Walking's cab light (LAB)
                                                     "defrost"})              # 2026-11-10: Light & visuals' (Look only)
        for gone in ("needs", "inspections", "cb", "shop", "pretrip", "phone_web", "knock", "flat_tyres", "inventory"):   # sleep: Base's since 2026-11-06
            self.assertNotIn(gone, md.features_of("base"))


class BaseSettingsTests(unittest.TestCase):
    """the maintainer 2026-11-02: Base gets only the options it really needs."""

    def base_features(self):
        from unittest import mock

        from companion import edition
        with mock.patch.object(edition, "edition", return_value="base"):
            return {f.id: f for f in ss.features.__wrapped__()}

    def test_gone_cards_and_moved_fields(self):
        by = self.base_features()
        for gone in ("display", "walk", "hold", "live_wx", "map_cover", "game_wx", "storm",
                     "wx_fog", "alerts"):
            self.assertNotIn(gone, by, gone)
        keys = [x.key for x in by["keys"].fields]
        self.assertEqual(keys, ["s.radio_key", "s.radio_vol_down_key", "s.radio_vol_up_key", "s.radio_seek_down_key",
                                "s.radio_seek_up_key"])
        self.assertFalse(by["keys"].mod)
        # 2026-11-05 (the maintainer): Updates is its own card again - its ticks, Check now / Install update, no version list
        self.assertEqual([x.key for x in by["updates"].fields], ["s.update_check", "s.update_auto"])
        self.assertEqual([a for a, _ in by["updates"].actions], ["upd_check", "upd_install"])
        self.assertIsNone(by["updates"].panel)
        self.assertEqual(by["updates"].hint, "upd_hint_base")
        self.assertNotIn("s.update_check", [x.key for x in by["startup"].fields])
        self.assertEqual(by["game_plugins"].fields, ())                # no switch: core functionality, a warning
        self.assertEqual(by["game_plugins"].hint, "gp_hint_base")
        radio = [x.key for x in by["radio"].fields]
        self.assertNotIn("s.radio_key", radio)
        self.assertIn("s.radio_spk_x", radio)
        genres = next(x for x in by["radio"].fields if x.key == "s.radio_genres")
        self.assertEqual(genres.kind, "multi")
        self.assertIn("country", [c[0] for c in genres.choices])
        self.assertNotIn("unknown", [c[0] for c in genres.choices])

    def test_the_cab_phone_has_no_flip_switch_and_base_no_vent_brightness(self):
        # the maintainer 2026-11-02: "put the tick on automatically, or take the setting out" - out, always on
        from companion.app_settings import DEFAULTS
        self.assertIs(DEFAULTS["hud_cab_flip"], True)
        ss.all_features.cache_clear()                    # the cards are built once, for the edition of that run
        try:
            dev = [x.key for x in ss.by_id_all()["phone_cab"].fields]
            ss.all_features.cache_clear()
            base = [x.key for x in self.base_features()["phone_cab"].fields]
        finally:
            ss.all_features.cache_clear()
        self.assertNotIn("s.hud_cab_flip", base + dev)
        self.assertNotIn("s.hud_phone_bright", base)
        self.assertIn("s.hud_phone_bright", dev)

    def test_a_hidden_base_card_still_takes_its_values(self):
        # the maintainer 2026-11-02: "the map's buttons do not work" - Map & radar is hidden in Base, its switches are not gone
        from companion import tiers
        self.assertNotIn("live_wx", self.base_features())
        self.assertIn("live_wx", ss.by_id_all())
        self.assertFalse(tiers.locked("live_wx", "base"))
        self.assertIn("s.map_precip", [x.key for x in ss.by_id_all()["live_wx"].fields])

    def test_dev_keeps_every_card(self):
        by = ss.by_id()
        for fid in ("display", "updates", "walk", "live_wx", "newprofile"):
            self.assertIn(fid, by)

    def test_genres_are_stored_as_picked_tags(self):
        from companion.settings_store import clean as coerce
        genres = next(x for x in ss.by_id()["radio"].fields if x.key == "s.radio_genres")
        self.assertEqual(coerce(genres, ["rock", "nope", "country", "rock"]), ["rock", "country"])
        self.assertEqual(coerce(genres, "Country, jazz"), ["country", "jazz"])


class ClosureToolTests(unittest.TestCase):
    def test_reads_relative_and_function_level_imports(self):
        import base_closure as bc
        got = bc.imports_of("companion.promo_ui")
        self.assertIn("companion.promo", got)
        self.assertIn("companion.probe_dashboard", got)
        seen = bc.closure(["companion.promo"])
        # promo.py needs only the catalog (2026-11-05: the addon spotlight), read inside a function
        self.assertEqual(set(seen), {"companion.promo", "companion.addon_catalog"})
        self.assertEqual(bc.chain(bc.closure(["companion.promo_ui"]), "companion.promo"),
                         ["companion.promo_ui", "companion.promo"])


class BaseBuildTests(unittest.TestCase):
    """docs/MODULAR_BASE.md step 2: what base_main reaches is Base and nothing else (tools/deploy/base_build.py)."""

    def test_base_reaches_no_addon_module(self):
        sys.path.insert(0, str(ROOT / "tools" / "deploy"))
        import base_build
        mods = base_build.modules()                            # stops (SystemExit) on a leak
        short = {m.split(".")[-1] for m in mods}
        self.assertIn("host", short)
        self.assertIn("tachograph", short)
        self.assertNotIn("radio_ui", short)                    # 0.74.26: the radio is an addon (docs/FRAMEWORK.md)
        self.assertFalse(short & base_build.NEVER)
        # 2026-11-06: + the libraries Real Economy shares with paid addons; 0.80.0 (split audit): + the session's
        # expense pipeline (8 modules: derived triggers, rules, store), back in the Framework as before the split
        self.assertLess(len(mods), 125)
        adds = base_build.addon_modules(mods)                  # stops on a leak or a module two addons share
        self.assertIn("companion.radio_ui", adds["radio"])
        self.assertIn("companion.live_ui", adds["weather"])
        self.assertFalse(set(mods) & {m for a in adds.values() for m in a})

    def test_the_dev_app_is_the_host_plus_every_addon(self):
        from companion import desktop_ui, host
        self.assertTrue(issubclass(desktop_ui.DesktopApp, host.AppHost))
        from companion.base_app import BaseApp
        self.assertTrue(issubclass(BaseApp, host.AppHost))
        self.assertFalse(hasattr(BaseApp, "_update_needs"))
        self.assertTrue(hasattr(desktop_ui.DesktopApp, "_update_needs"))

    def test_the_v6_page_loses_only_the_fleet_parts(self):
        import base_build
        for rel, cuts in base_build.WEB_CUT.items():
            t = (ROOT / "companion" / rel).read_text(encoding="utf-8")
            for c in cuts:
                self.assertIn(c, t, f"{rel} changed: base_build.WEB_CUT is out of date")

    def test_the_tacho_voices_are_unpacked_into_the_assets(self):
        import tempfile
        import zipfile

        import base_build
        with tempfile.TemporaryDirectory() as tmp:
            pack = Path(tmp) / "p.zip"
            with zipfile.ZipFile(pack, "w") as z:
                z.writestr("tacho_voices/navigator/tacho_speeding_1.wav", b"w")
                z.writestr("tacho_voices/navigator/CREDITS.txt", b"c")
                z.writestr("tacho_voices/../evil.wav", b"x")
                z.writestr("other/readme.py", b"x")
            n = base_build.unpack_tacho(pack, Path(tmp) / "assets")
            self.assertEqual(n, 2)
            self.assertTrue((Path(tmp) / "assets" / "tacho_voices" / "navigator" / "tacho_speeding_1.wav").is_file())
            self.assertFalse((Path(tmp) / "evil.wav").exists())
            with self.assertRaises(SystemExit):
                base_build.unpack_tacho(Path(tmp) / "none.zip", Path(tmp) / "assets")

    def test_the_tacho_takes_the_installed_pack_first(self):
        import tempfile
        from types import SimpleNamespace

        from companion.tacho_ui import TachoMixin              # 0.74.26: the Tachograph addon owns its voices
        with tempfile.TemporaryDirectory() as tmp:
            app = SimpleNamespace(data_dir=Path(tmp))
            mine = Path(tmp) / "tacho_voices" / "navigator"
            self.assertEqual(TachoMixin._tacho_folder(app, "zz_none"), Path(tmp) / "tacho_voices" / "zz_none")
            mine.mkdir(parents=True)
            self.assertEqual(TachoMixin._tacho_folder(app, "navigator"), mine)


class WithoutAnAddonTests(unittest.TestCase):
    """A Base build lacks the addons' modules: what is left must work without them (docs/MODULAR_BASE.md)."""

    def _missing(self, *names):
        from unittest import mock
        real = importlib.import_module

        def fake(name, package=None):
            short = name.lstrip(".").split(".")[-1]
            if short in names:
                raise ImportError(f"no {short} in this build")
            return real(name, package)
        return mock.patch("importlib.import_module", side_effect=fake)

    def test_the_session_reads_the_game_without_the_expense_side(self):
        from companion.spf_session import SpfSession
        with self._missing("expense_pipeline"):
            s = SpfSession()
        self.assertIsNone(s.pipeline)
        self.assertIsNone(s.store)
        self.assertIsNone(s.rules)
        s.handle_payload({"schema": 2, "data": {"game.time": 600, "truck.speed": 12.0}})
        s.run_trigger("shop")                                  # nothing to run, no error
        out = s.close()
        self.assertEqual(out["counts"]["messages"], 1)
        self.assertNotIn("trigger_capabilities", out)

    def test_the_settings_without_the_addon_cards(self):
        ss.all_features.cache_clear()
        try:
            with self._missing(*[m for m in ss.ADDON_CARDS]):
                ids = {f.id for f in ss.all_features()}
            self.assertIn("tacho", ids)
            self.assertIn("radio", ids)
            self.assertNotIn("needs", ids)
            self.assertNotIn("dbg_wx", ids)
        finally:
            ss.all_features.cache_clear()


class PaidAddonTests(unittest.TestCase):
    def test_base_composes_with_every_addon_paid_ones_too(self):
        """2026-11-04 (step 4): the paid addons are modules; Base + all of them is one class (no MRO clash), and their
        objects come through the host's hasattr inits."""
        try:
            from companion import feature_addons as fa
            from companion.base_app import BaseApp
        except ImportError as e:                           # tkinter missing on a bare CI image
            self.skipTest(str(e))
        cls = fa.compose(BaseApp, {m.id for m in md.MODULES if m.removable})
        self.assertEqual(cls.ADDONS_MISSING, ())
        self.assertTrue(set(md.PAID) <= set(cls.ADDONS_ON))
        for meth in ("_cb_init", "_needs_init", "_cb_weather_remark"):
            self.assertTrue(hasattr(cls, meth), meth)

    def test_a_paid_addon_is_in_the_settings_only_when_it_was_loaded(self):
        saved = md.ACTIVE
        try:
            md.ACTIVE = {"radio"}
            self.assertNotIn("cb", md.features_of("base"))
            md.ACTIVE = {"radio", "cb"}
            self.assertIn("cb", md.features_of("base"))
        finally:
            md.ACTIVE = saved

    def test_the_paid_addons_share_no_module(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "deploy"))
        import base_build
        got = base_build.paid_modules()
        self.assertEqual(set(got), set(md.PAID))
        self.assertIn("companion.cb_radio", got["cb"])
        self.assertNotIn("companion.cb_radio", got["needs"])          # the weather remark is asked, not imported


class DevAppTests(unittest.TestCase):
    def test_the_dev_app_has_every_addons_mixins(self):
        """2026-11-04: the dev app lists its mixins by hand - the radial ring, MotionCab, QoL and Open World moved into
        addons and were missing from it (no ring in the dev build). Every module's mixin must be in it."""
        try:
            from companion import desktop_ui
        except ImportError as e:                           # tkinter missing on a bare CI image
            self.skipTest(str(e))
        mro = {c.__name__ for c in desktop_ui.DesktopApp.__mro__}
        missing = [(m.id, spec) for m in md.MODULES for spec in m.mixins if spec.split(".")[1] not in mro]
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
