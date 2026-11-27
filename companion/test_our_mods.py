"""0.73.61: "Our mods" - a tick per part of zz_trucker_life.scs, one Generate (builds ticked, takes unticked out)."""
import unittest
from unittest import mock

from companion.actions_mods import ModsActionsMixin
from companion import our_mods as om
from companion import settings_store


class S:
    def __init__(self, **kw):
        self.d = kw

    def get(self, k):
        return self.d.get(k)

    def set(self, k, v):
        self.d[k] = v


class App(settings_store.SettingsMixin, ModsActionsMixin):      # 0.74.26: actions_mods
    def __init__(self, present, **kw):
        self.settings = S(**kw)
        self.calls, self.status, self.logs = [], {}, []
        self._present = set(present)
        self.root = mock.MagicMock()

    def _our_mods_present(self):
        return self._present

    def t(self, key, **kw):
        return key

    def _log(self, m):
        self.logs.append(m)

    def feature_status(self, fid, text=None):
        self.status[fid] = text



def _rec(name):
    def f(self, *a, **k):
        self.calls.append((name, a))
    return f


for _n in ("_econ_build", "_traffic_mod_sync", "_parking_mod_sync", "_mod_apply", "_daylight_check", "_uf_action",
           "_cargo_action", "skies_build"):
    setattr(App, _n, _rec(_n))


class OurModsTests(unittest.TestCase):
    def test_first_ticks_follow_what_was_built(self):
        t = om.first_ticks({"seat_preset": "air"}.get, {"zz_trucker_life_physics.scs"})
        self.assertEqual(t["mod_economy"], True)
        self.assertTrue(t["mod_physics"] and t["mod_seat"])
        self.assertFalse(t["mod_rstop"] or t["mod_rain"] or t["mod_used_fleet"])

    def test_generate_builds_ticked_and_takes_unticked_out(self):
        app = App({"zz_trucker_life_lights.scs", "zz_trucker_life_cargo.scs"}, our_mods_v1=True, mod_economy=True,
                  traffic_mod=True, lights_mod=False, cargo_mod=False, sky_on=False)
        removed = []
        with mock.patch("companion.updater.ats_running", return_value=False), \
                mock.patch("companion.mod_bundle.removed", side_effect=lambda m, f: removed.append(f) or True):
            app._bundle_build()
        names = [c[0] for c in app.calls]
        self.assertIn("_econ_build", names)
        self.assertIn("_traffic_mod_sync", names)
        self.assertIn(("_cargo_action", ("cargo_remove",)), app.calls)
        self.assertIn("skies_build", names)                  # off: it removes the skies itself
        self.assertEqual(removed, ["zz_trucker_life_lights.scs"])
        self.assertNotIn("_parking_mod_sync", names)         # not ticked, not built: nothing to do

    def test_ats_running_does_nothing(self):
        app = App(set(), our_mods_v1=True, mod_economy=True)
        with mock.patch("companion.updater.ats_running", return_value=True):
            app._bundle_build()
        self.assertEqual(app.calls, [])

    def test_every_part_has_a_tick_in_the_card_and_a_category(self):
        from companion import settings_schema as ss
        card = ss.by_id()["bundle"]
        self.assertEqual([x.key for x in card.fields], ["s." + key for _p, _f, key, _c in om.PARTS])
        self.assertEqual(ss.category(card), "mods")
        for _p, _f, _k, cardid in om.PARTS:
            self.assertIn(cardid, ss.by_id())


if __name__ == "__main__":
    unittest.main()
