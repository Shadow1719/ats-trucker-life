"""0.74.26 (the maintainer: "physics, tyre wear and dirt as free addons"): the two MIT plugins in / out of the game, pinned by
SHA-256, the player's .ini kept (free_addons.py)."""
import hashlib
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from companion import free_addons as fa


def zip_bytes(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


DIRT = zip_bytes({"ets2_truck_dirt-0.1.0-beta/plugins/ets2_truck_dirt.dll": b"MZ",
                  "ets2_truck_dirt-0.1.0-beta/plugins/ets2_truck_dirt.ini": b"[dirt]",
                  "ets2_truck_dirt-0.1.0-beta/plugins/ets2_truck_dirt_premap/ats_base_vehicle.premap": b"P",
                  "ets2_truck_dirt-0.1.0-beta/README.md": b"r",
                  "ets2_truck_dirt-0.1.0-beta/LICENSE.txt": b"MIT"})
TIRE = zip_bytes({"ets2_tire_wear.dll": b"MZ2", "ets2_tire_wear.ini": b"[tire]", "testes/1-uso-normal.ini": b"t",
                  "LICENSE.txt": b"MIT", "THIRD_PARTY_LICENSES.txt": b"minhook"})


class FreePluginTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.plugins, self.data = root / "plugins", root / "data"
        self.plugins.mkdir()
        self.running = False
        pinned = {k: dict(v) for k, v in fa.PLUGINS.items()}
        pinned["truck_dirt"]["sha256"] = hashlib.sha256(DIRT).hexdigest()
        pinned["tire_wear"]["sha256"] = hashlib.sha256(TIRE).hexdigest()
        p = mock.patch.object(fa, "PLUGINS", pinned)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)

    def fp(self, payloads=None):
        payloads = payloads or {"dirt": DIRT, "tire": TIRE}
        fetch = lambda url: payloads["dirt" if "dirt" in url else "tire"]   # noqa: E731
        return fa.FreePlugins(self.plugins, self.data, lambda: self.running, fetch=fetch)

    def test_only_the_plugin_goes_into_the_game(self):
        fp = self.fp()
        fp.install("truck_dirt")
        fp.install("tire_wear")
        names = sorted(p.relative_to(self.plugins).as_posix() for p in self.plugins.rglob("*") if p.is_file())
        self.assertEqual(names, ["ets2_tire_wear.dll", "ets2_tire_wear.ini", "ets2_truck_dirt.dll", "ets2_truck_dirt.ini",
                                 "ets2_truck_dirt_premap/ats_base_vehicle.premap", fa.MARK])
        self.assertEqual(fp.state("truck_dirt"), "installed")
        self.assertTrue((self.data / "components" / "tire_wear" / "LICENSE.txt").is_file())   # the credits, not in the game

    def test_the_players_ini_stays_and_off_takes_it_all_out(self):
        fp = self.fp()
        fp.install("tire_wear")
        (self.plugins / "ets2_tire_wear.ini").write_bytes(b"[mine]")
        fp.install("tire_wear")
        self.assertEqual((self.plugins / "ets2_tire_wear.ini").read_bytes(), b"[mine]")
        fp.remove("tire_wear")
        self.assertFalse((self.plugins / "ets2_tire_wear.dll").exists())
        self.assertEqual(fp.state("tire_wear"), "missing")
        self.assertEqual(fp.todo({"tire_wear": False}), [])

    def test_another_file_is_refused(self):
        fp = self.fp({"dirt": DIRT + b"x", "tire": TIRE})
        with self.assertRaises(RuntimeError):
            fp.install("truck_dirt")
        self.assertFalse((self.plugins / "ets2_truck_dirt.dll").exists())

    def test_never_while_the_game_runs(self):
        self.running = True
        with self.assertRaises(RuntimeError):
            self.fp().install("truck_dirt")
        self.assertEqual(self.fp().todo({"truck_dirt": True, "tire_wear": False}), [("truck_dirt", True)])

    def test_the_tab_lists_the_free_plugins(self):
        # 0.74.26 (the maintainer 2026-11-03): MotionCab an addon too, like Tyre wear and Truck dirt
        self.assertEqual([f[0] for f in fa.FREE], ["brakes", "tire_wear", "truck_dirt", "motioncab"])

    def test_the_catalog_shows_every_addon(self):
        # the maintainer 2026-11-02: "every addon visible in the Addons tab - install the free ones, buy the paid ones"
        from companion.addon_catalog import CATALOG
        ids = [c["id"] for c in CATALOG]
        self.assertEqual(len(ids), len(set(ids)))
        # 0.76.1: Brakes & weight is the Physics row (one addon), not a row of its own
        self.assertTrue({f[0] for f in fa.FREE} - {"brakes"} <= {c["id"] for c in CATALOG if c["kind"] == "free" and c["ready"]})
        self.assertIn("physics", ids)
        self.assertEqual({c["id"] for c in CATALOG if c["kind"] == "paid" and not c.get("test")},
                         {"needs", "mechanical", "cb", "law"})        # + the dev app's licence test row (licences.py)
        self.assertNotIn("fleet", ids)                                   # the maintainer: Fleet stays out for now
        for c in CATALOG:
            if not c["ready"]:
                self.assertTrue(c["name"] and c["description"], c["id"])


if __name__ == "__main__":
    unittest.main()
