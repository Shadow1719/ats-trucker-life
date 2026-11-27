"""0.74.25.58: where the eye goes for a pose in the cab (the maintainer 2026-11-01: "sit - he sits on the couch; sleep - he climbs
into the top bunk, at least in the Volvo"). Keyframes for the core's CABPOSE: offsets from the driver's seat in the cab
kitchen's axes (data/cab_kitchen.json: x right, y up, z back, metres) + the head (yaw radians, + to the left; pitch +
up). Built from the cab's own measured points (the couch / table, the lower bunk's pillow); a cab with a top bunk gets
its own climb (TOP_BUNK, read off the interior model's locators: the VNL 860's "back_s860t" top-bunk accessory at
y 0.84). First guesses - tuned in game with the maintainer."""
from __future__ import annotations

STAND = 0.30            # the standing eye over the seated one (CAB stand's dy is about this)

# cabin model -> the top bunk's lying eye (x, y, z) - only where the interior has one (its locators show it)
TOP_BUNK = {
    "/vehicle/truck/volvo_vnl2018/interior/model/s860.pmd": (1.30, 0.58, 1.62),
}


def _fmt(keys) -> str:
    return "\t".join(" ".join(f"{v:.3f}" for v in k) for k in keys)


def couch(pt) -> list:
    """Sitting at the couch / table: stand and step back toward it, then sit facing the front, eyes a little down."""
    x, y, z = pt
    # 2026-11-09 (the maintainer, VNL 860: "flickering la sit pe canapea. camera e mult prea in spate / in afara cabinei"): the
    # point is the pillow's locator, against the side and back walls - the eyes sit in from both (they were 8 cm out
    # and 10 cm back of it, in the wall: the near plane cut through it)
    inward = -0.15 if x > 0 else 0.15
    return [(x * 0.6, STAND, z * 0.6, 0.0, 0.0),
            (x + inward, y + 0.34, z - 0.25, 0.0, -0.22)]


def bunk(pt, model: str | None = None) -> tuple[list, bool]:
    """Lying down: the top bunk when the cab has one (a reach up, then the climb), else the lower one at its pillow.
    Returns (keyframes, top)."""
    x, y, z = pt
    top = TOP_BUNK.get(model or "")
    if top:
        tx, ty, tz = top
        return [(tx * 0.65, STAND, tz * 0.75, 0.0, 0.25),          # under it, looking up at it
                (tx * 0.8, ty + 0.15, tz * 0.9, 0.6, 0.15),        # up the ladder
                (tx, ty, tz, 1.45, 0.20)], True                    # lying, the head on the pillow, facing the cab
    return [(x * 0.6, STAND, z * 0.7, 0.0, -0.2),
            (x - 0.10, y + 0.14, z - 0.10, 1.45, 0.30)], False


def command(keys, secs: float) -> str:
    return f"CABPOSE go {secs:.2f}\t{_fmt(keys)}"
