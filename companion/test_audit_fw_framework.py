"""Audit 2026-11-03, the Framework split (docs/FRAMEWORK.md): what an addon that is absent / off in this run leaves.
FW-02 / FW-03: its keys are not hooked (taken from the game).   FW-04: the tacho's system-wide hotkey is not taken.
FW-05: the core's HOLD is the walk addon's, sent with or without the phone.   FW-06: the physics module has its own
row and the brakes row does not offer an Install that does nothing.   FW-08: Settings categories and the Keys card
follow the addons of this run.   FW-11: the needs ring without the needs addon.   FW-15: a global level skips the cards
of an addon that is off."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from companion import edition, modules, probe_dashboard, ui_util
from companion import app_keys
from companion.app_keys import AppKeysMixin
from companion.app_settings import DEFAULTS
from companion.hotkey import KeyPad


class S(dict):
    def get(self, k, d=None):
        return super().get(k, DEFAULTS.get(k, d))

    def set(self, k, v):
        self[k] = v


class KeysApp(AppKeysMixin):
    def __init__(self, **kw):
        self.settings = S(**kw)
        self._app_keys_read_at = 1e18                        # these keys, not the real SPF file
        self._app_keys_map = {"4": "CB.report_police", "tab": "Phone.toggle", "\\": "Scale.weigh", "3": "Shop.buy"}

    def t(self, key, **kw):
        return key

    def _log(self, m):
        pass


def _fresh(ss):
    """The schema's caches hold the edition / addons of the run that built them: built again for each."""
    ss.features.cache_clear()
    ss.all_features.cache_clear()


class _Base(unittest.TestCase):
    """A Base build (no devtools/), modules.ACTIVE as base_main sets it."""
    active = set()

    def setUp(self):
        self.sent = []
        old = modules.ACTIVE
        modules.ACTIVE = set(self.active)
        self.addCleanup(setattr, modules, "ACTIVE", old)
        for p in (mock.patch.object(edition, "DEVTOOLS", Path("/nonexistent-devtools")),
                  mock.patch.object(ui_util, "ats_in_front", return_value=True),
                  mock.patch.object(KeyPad, "start", return_value=True),
                  mock.patch.object(probe_dashboard, "send_command", side_effect=lambda c: self.sent.append(c) or True),
                  mock.patch.dict(probe_dashboard.state, {"connected": True, "world_loaded": True,
                                                          "data": {"game.paused": False}})):
            p.start()
            self.addCleanup(p.stop)
        self.assertEqual(edition.edition(), "base")


class KeysTests(_Base):
    def test_no_addon_no_key_is_taken(self):
        """FW-02/03: Base with no addon: CB / Shop / Scale / Phone / radio keys and the empty X ring stay the game's."""
        app = KeysApp(radio_on=True, radial_x_on=True, radial_x_key="x")
        app._radial_key = lambda down, menu="needs": None      # the host's radial (always there)
        app._app_keys_tick()
        taken = set(app._app_pad_keys or [])
        for k in ("4", "3", "\\", "tab", ",", ".", "r", "-", "=", "]", "[", "x", "w", "a", "s", "d", "i", "g", "z"):
            self.assertNotIn(k, taken, k)
        self.assertFalse(any(app._app_pad.swallow.values()))

    def test_only_the_keys_of_the_addons_here(self):
        from companion.radio_ui import RadioMixin

        class WithPhoneRadio(KeysApp, RadioMixin):
            def _phone_tick(self, d, st):                       # the phone addon's mixin is here
                pass

            def _radial_key(self, down, menu="needs"):
                pass
        modules.ACTIVE = {"phone", "radio"}
        app = WithPhoneRadio(radio_on=True, radial_x_on=True, radial_x_key="x")
        app._app_keys_tick()
        taken = set(app._app_pad_keys or [])
        self.assertTrue({"tab", ",", ".", "r", "-", "=", "x"} <= taken, taken)
        self.assertFalse({"4", "3", "\\"} & taken, taken)        # CB / Shop / Scale: no addon of the Framework


class HotkeyTests(unittest.TestCase):
    def test_the_tacho_key_only_with_the_tacho_addon(self):
        """FW-04: RegisterHotKey takes ` from every program - only with the Tachograph addon (_announce_today)."""
        started = []
        hk = type("H", (), {"start": lambda self, k: started.append(k) or True})()
        tacho = type("T", (), {"config": type("C", (), {"hotkey": "`"})()})()
        app = KeysApp()
        app.hotkey, app.tacho = hk, tacho
        self.assertFalse(app._tacho_hotkey_start())
        self.assertEqual(started, [])
        app._announce_today = lambda: None
        self.assertTrue(app._tacho_hotkey_start())
        self.assertEqual(started, ["`"])

    def test_the_host_starts_it_through_the_guard(self):
        src = (Path(__file__).resolve().parent / "host.py").read_text(encoding="utf-8")
        self.assertIn("self._tacho_hotkey_start()", src)
        self.assertNotIn("self.hotkey.start(self.tacho.config.hotkey)", src)


class HoldTests(_Base):
    def test_walk_on_phone_off_the_hold_is_sent(self):
        """FW-05: the walk addon (cab_door.CabDoorMixin, _door_tick) owns HOLD - no phone needed."""
        modules.ACTIVE = {"walk"}
        app = KeysApp(hold_on=True, hold_dist=0.8, hold_btn="embrake")
        app._door_tick = lambda: None
        app._hold_sync(True)
        app._hold_sync(True)
        self.assertEqual(self.sent, ["HOLD 1 0.80 1"])
        app._hold_sync(False)                                    # a new connection: sent again
        app._hold_sync(True)
        self.assertEqual(self.sent, ["HOLD 1 0.80 1"] * 2)

    def test_walk_off_the_core_holds_nothing(self):
        modules.ACTIVE = {"phone"}
        app = KeysApp(hold_on=True)
        app._hold_sync(True)
        self.assertEqual(self.sent, [app_keys.HOLD_OFF])

    def test_the_phone_no_longer_sends_it(self):
        from companion.phone import Phone
        sent = []
        ph = Phone(S(hold_on=True), lambda line: sent.append(line) or True)
        ph.config()
        self.assertFalse([x for x in sent if x.startswith("HOLD")], sent)
        self.assertEqual(app_keys.hold_line(S(hold_on=False, hold_dist="x")), "HOLD 0 0.55 0")


class AddonsTabTests(_Base):
    active = {"weather", "radio", "walk", "tacho", "phone", "gamesettings"}      # physics switched off

    def test_physics_has_a_row_and_brakes_offers_no_dead_install(self):
        from companion.addons_ui import AddonsMixin
        data = Path(tempfile.mkdtemp())

        class Tab(AddonsMixin):
            data_dir = data

            def free_list(self):
                from companion.free_addons import FREE
                return [{"id": i, "name": n, "by": b, "description": t, "on": False, "status": ""} for i, n, b, t in FREE]

            def _log(self, m):
                pass
        rows = {r["id"]: r for r in Tab().catalog_list()}
        self.assertIn("physics", rows)
        self.assertTrue(rows["physics"]["module"])
        # 0.76.1 (the maintainer): ONE addon - no separate Brakes & weight row (its mod follows the Physics switch)
        self.assertNotIn("brakes", rows)
        self.assertEqual(rows["physics"]["name"], "Brakes & weight")


class SettingsTests(_Base):
    def _schema(self):
        from companion import settings_schema as ss
        from companion import ui_state
        from companion.app_settings import Settings
        _fresh(ss)
        self.addCleanup(_fresh, ss)
        app = type("A", (), {})()
        app.t = lambda k, **kw: k
        app.settings = Settings(Path(tempfile.mkdtemp()) / "settings.json")
        return ui_state.schema(app)

    def test_no_empty_categories_and_no_radio_keys_without_the_radio(self):
        """FW-08: all addons off - no "Radio 0", "Phone 0", "Hours 0", no Keys card with the radio's keys."""
        sc = self._schema()
        cats = [c["id"] for c in sc["cats"]]
        feats = {f["id"]: f for f in sc["features"]}
        for c in cats:
            self.assertTrue(any(f["cat"] == c for f in sc["features"]), c)
        self.assertFalse({"radio", "phone", "hours", "keys"} & set(cats), cats)
        self.assertNotIn("keys", feats)
        self.assertEqual(set(sc["order"]), set(feats))

    def test_with_the_radio_its_keys_are_back(self):
        modules.ACTIVE = {"radio"}
        sc = self._schema()
        keys = next(f for f in sc["features"] if f["id"] == "keys")
        self.assertIn("s.radio_key", [x["key"] for x in keys["fields"]])
        self.assertIn("radio", [c["id"] for c in sc["cats"]])


class RadialTests(unittest.TestCase):
    def test_no_needs_addon_no_ring_items(self):
        """FW-11: Z without the needs addon (s.radial_on true in a Base build) - an empty ring, no AttributeError."""
        from companion.radial_ui import RadialMixin
        app = type("A", (RadialMixin,), {"settings": S(), "t": lambda self, k, **kw: k})()
        with mock.patch.dict(probe_dashboard.state, {"data": {}}):
            self.assertEqual(app._radial_items(), [])
            self.assertFalse(app._radial_use("water"))


class LevelTests(_Base):
    active = {"weather"}                                          # the Tachograph addon is off

    def test_a_global_level_skips_an_addon_that_is_off(self):
        """FW-15: "a switched-off addon keeps its settings" - its cards are not in the level list."""
        from companion import feature_levels as fl
        from companion import release_scope as rs
        from companion import settings_schema as ss
        _fresh(ss)
        self.addCleanup(_fresh, ss)
        ids = {f.id for f in fl.cards()}
        self.assertTrue(all(rs.public(f) for f in fl.cards()))
        self.assertNotIn("tacho", ids)


if __name__ == "__main__":
    unittest.main()
