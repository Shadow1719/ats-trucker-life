"""2026-11-09: the pre-trip clipboard as a picture: the form on its sheet, the light, the trigger at the wheel."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from companion import clip_form, inspect_ui, probe_dashboard
from companion.core_src import core_source   # 2026-11-10: the core with its cut-out blocks

ROOT = Path(__file__).resolve().parents[1]
ROWS = [{"label": "Front: lights, wipers", "state": 1, "note": "6h"}, {"label": "Steer tire (left)", "state": 2, "note": "defect"},
        {"label": "Rear: lights, plate", "state": 0, "note": ""}]


class FormTests(unittest.TestCase):
    def test_the_layers_are_there_and_the_sheet_has_four_corners(self):
        d = ROOT / "companion" / "assets" / "needs"
        for n in ("cloth", "skin", "wood", "metal", "paper", "glow"):
            self.assertTrue((d / f"insp_clip_{n}.png").is_file(), n)
        self.assertEqual(len(json.loads((d / "insp_clip.json").read_text(encoding="utf-8"))["sheet"]), 4)

    def test_render_prints_on_the_sheet_only(self):
        with tempfile.TemporaryDirectory() as t:
            out = Path(t) / "form.png"
            self.assertTrue(clip_form.render(ROWS, out, "Volvo VNL 860", "Wed 05:19"))
            got, paper = Image.open(out).convert("RGBA"), Image.open(ROOT / "companion/assets/needs/insp_clip_paper.png").convert("RGBA")
            self.assertEqual(got.size, paper.size)
            self.assertLessEqual(abs(got.getchannel("A").getextrema()[1] - paper.getchannel("A").getextrema()[1]), 1)
            self.assertNotEqual(got.tobytes(), paper.tobytes())          # something was printed
            with mock.patch("companion.clip_form.res.find", side_effect=OSError):
                self.assertFalse(clip_form.render(ROWS, out))

    def test_many_lines_still_fit(self):
        img = clip_form.draw_form([{"label": f"Line {i}", "state": 1, "note": ""} for i in range(30)])
        self.assertEqual(img.size, (clip_form.W, clip_form.H))

    def test_the_light_follows_the_clock_and_the_weather(self):
        self.assertEqual(clip_form.ambient(12 * 60), 1.0)
        self.assertEqual(clip_form.ambient(23 * 60), 0.12)
        self.assertTrue(0.12 < clip_form.ambient(6.5 * 60) < 1.0)
        self.assertEqual(clip_form.ambient(12 * 60, True), 0.75)
        self.assertEqual(clip_form.ambient(None), 1.0)


class App(inspect_ui.InspectMixin):
    def __init__(self):
        self.settings = {"insp_auto_start": False}
        self.duty = mock.Mock()
        self.duty.config.enabled = self.duty.config.pretrip_enabled = True
        self.duty.pretrip_today.return_value = False
        self.logs, self.started = [], 0
        self._walking = True

    def insp_wanted(self):
        return True

    def _pretrip_start(self):
        self.started += 1

    def _log(self, s):
        self.logs.append(s)

    def t(self, k, **kw):
        return k


class WheelTests(unittest.TestCase):
    def setUp(self):
        self.sent = []
        for p in (mock.patch.object(probe_dashboard, "send_command", side_effect=lambda l: self.sent.append(l) or True),
                  mock.patch.dict(probe_dashboard.state, {"data": {"game.time": 600}})):
            p.start()
            self.addCleanup(p.stop)

    def tick(self, app, at):
        with mock.patch.object(app, "_insp_last", return_value={"at": at}):
            app._insp_prompt_tick()

    def test_only_at_the_wheel_and_f_starts_it(self):
        app = App()
        self.tick(app, 0)
        self.assertFalse(app.pretrip_wheel_open())
        self.assertEqual(self.sent, [])
        self.tick(app, 1)
        self.assertTrue(app.pretrip_wheel_open())
        self.assertEqual(self.sent, ["PROMPT F\tinsp_prompt\t10"])
        app.pretrip_wheel_press()
        self.assertEqual(app.started, 1)

    def test_no_prompt_with_a_pre_trip_today_and_it_goes_away(self):
        app = App()
        self.tick(app, 1)
        self.tick(app, 0)
        self.assertEqual(self.sent[-1], "PROMPT clear")
        app.duty.pretrip_today.return_value = True
        self.sent.clear()
        self.tick(app, 1)
        self.assertEqual(self.sent, [])


class CoreTests(unittest.TestCase):
    def test_the_mouse_on_foot(self):
        src = core_source()
        for part in ("VK_MBUTTON", "VK_LBUTTON", "VK_RBUTTON", "Cam_SetFreeFov(g_zoom_base * g_zoom_k)", "walk_mouse_reset();"):
            self.assertIn(part, src)
        ins = (ROOT / "tools" / "spf-probe" / "inspect.hpp").read_text(encoding="utf-8")
        self.assertIn("if (g_clip_hidden.load()) return true;", ins)
        self.assertIn("sway_frame(s_sway, s, &ox, &oy);", ins)        # "un pic de greutate": it lags, it rocks


if __name__ == "__main__":
    unittest.main()
