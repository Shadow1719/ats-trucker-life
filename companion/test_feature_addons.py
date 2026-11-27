"""0.74.26 (docs/FRAMEWORK.md; the maintainer 2026-11-03: "everything an addon - take out what you don't want"): the free
addons that run are the ones present and on; the app class is the host + their mixins; a folder that does not check
out is never loaded."""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

from companion import addons, ed25519, feature_addons as fa, modules


class FeatureAddonsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        old = modules.ACTIVE
        self.addCleanup(setattr, modules, "ACTIVE", old)

    def test_every_free_addon_is_on_until_switched_off(self):
        on = fa.prepare(self.data)
        removable = {m.id for m in modules.MODULES if m.removable}
        self.assertEqual(on, removable)                       # a source copy has every one of them
        fa.set_on(self.data, "radio", False)
        self.assertNotIn("radio", fa.prepare(self.data))
        self.assertNotIn("radio", modules.ACTIVE)
        self.assertNotIn("radio", {m.id for m in modules.edition_modules("base")})
        self.assertIn("weather", {m.id for m in modules.edition_modules("base")})

    def test_the_app_class_has_only_the_mixins_of_the_addons_on(self):
        from companion.base_app import BaseApp
        cls = fa.compose(BaseApp, {"weather", "physics"})
        self.assertTrue(hasattr(cls, "_live_tick") and hasattr(cls, "_physics_tick"))
        self.assertFalse(hasattr(cls, "_radio_tick") or hasattr(cls, "_phone_tick") or hasattr(cls, "door_key_press"))
        self.assertEqual(cls.ADDONS_ON, ("physics", "weather"))
        self.assertFalse(hasattr(BaseApp, "_live_tick"))     # the host itself has none of them

    def test_the_addons_tab_switches_them_for_the_next_start(self):
        from companion.addon_catalog import CATALOG
        from companion.addons_ui import AddonsMixin

        class Tab(AddonsMixin):
            data_dir = self.data
            logs = []
            def free_list(self):
                from companion.free_addons import FREE
                return [{"id": i, "name": n, "by": b, "description": t, "on": False, "status": ""} for i, n, b, t in FREE]
            def _log(self, m): self.logs.append(m)
        tab = Tab()
        self.assertEqual(tab._module_ids(), set())            # the dev app (ACTIVE not decided): no such rows
        self.assertFalse([r for r in tab.catalog_list() if r.get("module")])
        fa.prepare(self.data)
        rows = {r["id"]: r for r in tab.catalog_list() if r.get("module")}
        self.assertEqual(set(rows), {c["id"] for c in CATALOG if c.get("module")})
        self.assertTrue(rows["radio"]["on"] and not rows["radio"]["status"])
        tab.addon_cmd({"what": "module", "id": "radio", "on": False})
        self.assertFalse(fa.is_on(self.data, "radio"))
        row = next(r for r in tab.catalog_list() if r["id"] == "radio")
        self.assertEqual((row["on"], row["status"]), (False, "applied at the next start"))
        self.assertTrue(tab._addons_pending)
        self.assertTrue({c["id"] for c in CATALOG if c.get("module")} <= {m.id for m in modules.MODULES if m.removable})

    def test_the_core_hears_once_per_connection_that_the_phone_is_off(self):
        from companion import probe_dashboard
        sent, app = [], type("A", (), {})()
        old = dict(probe_dashboard.state)
        self.addCleanup(lambda: (probe_dashboard.state.clear(), probe_dashboard.state.update(old)))
        modules.ACTIVE = {"weather", "radio"}
        probe_dashboard.state["connected"] = True
        fa.core_off_tick(app, sent.append)
        fa.core_off_tick(app, sent.append)
        sent[:] = [s for s in sent if not s.startswith("APPDIR ")]   # 2026-11-05: app_dir_tick has its own test
        self.assertEqual(sent, ["HUDCFG 0 3 1 1.00 0"])
        probe_dashboard.state["connected"] = False
        fa.core_off_tick(app, sent.append)
        probe_dashboard.state["connected"] = True
        fa.core_off_tick(app, sent.append)                     # a new game connection: told again
        sent[:] = [s for s in sent if not s.startswith("APPDIR ")]
        self.assertEqual(len(sent), 2)
        modules.ACTIVE = None                                  # the dev app: never
        fa.core_off_tick(type("B", (), {})(), sent.append)
        sent[:] = [s for s in sent if not s.startswith("APPDIR ")]
        self.assertEqual(len(sent), 2)

    def test_better_together_names_real_addons_and_what_is_missing(self):
        # the maintainer 2026-11-03: "what you get with x+y+z - we know what works together, the players don't"
        from companion.addon_catalog import CATALOG, COMBOS, REQUIRES
        from companion.addons_ui import combos, image_of
        ids = {c["id"] for c in CATALOG}
        for c in COMBOS:
            self.assertTrue(set(c["with"]) <= ids and len(c["with"]) >= 2 and c["gives"], c)
        self.assertTrue(all(set(v) <= ids for v in REQUIRES.values()))
        rows = [{"id": "phone", "name": "Phone", "on": True}, {"id": "weather", "name": "Live weather & map", "on": False}]
        got = {tuple(w["id"] for w in c["with"]): c for c in combos(rows)}
        self.assertFalse(got[("phone", "weather")]["active"])
        self.assertTrue(got[("phone", "radio")]["active"])     # no row (the dev app has it always): on
        self.assertEqual(image_of("zz_none"), "")

    def test_based_on_real_life_names_its_sources_and_opens_only_them(self):
        # the maintainer 2026-11-03: "every addon built on documented research says so - why, where the numbers come from"
        from unittest import mock
        from companion.addon_catalog import BASIS, CATALOG
        from companion.addons_ui import AddonsMixin
        ids = {c["id"] for c in CATALOG}
        for aid, b in BASIS.items():
            self.assertIn(aid, ids)
            self.assertTrue(b["why"] and b["sources"])
            for label, url in b["sources"]:
                self.assertTrue(label and (url == "" or url.startswith("https://")), (aid, label))

        class Tab(AddonsMixin):
            data_dir = self.data
            def _log(self, m): pass
        with mock.patch("webbrowser.open") as wb:
            Tab().addon_cmd({"what": "source", "id": "tacho", "i": 0})
            Tab().addon_cmd({"what": "source", "id": "tacho", "i": 99})              # no such source: nothing
            Tab().addon_cmd({"what": "source", "id": "radio", "i": 1})               # no link: nothing
            Tab().addon_cmd({"what": "source", "id": "x", "url": "https://evil"})   # a URL from the page: never
        wb.assert_called_once_with(BASIS["tacho"]["sources"][0][1])

    def test_a_switched_off_addon_keeps_its_switches(self):
        from companion import tiers
        modules.ACTIVE = set()
        self.assertFalse(tiers.locked("radio", "base"))      # absent, not locked: its values stay as they were

    def test_a_module_addon_folder_loads_only_when_every_file_checks_out(self):
        seed = bytes(range(32))
        pub = ed25519.public_key(seed)
        folder = addons.addons_dir(self.data) / "weather"
        (folder / "companion").mkdir(parents=True)
        code = b"X = 1\n"
        (folder / "companion" / "zz_test_addon_mod.py").write_bytes(code)
        man = json.dumps({"format": 1, "id": "weather", "name": "Live weather & map", "version": "1", "kind": "module",
                          "files": {"companion/zz_test_addon_mod.py": hashlib.sha256(code).hexdigest()}}).encode()
        (folder / addons.MANIFEST).write_bytes(man)
        (folder / addons.SIGNATURE).write_text(ed25519.sign(seed, man).hex(), "ascii")
        self.assertEqual(fa.folders(self.data, public=pub), {"weather": folder})
        (folder / "companion" / "zz_test_addon_mod.py").write_bytes(b"X = 2\n")      # changed after signing
        notes = []
        self.assertEqual(fa.folders(self.data, public=pub, log=notes.append), {})
        self.assertTrue(notes and "do not match" in notes[0])

    def test_a_loaded_folder_serves_its_modules(self):
        # SEC-03 (audit 2026-11): only a signed folder's listed files are served
        from companion.test_audit_sec_addons import PUB, signed_folder
        signed_folder(self.data, "x", {"companion/zz_from_addon.py": b"VALUE = 7\n"})
        orig = fa.checked
        fa.checked = lambda data, extra=(), public=None, log=lambda m: None: orig(data, extra, PUB, log)
        try:
            fa.prepare(self.data)
            import importlib
            importlib.invalidate_caches()
            self.assertEqual(importlib.import_module("companion.zz_from_addon").VALUE, 7)
        finally:
            fa.checked = orig
            sys.modules.pop("companion.zz_from_addon", None)
            fa.FINDER.modules.pop("zz_from_addon", None)
            for d in list(fa.FINDER.dirs):
                if str(d).startswith(str(self.data)):
                    fa.FINDER.dirs.remove(d)

    def test_requires_resolve_until_stable(self):
        # FW-14: A -> B -> C with C missing drops A and B
        from companion import modules
        saved = {i: modules.BY_ID[i].requires for i in modules.BY_ID}
        ids = [m.id for m in modules.MODULES if m.removable][:3]
        try:
            a, b, c = ids
            object.__setattr__(modules.BY_ID[a], "requires", (b,))
            object.__setattr__(modules.BY_ID[b], "requires", (c,))
            self.assertEqual(fa._with_requires({a, b}), set())
            self.assertEqual(fa._with_requires({a, b, c}), {a, b, c})
        finally:
            for i, r in saved.items():
                object.__setattr__(modules.BY_ID[i], "requires", r)

class NestedFinderTests(unittest.TestCase):
    def test_a_sub_package_module_from_an_addon_folder(self):
        """2026-11-04 (step 4): companion.<package>.<name> (the needs addon's save parser), SHA-256 checked."""
        import hashlib
        import importlib
        import sys
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            pkg = Path(td) / "companion" / "zz_sub_pkg"
            pkg.mkdir(parents=True)
            src = b"VALUE = 42\n"
            (pkg / "inner.py").write_bytes(src)
            finder = fa.AddonFinder()
            finder.add(Path(td), {"companion/zz_sub_pkg/inner.py": hashlib.sha256(src).hexdigest()})
            sys.meta_path.append(finder)
            try:
                mod = importlib.import_module("companion.zz_sub_pkg.inner")
                self.assertEqual(mod.VALUE, 42)
                (pkg / "inner.py").write_bytes(b"VALUE = 666\n")          # changed after the check: refused
                for n in ("companion.zz_sub_pkg.inner", "companion.zz_sub_pkg"):
                    sys.modules.pop(n, None)
                with self.assertRaises(Exception):
                    importlib.import_module("companion.zz_sub_pkg.inner")
            finally:
                sys.meta_path.remove(finder)
                for n in ("companion.zz_sub_pkg.inner", "companion.zz_sub_pkg"):
                    sys.modules.pop(n, None)


if __name__ == "__main__":
    unittest.main()
