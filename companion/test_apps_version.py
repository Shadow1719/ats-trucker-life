"""2026-11-05: Windows > Apps shows the version the app runs (the update swaps the folder, the entry kept .72), and the
Base build ships the players' README, not the private repo's first-day one."""
import unittest
from pathlib import Path

from companion import compiled_update as cu


class FakeKey:
    def __init__(self, reg, path):
        self.reg, self.path = reg, path

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeWinreg:
    HKEY_CURRENT_USER = "HKCU"
    KEY_READ, KEY_SET_VALUE, REG_SZ = 1, 2, 1

    def __init__(self, entries):
        self.entries = entries              # {subkey: {value: data}}

    def OpenKey(self, root, path, *a):
        if isinstance(root, FakeKey):
            if path not in self.entries:
                raise OSError(path)
            return FakeKey(self, path)
        return FakeKey(self, None)

    def EnumKey(self, key, i):
        names = sorted(self.entries)
        if i >= len(names):
            raise OSError("no more")
        return names[i]

    def QueryValueEx(self, key, name):
        try:
            return self.entries[key.path][name], 1
        except KeyError:
            raise OSError(name) from None

    def SetValueEx(self, key, name, _r, _t, value):
        self.entries[key.path][name] = value


class AppsVersionTests(unittest.TestCase):
    def test_only_our_entry_gets_the_version(self):
        here = str(Path("C:/Users/x/AppData/Local/Programs/Trucker Life").resolve())
        reg = FakeWinreg({"{9C3E}_is1": {"InstallLocation": here + "\\", "DisplayVersion": "0.74.25.72"},
                          "Other": {"InstallLocation": "C:/Program Files/Other", "DisplayVersion": "1.0"}})
        self.assertTrue(cu.sync_apps_version(Path(here), "0.74.25.90", winreg=reg))
        self.assertEqual(reg.entries["{9C3E}_is1"]["DisplayVersion"], "0.74.25.90")
        self.assertEqual(reg.entries["Other"]["DisplayVersion"], "1.0")
        self.assertFalse(cu.sync_apps_version(Path(here), "0.74.25.90", winreg=reg))      # already right

    def test_no_entry_changes_nothing(self):
        reg = FakeWinreg({"Other": {"InstallLocation": "C:/elsewhere", "DisplayVersion": "1.0"}})
        self.assertFalse(cu.sync_apps_version(Path("C:/nowhere"), "1", winreg=reg))


class RenameTests(unittest.TestCase):
    """2026-11-05 (the maintainer): TruckerLifeBase.exe -> TruckerLife.exe, without breaking an update from the old name."""

    def test_the_update_starts_the_exe_the_new_folder_holds(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            new = Path(td)
            self.assertEqual(cu.main_exe(new, "TruckerLifeBase.exe"), "TruckerLifeBase.exe")   # nothing: as before
            (new / "TruckerLifeBase.exe").write_bytes(b"x")
            self.assertEqual(cu.main_exe(new, "x.exe"), "TruckerLifeBase.exe")
            (new / "TruckerLife.exe").write_bytes(b"x")
            self.assertEqual(cu.main_exe(new, "TruckerLifeBase.exe"), "TruckerLife.exe")       # the new name wins
            script = cu.swap_script(Path(td) / "dist", new, cu.main_exe(new, "TruckerLifeBase.exe"), 1)
            self.assertIn("TruckerLife.exe", script)
            self.assertNotIn("TruckerLifeBase.exe", script)

    def test_the_apps_icon_follows_the_new_name(self):
        here = str(Path("C:/Users/x/AppData/Local/Programs/Trucker Life").resolve())
        reg = FakeWinreg({"{9C3E}_is1": {"InstallLocation": here, "DisplayVersion": "0.74.25.92",
                                         "DisplayIcon": here + r"\TruckerLifeBase.exe"}})
        self.assertTrue(cu.sync_apps_version(Path(here), "0.74.25.92", winreg=reg, exe="TruckerLife.exe"))
        self.assertTrue(reg.entries["{9C3E}_is1"]["DisplayIcon"].endswith("TruckerLife.exe"))
        self.assertFalse(cu.sync_apps_version(Path(here), "0.74.25.92", winreg=reg, exe="TruckerLife.exe"))


class ReadmeTests(unittest.TestCase):
    def test_base_ships_the_players_readme(self):
        import sys
        root = Path(__file__).resolve().parents[1]
        sys.path.insert(0, str(root / "tools" / "deploy"))
        import base_build
        self.assertEqual(base_build.ROOT_FILES.get("docs/BASE_README.md"), "README.md")
        text = (root / "docs" / "BASE_README.md").read_text(encoding="utf-8")
        self.assertIn("# Trucker Life", text)
        self.assertNotIn("Driver Expenses", text)
        self.assertIn("GPL-3.0", text)
        self.assertNotIn("closed-source software", text)


if __name__ == "__main__":
    unittest.main()
