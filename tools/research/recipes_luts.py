"""The six original look recipes from  (section A6), rendered as 33^3 .cube files: sRGB full-range in and
out, for the pass's grade mode (or camera mode with log = none). Our own generator; the recipe order is part of the
recipe: contrast (sigmoid in logit space around pivot 0.45) -> toe/shoulder -> lift/gamma/gain -> saturation on coded
luma -> hue-vs-sat (HSV, gaussians at 120 deg and 220 deg) -> split toning -> highlight desaturation -> clamp."""
import colorsys
import math
import sys
from pathlib import Path

N = 33
OUT = [Path(r"C:\Users\Administrator\Desktop\Trucker Life\luts"), Path(r"\\192.0.2.1\AI\trucker-life\assets\luts")]

RECIPES = {
    # name: C, B, W, gamma, G, S, D, aG, aB, Ts, Th, mix
    "natural_contrast": (1.06, .002, .008, 1.00, 1.00, .96, .18, -.06, -.06, (0, 0, 0), (0, 0, 0), 100),
    "warm_film": (1.08, .006, .020, 1.01, 1.00, .92, .28, -.12, -.08, (-.003, 0, .004), (.010, .004, -.008), 65),
    "overcast_soft": (.96, .003, .012, 1.02, 1.00, .86, .15, -.10, -.08, (-.003, 0, .004), (0, 0, 0), 70),
    "late_afternoon": (1.04, .003, .015, 1.00, 1.00, .97, .22, -.08, -.04, (-.004, 0, .004), (.014, .005, -.010), 60),
    "clear_night": (1.02, 0, .004, 1.04, .98, .90, .35, -.06, -.10, (-.002, 0, .003), (.002, .001, -.001), 60),
    "muted_daylight": (1.04, .001, .016, 1.00, 1.00, .88, .30, -.16, -.14, (0, 0, .001), (.002, .001, -.002), 75),
}


def clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else hi if x > hi else x


def smoothstep(a, b, x):
    q = clamp((x - a) / (b - a))
    return q * q * (3 - 2 * q)


def logit(x):
    return math.log(x / (1 - x))


def sigmoid(z):
    return 1 / (1 + math.exp(-z))


def contrast(x, C, p=0.45):
    if x <= 0: return 0.0
    if x >= 1: return 1.0
    return sigmoid(C * (logit(x) - logit(p)) + logit(p))


def hue_dist(h, c):                      # degrees, circular
    d = abs((h - c + 180) % 360 - 180)
    return d


def apply(rgb, rec):
    C, B, W, gam, G, S, D, aG, aB, Ts, Th, _mix = rec
    L = 0.0
    v = []
    for x in rgb:
        u = B + (1 - B - W) * contrast(x, C)
        v.append(max(G * (u + L * (1 - u)), 0.0) ** (1 / gam))
    Y = 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]
    v = [Y + S * (c - Y) for c in v]
    r, g, b = (clamp(c) for c in v)
    h, s, val = colorsys.rgb_to_hsv(r, g, b)
    hd = h * 360
    s = clamp(s * (1 + aG * math.exp(-(hue_dist(hd, 120) / 35) ** 2) + aB * math.exp(-(hue_dist(hd, 220) / 35) ** 2)))
    v = list(colorsys.hsv_to_rgb(h, s, val))
    Y = 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]
    lo, hi = 1 - smoothstep(0.15, 0.55, Y), smoothstep(0.55, 0.95, Y)
    v = [v[i] + Ts[i] * lo + Th[i] * hi for i in range(3)]
    Y = 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]
    k = 1 - D * smoothstep(0.65, 0.95, Y)
    v = [Y + k * (c - Y) for c in v]
    return tuple(clamp(c) for c in v)


def main():
    for name, rec in RECIPES.items():
        lines = [f'TITLE "{name} - ATS Trucker Life look (sRGB in / out)"',
                 f"# ATS Trucker Life, 2026-10-28; original recipe (REQ_094 A6), suggested strength {rec[11]} %",
                 f"LUT_3D_SIZE {N}", "DOMAIN_MIN 0 0 0", "DOMAIN_MAX 1 1 1"]
        for bi in range(N):
            for gi in range(N):
                for ri in range(N):
                    o = apply((ri / (N - 1), gi / (N - 1), bi / (N - 1)), rec)
                    lines.append("%.6f %.6f %.6f" % o)
        text = "\n".join(lines) + "\n"
        for d in OUT:
            try:
                d.mkdir(parents=True, exist_ok=True)
                (d / f"{name}.cube").write_text(text, encoding="ascii", newline="\n")
            except OSError as e:
                print("skip", d, e)
        mid = apply((0.5, 0.5, 0.5), rec)
        sky = apply((0.45, 0.65, 0.95), rec)
        print(f"{name:18s} grey 0.5 -> {mid[0]:.3f} {mid[1]:.3f} {mid[2]:.3f} | sky (0.45,0.65,0.95) -> {sky[0]:.3f} {sky[1]:.3f} {sky[2]:.3f}")


if __name__ == "__main__":
    sys.exit(main())
