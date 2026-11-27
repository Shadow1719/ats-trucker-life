"""A picture of the in-game sleep menu (probe sleep_menu.hpp, 0.9.0: the wake-up clock) drawn the same way with Pillow,
with the app's real options (sleep_menu.options) - to show it without the game. Writes docs/previews/sleep_menu.png."""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from companion.sleep_menu import CLOCK, clock, hm, options  # noqa: E402

gt = 4 * 1440 + 5 * 60 + 50                    # FRI 5:50 AM
place = {"line": "Truck stop: a legal place to sleep (bunk)", "level": 0}
opts = options(gt, 72.0, 77 * 60, place=place, steps=CLOCK)
dur = 375                                       # 6 h 15
o = next(x for x in opts if x["h"] == dur)
wake = (gt % 1440 + dur) % 1440

W, H = 640, 400
img = Image.new("RGB", (W + 80, H + 80), (34, 40, 30))
d = ImageDraw.Draw(img)
X0, Y0 = 40, 40
f = lambda s, b=False: ImageFont.truetype("segoeuib.ttf" if b else "segoeui.ttf", s)  # noqa: E731
amber, ink, mute, green = (242, 173, 46), (235, 235, 235), (150, 156, 168), (79, 227, 166)


def center(y, c, s, cx, fnt):
    d.text((cx - d.textlength(s, font=fnt) / 2, y), s, fill=c, font=fnt)


d.rounded_rectangle([X0, Y0, X0 + W, Y0 + H], 12, fill=(16, 18, 22))
cx = X0 + W / 2
center(Y0 + 16, amber, "SLEEP - HOW LONG?", cx, f(15, True))
center(Y0 + 40, mute, "Now " + clock(gt), cx, f(13))
center(Y0 + 62, green, place["line"], cx, f(13))
bw, bh, gap = 110, 34, 70
for x in (cx - gap / 2 - bw, cx + gap / 2):
    for y, up in ((Y0 + 92, True), (Y0 + 196, False)):
        d.rounded_rectangle([x, y, x + bw, y + bh], 8, fill=(44, 48, 56))
        tx, ty, k = x + bw / 2, y + bh / 2, -1 if up else 1
        d.polygon([(tx - 9, ty - 5 * k), (tx + 9, ty - 5 * k), (tx, ty + 6 * k)], fill=ink)
big = f(58, True)
for x, s in ((cx - gap / 2 - bw / 2, f"{wake // 60:02d}"), (cx, ":"), (cx + gap / 2 + bw / 2, f"{wake % 60:02d}")):
    center(Y0 + 124, ink, s, x, big)
center(Y0 + 240, amber, "Sleep " + hm(dur), cx, f(13, True))
center(Y0 + 264, green if o["level"] == 0 else amber, o["l1"], cx, f(13))
center(Y0 + 286, mute, o["l2"], cx, f(12))
by = Y0 + H - 70
for x, t, main in ((cx - 210, "Cancel", False), (cx + 10, "Sleep", True)):
    d.rounded_rectangle([x, by, x + 200, by + 40], 8, fill=amber if main else (44, 48, 56))
    center(by + 9, (20, 16, 6) if main else ink, t, x + 100, f(14, True))
center(Y0 + H - 24, mute, "Wake-up time: arrows, W / S hours, A / D 15 min, wheel    Enter: sleep    Esc: cancel", cx, f(12))
out = ROOT / "docs" / "previews" / "sleep_menu.png"
img.save(out)
print(out)
