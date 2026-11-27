"""The one prompt look (probe prompt.hpp) drawn with Pillow - docs/previews/prompts.png."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
sc = 1.0
img = Image.new("RGB", (1100, 300), (58, 66, 74))
d = ImageDraw.Draw(img)
fb = ImageFont.truetype("segoeuib.ttf", 20)
fk = ImageFont.truetype("segoeuib.ttf", 18)


def prompt(cy, key, label, progress=None):
    tw = d.textlength(label, font=fb)
    kw = d.textlength(key, font=fk) if key else 0
    kb = max(kw + 16, 30) if key else 0
    w = (10 + kb + 14 if key else 18) + tw + 18
    x0, y0, h = 550 - w / 2, cy, 46
    d.rounded_rectangle([x0, y0, x0 + w, y0 + h], h / 2, fill=(16, 31, 38), outline=(110, 116, 120), width=1)
    tx = x0 + 18
    if key:
        kx, ky = x0 + 10, y0 + 8
        d.rounded_rectangle([kx, ky, kx + kb, ky + 30], 7, fill=(155, 230, 198))
        d.text((kx + kb / 2 - kw / 2, ky + 3), key, fill=(14, 22, 27), font=fk)
        tx = kx + kb + 14
    d.text((tx, y0 + 10), label, fill=(235, 235, 235), font=fb)
    if progress is not None:
        bx0, bx1, by = x0 + h / 2, x0 + w - h / 2, y0 + h - 5
        d.rectangle([bx0, by, bx1, by + 3], fill=(70, 78, 84))
        d.rectangle([bx0, by, bx0 + (bx1 - bx0) * progress, by + 3], fill=(242, 173, 46))


prompt(30, "F", "Fridge")
prompt(120, "Hold F", "lean in, check the inner tires", 0.45)
prompt(210, "", "Checking: Fifth wheel (stay here, no key)", 0.7)
out = ROOT / "docs" / "previews" / "prompts.png"
img.save(out)
print(out)
