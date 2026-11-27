"""0.73.76: the pre-trip key opens the checklist only on foot; getting out / walking are our legs.
2026-11-07: the quick walk-through is gone; without the Mechanical addon there is no pre-trip."""
import unittest
from types import SimpleNamespace

from companion.duty_ui import DutyMixin


class App(DutyMixin):
    def __init__(self, rw=False, foot=False, walking=False, mech=True):
        self._pretrip = None
        self.duty = SimpleNamespace(config=SimpleNamespace())
        self._mech = mech
        self._walking = walking
        self.calls, self.toasts = [], []
        self._rw, self._foot = rw, foot

    def t(self, key, **kw):
        return key

    def _toast(self, text, *a):
        self.toasts.append(text)

    def _ptf_offer_open(self):
        return False

    def _rw_active(self):
        return self._rw

    def rw_on_foot(self):
        return self._foot

    def _pretrip_start(self):
        self.calls.append("start")

    def _walk_toggle(self, loud):
        self.calls.append("walk")

    def insp_close(self):
        self.calls.append("close")

    def insp_wanted(self):                         # the Mechanical addon (its inspection book) is here
        return self._mech

    def insp_start(self):
        return True


class PretripKeyTests(unittest.TestCase):
    def test_the_key_again_closes_the_list(self):
        app = App(rw=True, foot=True, walking=True)
        app._pretrip = {"foot": True, "done": False}
        app._pretrip_key_press()
        self.assertEqual(app.calls, ["close"])

    def test_our_legs_get_out_first_then_the_list(self):
        app = App(walking=False)
        app._pretrip_key_press()
        self.assertEqual(app.calls, ["walk"])
        app._walking = True
        app._pretrip_key_press()
        self.assertEqual(app.calls, ["walk", "start"])

    def test_without_mechanical_no_pretrip_the_key_only_walks(self):
        # the maintainer 2026-11-07: "Nu face pretrip si gata" - out and back in, never the inspection
        app = App(walking=False, mech=False)
        app._pretrip_key_press()
        self.assertEqual(app.calls, ["walk"])
        self.assertFalse(getattr(app, "_pt_after_out", False))
        app._walking = True
        app._pretrip_key_press()
        self.assertEqual(app.calls, ["walk", "walk"])


if __name__ == "__main__":
    unittest.main()
