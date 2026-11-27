"""0.78.0: windows_crashes.txt keeps only our exes' crash fields - never a path, a report id or another program."""
import unittest

from companion import host

RAW = "\n".join([
    "2026-11-06 14:47:47|amtrucks.exe|1.61.3.18|spf-framework.dll|1.2.7.0|c0000409|0x00000000004173e1",
    "2026-11-06 14:40:00|chrome.exe|130.0|chrome.dll|130.0|c0000005|0x1",                      # another program
    "2026-11-06 14:41:00|amtrucks.exe|1.61.3.18|C:\\Users\\the maintainer\\x.dll|1|c0000005|0x2",   # a path
    "2026-11-06 14:42:00|TruckerLife.exe|0.77.0|python314.dll|3.14|c0000005|0x3|extra",       # an 8th field
    "2026-11-06 14:43:00|TruckerLife.exe|0.77.0|23c1fde3-fb6f-4a6b-a4ab-3e9be5292289-long-report-id|1|c0000005|0x4",
    "2026-11-06 14:44:00|TruckerLife.exe|0.77.0|python314.dll|3.14.0|c0000005|0x0000000000012345",
])


class WindowsCrashesTests(unittest.TestCase):
    def test_only_our_exes_and_plain_fields(self):
        lines = host.crash_lines(RAW)
        self.assertEqual(len(lines), 2)
        self.assertIn("amtrucks.exe 1.61.3.18  module spf-framework.dll 1.2.7.0  code c0000409", lines[0])
        self.assertIn("TruckerLife.exe 0.77.0  module python314.dll", lines[1])
        joined = "\n".join(lines)
        for bad in ("chrome", "Users", "the maintainer", "\\", "23c1fde3"):
            self.assertNotIn(bad, joined)

    def test_the_text_and_a_failure(self):
        t = host.windows_crashes(run=lambda ps: RAW)
        self.assertTrue(t.startswith("Crashes of amtrucks.exe"))
        self.assertIn("spf-framework.dll", t)
        self.assertIn("none", host.windows_crashes(run=lambda ps: ""))

        def boom(ps):
            raise OSError("no powershell")
        self.assertEqual(host.windows_crashes(run=boom), "not read: OSError\n")

    def test_the_query_names_only_our_exes(self):
        seen = []
        host.windows_crashes(run=lambda ps: seen.append(ps) or "")
        self.assertIn("Id=1000", seen[0])
        self.assertIn("'amtrucks.exe','eurotrucks2.exe','TruckerLife.exe'", seen[0])


if __name__ == "__main__":
    unittest.main()
