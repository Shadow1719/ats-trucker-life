import io
import tempfile
import time
import unittest
from pathlib import Path

from PIL import Image

from companion.radio_logo import RadioLogos


def png(w, h):
    b = io.BytesIO()
    Image.new("RGB", (w, h), (200, 30, 30)).save(b, format="PNG")
    return b.getvalue()


class RadioLogoTests(unittest.TestCase):
    def test_logo_is_cut_to_64_and_put_in_a_slot(self):
        with tempfile.TemporaryDirectory() as d:
            logos = RadioLogos(Path(d), fetch=lambda url: png(300, 120))
            st = {"id": "US-KCVI-101.5", "logo": "https://example.org/logo.png"}
            self.assertEqual(logos.fields(st), {"radio_logo_rev": ""})       # fetching in the background
            for _ in range(50):
                if (Path(d) / "radio-logos" / "US-KCVI-101.5.png").exists():
                    break
                time.sleep(0.05)
            f = logos.fields(st)
            self.assertTrue(f["radio_logo_rev"])
            with Image.open(Path(d) / "phone-map" / f"radio-logo-{f['radio_logo_slot']}.png") as im:
                self.assertEqual(im.size, (64, 64))

    def test_no_logo_or_a_bad_one_means_the_badge(self):
        with tempfile.TemporaryDirectory() as d:
            logos = RadioLogos(Path(d), fetch=lambda url: b"not an image")
            self.assertEqual(logos.fields({"id": "X"}), {"radio_logo_rev": ""})
            self.assertEqual(logos.fields(None), {"radio_logo_rev": ""})
            st = {"id": "Y", "logo": "https://example.org/y.png"}
            logos.fields(st)
            # 0.77.0: wait for the background fetch to give up (it failed twice under a busy build with a fixed 0.3 s)
            end = time.time() + 5
            while "Y" not in logos.failed and time.time() < end:
                time.sleep(0.05)
            self.assertEqual(logos.fields(st), {"radio_logo_rev": ""})
            self.assertIn("Y", logos.failed)


if __name__ == "__main__":
    unittest.main()
