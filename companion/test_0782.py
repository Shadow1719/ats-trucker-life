"""0.78.2: tier switches come back; Our mods' Generate in Base; the prompt look; the core's hold and look limits."""
import unittest
from pathlib import Path

from companion import tiers
from companion.core_src import core_source   # 2026-11-10: the core with its cut-out blocks

ROOT = Path(__file__).resolve().parent
CORE = ROOT.parent / "tools" / "spf-probe"


class Store(dict):
    def get(self, k, d=None):
        return dict.get(self, k, d)

    def set(self, k, v):
        self[k] = v


class TierSwitchesComeBack(unittest.TestCase):
    def test_held_off_then_back(self):
        st = Store({"s.radial_on": True, "s.pump_on": True})
        orig = (tiers._owner_here, tiers.BASE_OFF, tiers.LOCKED_KEYS)
        try:
            tiers.LOCKED_KEYS = {}
            tiers.BASE_OFF = ("s.radial_on", "s.pump_on")
            tiers._owner_here = lambda k: False                 # the needs addon not loaded yet
            off = tiers.enforce(st, [], edition="base")
            self.assertEqual(sorted(off), ["s.pump_on", "s.radial_on"])
            self.assertFalse(st["s.radial_on"])
            tiers._owner_here = lambda k: k == "s.radial_on"    # now it is here
            tiers.enforce(st, [], edition="base")
            self.assertTrue(st["s.radial_on"])                  # as it was
            self.assertFalse(st["s.pump_on"])                   # still held
            self.assertEqual(st["s.tier_saved"], {"s.pump_on": True})
        finally:
            tiers._owner_here, tiers.BASE_OFF, tiers.LOCKED_KEYS = orig


class BaseAndCore(unittest.TestCase):
    def test_our_mods_has_its_buttons_in_base(self):
        from companion.modules import BASE_ACTIONS
        self.assertIn(("bundle_build", "bundle_build"), BASE_ACTIONS["bundle"])

    def test_prompt_look_setting(self):
        from companion import settings_schema as ss
        general = next(f for f in ss.features() if f.id == "general")
        self.assertIn("s.prompt_style", [x.key for x in general.fields])

    def test_core(self):
        src = core_source()
        self.assertIn('g_vin->Virt_AddButton(g_vdev, "parkingbrake"', src)
        self.assertIn("g_hold_skipped = hold_parking_brake();", src)
        self.assertIn("const float m = 200.0f;", src)          # 2026-11-09: 200 both ways + the head wrapped (free turning)
        self.assertIn("hy - std::copysign(6.2831853f, hy)", (CORE / "cab_stand.hpp").read_text(encoding="utf-8"))   # moved 2026-11-10
        p = (CORE / "prompt.hpp").read_text(encoding="utf-8")
        for f in ("inline void draw_split(", "inline void draw_strip(", "inline std::atomic<int> g_style{3};"):
            self.assertIn(f, p)


if __name__ == "__main__":
    unittest.main()
