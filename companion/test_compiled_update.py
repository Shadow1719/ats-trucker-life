"""0.74.25.49: updates for the compiled (Nuitka) build - compiled_update.py, the updater's compiled branch, the
publisher's --compiled."""
import hashlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from companion import compiled_update as cu
from companion import updater

ROOT = Path(__file__).resolve().parents[1]


def _zip(files: dict) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, d in files.items():
            z.writestr(n, d)
    return b.getvalue()


class StageTests(unittest.TestCase):
    def test_stage_with_and_without_assets_and_no_path_tricks(self):
        with tempfile.TemporaryDirectory() as td:
            dist = Path(td) / "app.dist"
            (dist / "companion" / "assets").mkdir(parents=True)
            new, n = cu.stage(dist, _zip({"ade_launcher.exe": b"exe", "tl_version.txt": "0.74.25.99",
                                          "../evil.txt": b"x"}))
            self.assertEqual(new, dist.with_name("app.dist.new"))
            self.assertEqual(n, 2)
            self.assertFalse((Path(td) / "evil.txt").exists())
            self.assertFalse((new / "companion" / "assets").exists())          # assets kept from the old dist
            new, n = cu.stage(dist, _zip({"ade_launcher.exe": b"exe"}), _zip({"a.wav": b"w", cu.ASSETS_MARK: "abc"}))
            self.assertEqual((new / "companion" / "assets" / "a.wav").read_bytes(), b"w")
            self.assertEqual(cu.local_assets_hash(new), "abc")

    def test_verify_and_assets_hash(self):
        cu.verify(b"x", hashlib.sha256(b"x").hexdigest())
        with self.assertRaises(RuntimeError):
            cu.verify(b"x", "0" * 64)
        with self.assertRaises(RuntimeError):
            cu.verify(b"x", None)
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "a").write_bytes(b"1")
            h1 = cu.assets_hash(Path(td))
            (Path(td) / cu.ASSETS_MARK).write_text(h1)
            self.assertEqual(cu.assets_hash(Path(td)), h1)                     # the mark itself does not count
            (Path(td) / "a").write_bytes(b"2")
            self.assertNotEqual(cu.assets_hash(Path(td)), h1)


@unittest.skipUnless(sys.platform == "win32", "the swap script is a Windows .cmd")
class SwapScriptTests(unittest.TestCase):
    def run_swap(self, td, new_has_assets: bool, fail_new: bool = False):
        dist = Path(td) / "app.dist"
        (dist / "companion" / "assets").mkdir(parents=True)
        (dist / "companion" / "assets" / "big.wav").write_bytes(b"old assets")
        (dist / "old.txt").write_text("old")
        new = Path(td) / "app.dist.new"
        if not fail_new:
            new.mkdir()
            (new / "new.txt").write_text("new")
            shutil.copy2(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "hostname.exe", new / "app.exe")   # a program that ends at once (a .cmd opened a cmd /K window that stayed open)
            if new_has_assets:
                (new / "companion" / "assets").mkdir(parents=True)
                (new / "companion" / "assets" / "big.wav").write_bytes(b"new assets")
        script = cu.write_swap(Path(td), dist, new, "app.exe", 999999)   # a pid that is not running
        subprocess.run(["cmd", "/c", str(script)], capture_output=True, timeout=60)
        return dist

    def test_the_folders_swap_and_the_assets_come_along(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            dist = self.run_swap(td, new_has_assets=False)
            self.assertTrue((dist / "new.txt").is_file())
            self.assertFalse((dist / "old.txt").exists())
            self.assertEqual((dist / "companion" / "assets" / "big.wav").read_bytes(), b"old assets")
            self.assertFalse(dist.with_name("app.dist.old").exists())

    def test_new_assets_win(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            dist = self.run_swap(td, new_has_assets=True)
            self.assertEqual((dist / "companion" / "assets" / "big.wav").read_bytes(), b"new assets")

    def test_it_waits_while_the_app_still_holds_its_folder(self):
        """0.74.25.88: the move is the wait - a process running from the folder blocks it until it ends, and a
        detached run (as the app starts it) finishes on its own, no console tool left hanging."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:     # the started "app" may still sit in td
            dist = Path(td) / "app.dist"
            dist.mkdir()
            (dist / "old.txt").write_text("old")
            new = Path(td) / "app.dist.new"
            new.mkdir()
            shutil.copy2(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "hostname.exe", new / "app.exe")   # a program that ends at once (a .cmd opened a cmd /K window that stayed open)
            holder = subprocess.Popen(["ping", "-n", "4", "127.0.0.1"], cwd=str(dist),     # ~3 s inside the folder
                                      stdout=subprocess.DEVNULL, creationflags=0x08000000)
            script = cu.write_swap(Path(td), dist, new, "app.exe", holder.pid)
            swap = subprocess.Popen(["cmd", "/c", str(script)], creationflags=0x08000000, cwd=td,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(1)
            self.assertTrue((dist / "old.txt").is_file())                     # still waiting
            holder.wait(timeout=20)
            self.assertEqual(swap.wait(timeout=30), 0)
            self.assertTrue((dist / "app.exe").is_file())
            self.assertFalse((dist / "old.txt").exists())

    def test_a_failed_swap_puts_the_old_dist_back(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            dist = self.run_swap(td, new_has_assets=False, fail_new=True)     # nothing staged: the move fails
            self.assertTrue((dist / "old.txt").is_file())
            self.assertEqual((dist / "companion" / "assets" / "big.wav").read_bytes(), b"old assets")


class UpdaterTests(unittest.TestCase):
    def test_test_channel_names_the_compiled_files(self):
        with tempfile.TemporaryDirectory() as td:
            up = Path(td)
            (up / "0.74.25.99").mkdir()
            (up / "0.74.25.99" / "app.zip").write_bytes(b"z")
            (up / "0.74.25.99" / "compiled.json").write_text(json.dumps(
                {"zip": "compiled.zip", "sha256": "s", "assets": "h", "assets_zip": "../assets/assets-h.zip"}))
            (up / "latest.json").write_text(json.dumps({"version": "0.74.25.99", "zip": "app.zip"}))
            u = updater.Updater(Path(td), Path(td) / "data", "0.74.25.1", local_dir=up)
            rel = u.latest()
            self.assertTrue(rel["compiled"]["zip"].endswith("compiled.zip"))
            self.assertTrue(rel["compiled"]["assets_zip"].endswith("assets-h.zip"))

    def test_a_compiled_build_installs_through_the_swap(self):
        with tempfile.TemporaryDirectory() as td:
            dist = Path(td) / "app.dist"
            (dist / "companion" / "assets").mkdir(parents=True)
            (dist / "companion" / "assets" / cu.ASSETS_MARK).write_text("same")
            data = _zip({"ade_launcher.exe": b"exe", "tl_version.txt": "0.74.25.99"})
            u = updater.Updater.__new__(updater.Updater)
            u.data_dir = Path(td)
            u.fetch = lambda url, token, accept: data
            u.game_running = lambda: False
            u.install_packs = lambda packs, token: []
            u._install_probe = lambda rel, token, stamp: None
            rel = {"version": "0.74.25.99", "compiled": {"zip": "c", "sha256": hashlib.sha256(data).hexdigest(),
                                                         "assets": "same", "assets_zip": "a"}}
            with mock.patch.object(sys, "frozen", True, create=True), \
                    mock.patch.object(sys, "executable", str(dist / "ade_launcher.exe")):
                res = u.install(rel)
            self.assertEqual(res["assets"], "kept")                           # the same assets: not downloaded
            self.assertTrue((dist.with_name("app.dist.new") / "tl_version.txt").is_file())
            self.assertTrue(Path(res["swap"]).is_file())


class PublisherTests(unittest.TestCase):
    def test_compiled_zip_without_assets_and_the_assets_once(self):
        spec = importlib.util.spec_from_file_location("publish_test", ROOT / "tools" / "deploy" / "publish_test.py")
        pt = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(pt)
        with tempfile.TemporaryDirectory() as td:
            dist = Path(td) / "ade_launcher.dist"
            (dist / "companion" / "assets").mkdir(parents=True)
            (dist / "ade_launcher.exe").write_bytes(b"exe")
            (dist / "companion" / "assets" / "a.wav").write_bytes(b"w")
            updates, d = Path(td) / "updates", Path(td) / "updates" / "0.74.25.99"
            d.mkdir(parents=True)
            info = pt.publish_compiled(dist, updates, d, "0.74.25.99")
            with zipfile.ZipFile(d / "compiled.zip") as z:
                names = z.namelist()
                self.assertEqual(z.read("tl_version.txt").decode(), "0.74.25.99")
            self.assertIn("ade_launcher.exe", names)
            self.assertFalse(any(n.startswith("companion/assets/") for n in names))
            with zipfile.ZipFile(updates / "assets" / f"assets-{info['assets']}.zip") as z:
                self.assertEqual(z.read(cu.ASSETS_MARK).decode(), info["assets"])
            self.assertEqual(json.loads((d / "compiled.json").read_text())["sha256"],
                             hashlib.sha256((d / "compiled.zip").read_bytes()).hexdigest())


if __name__ == "__main__":
    unittest.main()
