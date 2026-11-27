"""0.74.9: runtime\\TruckerLife.exe - pythonw.exe with our name and icon (exe_brand.py)."""
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from companion import exe_brand as eb

ICO = Path(__file__).resolve().parent / "assets" / "icon.ico"


class ExeBrandTests(unittest.TestCase):
    def test_version_info_is_well_formed(self):
        b = eb.version_info("0.74.9")
        self.assertEqual(struct.unpack_from("<H", b)[0], len(b))
        self.assertIn("ATS Trucker Life".encode("utf-16-le"), b)
        self.assertIn(struct.pack("<I", 0xFEEF04BD), b)

    def test_icon_resources(self):
        images, group = eb.icon_resources(ICO.read_bytes())
        self.assertEqual(struct.unpack_from("<HHH", group), (0, 1, len(images)))
        self.assertEqual(len(group), 6 + 14 * len(images))
        with self.assertRaises(ValueError):
            eb.icon_resources(b"\0\0\2\0\1\0")

    @unittest.skipUnless(sys.platform == "win32", "Windows resources")
    def test_the_copy_runs_and_carries_our_name(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        src = Path(sys.executable).with_name("pythonw.exe")
        if not src.is_file():
            self.skipTest("no pythonw.exe")
        for f in src.parent.glob("python*.dll"):
            shutil.copy2(f, d / f.name)
        shutil.copy2(src, d / "pythonw.exe")
        out = eb.make(d / "pythonw.exe", d / eb.NAME, ICO, "0.74.9")
        self.assertEqual(eb._names(out, eb.RT_GROUP_ICON), [(1, eb.LANG)])
        r = subprocess.run(["powershell", "-NoProfile", "-Command", f"(Get-Item '{out}').VersionInfo.FileDescription"],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.stdout.strip(), eb.DESCRIPTION)


if __name__ == "__main__":
    unittest.main()
