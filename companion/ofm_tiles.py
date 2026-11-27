"""2026-11-06 (the maintainer: "change the map"; the OSM tile policy bans an app with many users): the map's base drawn here
from OpenFreeMap's vector tiles (OpenMapTiles schema, z0-14, free, no key, commercial use allowed - attribution
"OpenFreeMap © OpenMapTiles Data from OpenStreetMap"). OpenFreeMap has no raster tiles: the app map (map.js) and the
cab phone (phone_map.py) both took 256 px PNG tiles, so this turns a vector tile into one - the same way for both.

    png = render(z, x, y, style="light" | "dark", fetch=callable(url) -> bytes)

z15+ is drawn from the z14 tile, zoomed (the data stops at 14). Pure Python + PIL: a small protobuf / MVT reader, then
the layers in map order (land, water, parks, roads by class, boundaries, place names)."""
from __future__ import annotations

import gzip
import io
import json
import math
import threading
from pathlib import Path

TILEJSON = "https://tiles.openfreemap.org/planet"
DATA_MAXZ = 14
ATTRIBUTION = "OpenFreeMap © OpenMapTiles Data from OpenStreetMap"
SS = 2                                  # drawn at 2x, then scaled down: smooth lines without an AA library


# -- the vector tile (Mapbox Vector Tile 2.1: protobuf) ------------------------------------------------------------
def _varint(b: bytes, i: int) -> tuple[int, int]:
    v = s = 0
    while True:
        c = b[i]
        i += 1
        v |= (c & 0x7F) << s
        if c < 0x80:
            return v, i
        s += 7


def _fields(b: bytes):
    """(field, wire type, value) of one protobuf message; length-delimited values as bytes."""
    i, n = 0, len(b)
    while i < n:
        key, i = _varint(b, i)
        f, wt = key >> 3, key & 7
        if wt == 0:
            v, i = _varint(b, i)
        elif wt == 2:
            ln, i = _varint(b, i)
            v, i = b[i:i + ln], i + ln
        elif wt == 5:
            v, i = b[i:i + 4], i + 4
        elif wt == 1:
            v, i = b[i:i + 8], i + 8
        else:
            raise ValueError(f"wire type {wt}")
        yield f, wt, v


def _packed(b: bytes) -> list[int]:
    out, i = [], 0
    while i < len(b):
        v, i = _varint(b, i)
        out.append(v)
    return out


def _value(b: bytes):
    import struct
    for f, wt, v in _fields(b):
        if f == 1:
            return v.decode("utf-8", "replace")
        if f == 2:
            return struct.unpack("<f", v)[0]
        if f == 3:
            return struct.unpack("<d", v)[0]
        if f in (4, 5):
            return v
        if f == 6:
            return (v >> 1) ^ -(v & 1)
        if f == 7:
            return bool(v)
    return None


def _geometry(cmds: list[int]) -> list[list[tuple[int, int]]]:
    """The command stream -> parts (a point set, a line, a ring), in tile units."""
    parts, cur, x, y, i = [], None, 0, 0, 0
    while i < len(cmds):
        c = cmds[i]
        i += 1
        op, count = c & 7, c >> 3
        if op == 7:                                     # ClosePath
            if cur:
                cur.append(cur[0])
            continue
        for _ in range(count):
            dx, dy = cmds[i], cmds[i + 1]
            i += 2
            x += (dx >> 1) ^ -(dx & 1)
            y += (dy >> 1) ^ -(dy & 1)
            if op == 1:                                 # MoveTo: a new part
                cur = [(x, y)]
                parts.append(cur)
            else:
                cur.append((x, y))
    return parts


def decode(data: bytes) -> dict:
    """{layer name: (extent, [(type 1 point / 2 line / 3 polygon, {props}, parts)])}"""
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    out = {}
    for f, _wt, layer in _fields(data):
        if f != 3:
            continue
        name, extent, keys, values, feats = "", 4096, [], [], []
        for lf, _lwt, v in _fields(layer):
            if lf == 1:
                name = v.decode("utf-8", "replace")
            elif lf == 5:
                extent = v
            elif lf == 3:
                keys.append(v.decode("utf-8", "replace"))
            elif lf == 4:
                values.append(_value(v))
            elif lf == 2:
                feats.append(v)
        rows = []
        for fb in feats:
            tags, typ, geom = [], 0, []
            for ff, _fwt, v in _fields(fb):
                if ff == 2:
                    tags = _packed(v)
                elif ff == 3:
                    typ = v
                elif ff == 4:
                    geom = _packed(v)
            props = {keys[tags[k]]: values[tags[k + 1]] for k in range(0, len(tags) - 1, 2)
                     if tags[k] < len(keys) and tags[k + 1] < len(values)}
            rows.append((typ, props, geom))
        out[name] = (extent, rows)
    return out


# -- the look ------------------------------------------------------------------------------------------------------
STYLES = {
    "light": {"bg": (242, 239, 233), "water": (170, 211, 223), "wood": (200, 223, 186), "grass": (218, 236, 200),
              "farm": (238, 240, 213), "residential": (232, 229, 224), "industrial": (235, 225, 230),
              "park": (205, 235, 190), "ice": (250, 252, 255), "sand": (245, 233, 198), "building": (217, 208, 201),
              "casing": (160, 160, 160), "minor": (255, 255, 255), "tertiary": (255, 255, 255),
              "secondary": (247, 250, 191), "primary": (252, 214, 164), "trunk": (249, 178, 156),
              "motorway": (232, 146, 162), "rail": (150, 150, 150), "boundary": (150, 120, 170),
              "label": (40, 40, 40), "halo": (255, 255, 255), "waterway": (170, 211, 223)},
    "dark": {"bg": (29, 33, 38), "water": (24, 47, 66), "wood": (30, 43, 34), "grass": (34, 45, 36),
             "farm": (34, 38, 36), "residential": (38, 41, 46), "industrial": (42, 40, 46),
             "park": (32, 48, 36), "ice": (60, 66, 72), "sand": (52, 48, 40), "building": (48, 50, 56),
             "casing": (16, 18, 20), "minor": (74, 78, 86), "tertiary": (96, 100, 108),
             "secondary": (140, 136, 104), "primary": (178, 152, 100), "trunk": (200, 146, 96),
             "motorway": (226, 150, 90), "rail": (80, 80, 86), "boundary": (120, 100, 140),
             "label": (225, 228, 232), "halo": (20, 22, 26), "waterway": (24, 47, 66)},
    # the satellite style's road layer (the app map's /api/roads, the phone's satellite): amber on a dark edge
    "roads": {**{c: (255, 196, 77, 255) for c in ("minor", "service", "track", "tertiary", "secondary", "primary",
                                                  "trunk", "motorway")}, "casing": (20, 24, 28, 200)},
}
LANDCOVER = {"wood": "wood", "forest": "wood", "grass": "grass", "wetland": "grass", "farmland": "farm",
             "ice": "ice", "sand": "sand", "rock": "sand"}
LANDUSE = {"residential": "residential", "suburb": "residential", "neighbourhood": "residential",
           "industrial": "industrial", "commercial": "industrial", "retail": "industrial", "railway": "industrial"}
ROADS = ("minor", "service", "track", "tertiary", "secondary", "primary", "trunk", "motorway")   # drawn in this order


def _road_width(cls: str, z: float) -> float:
    """px at 256 px tiles: thin at the country zooms, a street's width at the city ones."""
    base = {"motorway": 1.4, "trunk": 1.25, "primary": 1.1, "secondary": 0.95, "tertiary": 0.8, "minor": 0.6,
            "service": 0.4, "track": 0.35}.get(cls, 0.5)
    grow = 2 ** max(0.0, (z - 9) * 0.38)
    return max(0.6, min(base * grow, 22.0))


def _road_visible(cls: str, z: float) -> bool:
    need = {"motorway": 4, "trunk": 5, "primary": 7, "secondary": 8, "tertiary": 10, "minor": 12, "service": 14,
            "track": 13}.get(cls, 13)
    return z >= need


_FONT_CACHE: dict = {}


def _font(px: int):
    from PIL import ImageFont
    f = _FONT_CACHE.get(px)
    if f is None:
        for name in ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"):
            try:
                f = ImageFont.truetype(str(Path("C:/Windows/Fonts") / name) if Path("C:/Windows/Fonts", name).is_file() else name, px)
                break
            except OSError:
                continue
        if f is None:
            f = ImageFont.load_default(px)
        _FONT_CACHE[px] = f
    return f


def render(z: int, x: int, y: int, style: str = "light", fetch=None, data: bytes | None = None, size: int = 256) -> bytes:
    """One 256 px PNG of tile z/x/y. fetch(z, x, y) -> the vector tile's bytes (None / empty = the sea / nothing)."""
    from PIL import Image, ImageDraw
    pal = STYLES.get(style) or STYLES["light"]
    dz = max(0, z - DATA_MAXZ)
    sz, sx, sy = z - dz, x >> dz, y >> dz
    scale, ox, oy = 2 ** dz, x - (sx << dz), y - (sy << dz)
    if data is None and fetch is not None:
        data = fetch(sz, sx, sy)
    layers = decode(data) if data else {}
    W = size * SS
    roads_only = style == "roads"
    img = Image.new("RGBA" if roads_only else "RGB", (W, W), (0, 0, 0, 0) if roads_only else pal["bg"])
    d = ImageDraw.Draw(img)

    def tf(extent):
        k = W * scale / extent
        return lambda p: (p[0] * k - ox * W, p[1] * k - oy * W)

    def polys(name, pick):
        ext, rows = layers.get(name, (4096, []))
        t = tf(ext)
        for typ, props, geom in rows:
            if typ != 3:
                continue
            col = pick(props)
            if col is None:
                continue
            for ring in _geometry(geom):
                if len(ring) >= 3:
                    d.polygon([t(p) for p in ring], fill=col)

    def lines(name, pick, width):
        ext, rows = layers.get(name, (4096, []))
        t = tf(ext)
        for typ, props, geom in rows:
            if typ != 2:
                continue
            col = pick(props)
            if col is None:
                continue
            w = max(1, int(round(width(props) * SS)))
            for part in _geometry(geom):
                if len(part) >= 2:
                    d.line([t(p) for p in part], fill=col, width=w, joint="curve")

    # land: covers, uses, parks; then the water (holes in water polygons are other rings - drawn over in land colour
    # by the land layers that follow at higher zooms; fine at the phone's and the map's scales)
    if not roads_only:
        polys("landcover", lambda p: pal.get(LANDCOVER.get(p.get("class"), ""), None))
        polys("landuse", lambda p: pal.get(LANDUSE.get(p.get("class"), ""), None))
        polys("park", lambda p: pal["park"])
        polys("water", lambda p: pal["water"])
        lines("waterway", lambda p: pal["waterway"] if z >= 9 else None, lambda p: 1.2 if p.get("class") == "river" else 0.6)
        if z >= 15:
            polys("building", lambda p: pal["building"])
        lines("boundary", lambda p: pal["boundary"] if int(p.get("admin_level") or 9) <= 4 and not p.get("maritime") else None,
              lambda p: 1.0 if int(p.get("admin_level") or 9) <= 2 else 0.6)
    # the roads: casings first (all classes), then the fills, smallest class first
    ext, rows = layers.get("transportation", (4096, []))
    t = tf(ext)
    by = {c: [] for c in ROADS}
    rail = []
    for typ, props, geom in rows:
        if typ != 2:
            continue
        cls = props.get("class")
        if cls in ("rail", "transit") and z >= 10:
            if not roads_only:
                rail.append(geom)
        elif cls in by and _road_visible(cls, z) and (not roads_only or cls in ("motorway", "trunk", "primary", "secondary")
                                                       or (cls == "tertiary" and z >= 12)):   # over the satellite: the main ones
            by[cls].append(geom)
    for geom in rail:
        for part in _geometry(geom):
            if len(part) >= 2:
                d.line([t(p) for p in part], fill=pal["rail"], width=max(1, SS), joint="curve")
    if z >= 10 or roads_only:
        for cls in ROADS:
            w = int(round((_road_width(cls, z) + (1.2 if z >= 12 else 0.8)) * SS))
            for geom in by[cls]:
                for part in _geometry(geom):
                    if len(part) >= 2:
                        d.line([t(p) for p in part], fill=pal["casing"], width=w, joint="curve")
    for cls in ROADS:
        col = pal.get(cls) or pal["minor"]
        w = max(1, int(round(_road_width(cls, z) * SS)))
        for geom in by[cls]:
            for part in _geometry(geom):
                if len(part) >= 2:
                    d.line([t(p) for p in part], fill=col, width=w, joint="curve")
    # the place names (a point in the tile's buffer is in the neighbour too - both draw it, so a cut name matches)
    ext, rows = layers.get("place", (4096, []))
    if roads_only:
        rows = []
    t = tf(ext)
    want = {"city": 4, "town": 8, "village": 11, "hamlet": 13, "suburb": 12}
    rank = {"city": 3, "town": 2, "village": 1}
    taken = []                                          # the names already drawn (a lesser one under them is left out)
    for typ, props, geom in sorted(rows, key=lambda r: (-rank.get(r[1].get("class"), 0), r[1].get("rank") or 99)):
        cls = props.get("class")
        if typ != 1 or z < want.get(cls, 99):
            continue
        name = props.get("name:latin") or props.get("name") or ""
        if not name:
            continue
        px = {"city": 13, "town": 11}.get(cls, 10) + (1 if z >= 11 else 0)
        f = _font(px * SS)
        for part in _geometry(geom):
            for p in part:
                cx, cy = t(p)
                box = d.textbbox((cx, cy), name, font=f, anchor="mm", stroke_width=2 * SS)
                if any(box[0] < b[2] and b[0] < box[2] and box[1] < b[3] and b[1] < box[3] for b in taken):
                    continue
                taken.append(box)
                d.text((cx, cy), name, font=f, fill=pal["label"], anchor="mm",
                       stroke_width=2 * SS, stroke_fill=pal["halo"])
    img = img.resize((size, size), Image.BOX)        # 2x -> 1x: the plain average (no ringing round thin roads)
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=False)
    return buf.getvalue()


# -- where the vector tiles are (the TileJSON names the current planet build) -------------------------------------
_TJ_LOCK = threading.Lock()
_TJ: dict = {}
UA = "TruckerLife map (+https://github.com/Shadow1719/ats-trucker-life)"
MAX_VECTOR = 4 << 20


def get(url: str, limit: int = MAX_VECTOR) -> bytes:
    """One OpenFreeMap answer (the TileJSON or a vector tile): https, no redirect, at most `limit` bytes."""
    import urllib.request
    if not url.startswith("https://tiles.openfreemap.org/"):
        raise ValueError("not OpenFreeMap")

    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.build_opener(_NoRedirect).open(req, timeout=15) as r:
        if getattr(r, "status", 200) not in (200, 204):
            raise OSError(f"OpenFreeMap: HTTP {r.status}")
        body = r.read(limit + 1)
    if len(body) > limit:
        raise OSError("OpenFreeMap: too big")
    return body


def tile_url(z: int, x: int, y: int, get_json=None) -> str:
    """The vector tile's URL from the TileJSON (read once a run; it changes with each weekly planet build)."""
    with _TJ_LOCK:
        tpl = _TJ.get("tpl")
        if not tpl:
            tpl = json.loads((get_json or get)(TILEJSON))["tiles"][0]
            if not str(tpl).startswith("https://tiles.openfreemap.org/"):
                raise ValueError("OpenFreeMap: an unexpected tile address")
            _TJ["tpl"] = tpl
    return tpl.replace("{z}", str(z)).replace("{x}", str(x)).replace("{y}", str(y))


# -- our own tile addresses (the app's tile cache and the phone take them like any provider's) -------------------
# https://tiles.openfreemap.org/tl/<style>/<z>/<x>/<y>.png is never asked of OpenFreeMap: it names a tile drawn here
PREFIX = "https://tiles.openfreemap.org/tl/"


def ours(url) -> bool:
    return isinstance(url, str) and url.startswith(PREFIX)


def parse(url: str) -> tuple[str, int, int, int]:
    """(style, z, x, y) of one of our addresses, else ValueError."""
    parts = url[len(PREFIX):].split("/") if ours(url) else []
    if len(parts) != 4 or not parts[3].endswith(".png") or parts[0] not in STYLES:
        raise ValueError("not one of our map tiles")
    z, x, y = int(parts[1]), int(parts[2]), int(parts[3][:-4])
    if not (0 <= z <= 19 and 0 <= x < 2 ** z and 0 <= y < 2 ** z):
        raise ValueError("tile out of range")
    return parts[0], z, x, y


_VEC_LOCK = threading.Lock()
_VEC: dict = {}                       # (z, x, y) -> bytes: the last vector tiles (a z14 one draws many z15+ tiles)


def vector(z: int, x: int, y: int) -> bytes:
    key = (z, x, y)
    with _VEC_LOCK:
        if key in _VEC:
            return _VEC[key]
    body = get(tile_url(z, x, y))
    with _VEC_LOCK:
        _VEC[key] = body
        while len(_VEC) > 64:
            _VEC.pop(next(iter(_VEC)))
    return body


def png(url: str, fetch=None) -> bytes:
    """One of our addresses -> the PNG (fetch(z, x, y) -> the vector tile; default: OpenFreeMap, kept in memory)."""
    style, z, x, y = parse(url)
    return render(z, x, y, style, fetch=fetch or vector)
