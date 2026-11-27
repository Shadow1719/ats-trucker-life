"""Small LIVE map snapshots for the SPF phone. All HTTP and image work stays off Tk/game threads."""
from __future__ import annotations

import io
import math
import os
from pathlib import Path
import threading
import time
import urllib.request
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

from .radar_weather import UA, latest_frame, tile_point

GIBS = 'https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/'
OSM = 'https://tile.openstreetmap.org/'
# 2026-11-06 (the maintainer: "change the map"; OSM's tile servers are not for an app with many users): our base map, drawn
# here from OpenFreeMap's vector tiles (ofm_tiles.py) - <OFM><style>/<z>/<x>/<y>.png, styles light / dark / roads
OFM = 'https://tiles.openfreemap.org/tl/'


def alert_color(ev: str = "", sev: str = "") -> str:
    """0.74.26: the app map's alert colours (map.js alertColor), for the phone's alert areas."""
    e = ev.lower()
    if "tornado" in e:
        return "#e000e0"
    if "thunderstorm" in e:
        return "#ff8c00"
    if any(w in e for w in ("blizzard", "winter", "snow", "ice", "freez")):
        return "#4aa3ff"
    if "flood" in e:
        return "#00c060"
    if any(w in e for w in ("wind", "fire", "red flag")):
        return "#ffd23f"
    return "#ff3b30" if sev == "Extreme" else "#ff6b57" if sev == "Severe" else "#b0b8c8"          # 0.69.7: map style dark / light / osm - every road (the player)
WIDTH, HEIGHT, ZOOM = 288, 528, 7


# 0.69.13: OSM's road fills are bright (V ~245); brown labels (Indian reservations, V 150-190) are not roads
ROAD_V = 200

class PhoneMap:
    def __init__(self, data_dir, fetch=None):
        self.folder = Path(data_dir) / 'phone-map'
        self.fetch = fetch or self._fetch
        self.cache = OrderedDict()
        self.cache_lock = threading.Lock()
        self.lock = threading.Lock()
        self.busy = False
        self.at = -1e9
        self.key = None
        self.result = {}
        self.slot = 0

    @staticmethod
    def _fetch(url):
        if url.startswith(OFM):                        # ours: drawn from the vector tile, never asked of a server
            from . import ofm_tiles
            return ofm_tiles.png(url)
        req = urllib.request.Request(url, headers={'User-Agent': UA})
        with urllib.request.urlopen(req, timeout=5) as response:
            data = response.read(2_000_001)
        if len(data) > 2_000_000:
            raise ValueError('map tile too large')
        return data

    def tile(self, url):
        from PIL import Image
        with self.cache_lock:
            if url in self.cache:
                self.cache.move_to_end(url)
                return self.cache[url]
        # 0.64.4: the static layers (Blue Marble, borders, names) never change - kept on disk, only radar is fetched
        disk = None
        if url.startswith((GIBS, OSM, OFM)) and '_Infrared/' not in url:   # OSM / ours too; never the clouds (they change)
            import hashlib
            disk = self.folder / 'tiles' / (hashlib.sha1(url.encode()).hexdigest() + '.bin')
        data = None
        if disk is not None and disk.is_file():
            try:
                data = disk.read_bytes()
            except OSError:
                data = None
        if data is None:
            data = self.fetch(url)
            if disk is not None:
                try:
                    disk.parent.mkdir(parents=True, exist_ok=True)
                    tmp = disk.with_suffix('.tmp')
                    tmp.write_bytes(data)
                    os.replace(tmp, disk)
                except OSError:
                    pass
        with Image.open(io.BytesIO(data)) as src:
            if src.size != (256, 256):
                raise ValueError('unexpected map tile dimensions')
            image = src.convert('RGBA')
        with self.cache_lock:
            self.cache[url] = image
            while len(self.cache) > 96:
                self.cache.popitem(last=False)
        return image

    def roads(self, left, top):
        """0.68.1: the roads, readable. GIBS draws them only from z8, 1 px thin and olive on the satellite image: here the
        z8 road pixels are picked out, widened, drawn amber on a dark casing and scaled down onto the z7 map. Interstates
        and US highways line up with the game's own map well enough to steer by."""
        from PIL import Image, ImageChops, ImageFilter
        z, w, h = ZOOM+1, WIDTH*2, HEIGHT*2
        l2, t2 = left*2, top*2
        big = Image.new('RGBA', (w, h), (0, 0, 0, 0))
        tiles = [(x, y) for y in range(t2//256, (t2+h-1)//256+1) for x in range(l2//256, (l2+w-1)//256+1) if 0 <= y < 2**z]
        url = GIBS+'Reference_Features/default/GoogleMapsCompatible_Level9/{z}/{y}/{x}.png'
        with ThreadPoolExecutor(max_workers=4) as pool:
            images = list(pool.map(self.tile, [url.format(z=z, x=x % 2**z, y=y) for x, y in tiles]))
        for (x, y), tile in zip(tiles, images):
            big.alpha_composite(tile, (x*256-l2, y*256-t2))
        r, g, b, a = big.split()
        # road = olive (blue well under red and green), not the white / grey borders and coasts
        low = ImageChops.subtract(ImageChops.darker(r, g), b)            # min(r, g) - b
        mask = ImageChops.multiply(low.point(lambda v: 255 if v > 40 else 0), a.point(lambda v: 255 if v > 30 else 0))
        line = mask.filter(ImageFilter.MaxFilter(3))
        casing = line.filter(ImageFilter.MaxFilter(5))
        out = Image.new('RGBA', (w, h), (0, 0, 0, 0))
        out.paste((20, 24, 28, 200), (0, 0), casing)
        out.paste((255, 196, 77, 255), (0, 0), line)
        return out.resize((WIDTH, HEIGHT), Image.LANCZOS)

    def road_tile(self, z: int, x: int, y: int) -> bytes:
        """0.69.10: one transparent 256 px tile with only OpenStreetMap's road lines (amber on a dark edge), for the
        radar map window's satellite style - the same picking as osm_roads, per tile. Cached in memory."""
        import io
        from PIL import Image, ImageChops, ImageFilter
        key = (z, x, y)
        hit = getattr(self, "_road_tiles", None)
        if hit is None:
            hit = self._road_tiles = OrderedDict()
        if key in hit:
            hit.move_to_end(key)
            return hit[key]
        # 2026-11-06: the road lines drawn as such from OpenFreeMap's vector tile (ofm_tiles "roads"), no colour picking
        out = self.tile(OFM + f"roads/{z}/{x}/{y}.png").convert("RGBA")
        buf = io.BytesIO()
        out.save(buf, format="PNG")
        hit[key] = buf.getvalue()
        while len(hit) > 400:
            hit.popitem(last=False)
        return hit[key]

    def osm_roads(self, left, top):
        """0.69.7 (the player: "OpenStreetMap's roads on the satellite picture"): the coloured road lines of the OSM
        tiles (motorway / trunk / primary / secondary: red, pink, orange, yellow) picked out of the map, widened and
        drawn amber on a dark edge - every road OSM has, laid on the satellite image."""
        from PIL import Image, ImageChops, ImageFilter
        z = self.zoom
        tiles = [(x, y) for y in range(top//256, (top+HEIGHT-1)//256+1)
                 for x in range(left//256, (left+WIDTH-1)//256+1) if 0 <= y < 2**z]
        with ThreadPoolExecutor(max_workers=4) as pool:      # 2026-11-06: drawn as roads (ofm_tiles "roads")
            images = list(pool.map(self.tile, [OFM + f'roads/{z}/{x % 2**z}/{y}.png' for x, y in tiles]))
        out = Image.new('RGBA', (WIDTH, HEIGHT), (0, 0, 0, 0))
        for (x, y), tile in zip(tiles, images):
            tile = tile.convert('RGBA')
            out.paste(tile, (x*256-left, y*256-top), tile)
        return out

    def radar_layer(self, url, left, top, opacity):
        """0.69.10: RainViewer serves only up to zoom 7 ("Zoom Level Not Supported" tiles above): the z7 radar under
        the z8 map, scaled up 2x."""
        from PIL import Image
        f = 2 ** (self.zoom - 7)
        if f == 1:
            l7, t7, w7, h7 = left, top, WIDTH, HEIGHT
        else:
            l7, t7 = left // f, top // f
            w7, h7 = WIDTH // f + 2, HEIGHT // f + 2
        canvas = Image.new('RGBA', (w7, h7), (0, 0, 0, 0))
        tiles = [(x, y) for y in range(t7//256, (t7+h7-1)//256+1) for x in range(l7//256, (l7+w7-1)//256+1) if 0 <= y < 2**7]
        with ThreadPoolExecutor(max_workers=4) as pool:
            images = list(pool.map(self.tile, [url.format(z=7, x=x % 2**7, y=y) for x, y in tiles]))
        for (x, y), tile in zip(tiles, images):
            canvas.alpha_composite(tile, (x*256-l7, y*256-t7))
        if f != 1:
            ox, oy = left - l7 * f, top - t7 * f
            canvas = canvas.resize((w7 * f, h7 * f), Image.BILINEAR).crop((ox, oy, ox + WIDTH, oy + HEIGHT))
        canvas.putalpha(canvas.getchannel('A').point(lambda a: round(a * opacity)))
        return canvas

    @staticmethod
    def darken(image):
        """Dark map: the pale ground turned dark, the coloured roads kept bright (only the low-colour pixels flip)."""
        from PIL import Image
        h, sat, v = image.convert('RGB').convert('HSV').split()
        flip = sat.point(lambda x: 255 if x < 70 else 0)                      # ground, water edges, labels
        dark = v.point(lambda x: int((255 - x) * 0.55 + 18))
        v = Image.composite(dark, v.point(lambda x: int(x * 0.95)), flip)
        out = Image.merge('HSV', (h, sat, v)).convert('RGB')
        # 2026-11-05 (the maintainer: "our thick generated roads still show on the phone"): no widening any more - a MaxFilter
        # over the road pixels made them thick and beaded; the map's own lines, a little brighter, read well enough
        from PIL import ImageEnhance
        return ImageEnhance.Brightness(out).enhance(1.1).convert('RGBA')

    zoom = ZOOM                                       # 0.69.7: 8 with the OpenStreetMap styles (every road shows)

    def pixel(self, ll):
        """The exact (fractional) world pixel of ll at the map's zoom."""
        n = 256 * 2**self.zoom
        return (ll[1]+180)/360*n, (1-math.asinh(math.tan(math.radians(ll[0])))/math.pi)/2*n

    def origin(self, ll):
        """The z7 pixel of the map's top-left corner when it is centred on ll."""
        tx, ty, px, py = tile_point(ll, self.zoom)
        return tx*256+px-WIDTH//2, ty*256+py-HEIGHT//2

    @staticmethod
    def arrow(draw, x, y, bearing, size=11):
        """A navigation arrow pointing along bearing (degrees, 0 = north, clockwise)."""
        a = math.radians(bearing)
        def pt(f, r):                       # f: ahead, r: to the right, in units of size
            return (x + size*(f*math.sin(a) + r*math.cos(a)), y + size*(-f*math.cos(a) + r*math.sin(a)))
        shape = [pt(1.3, 0), pt(-0.9, 0.85), pt(-0.4, 0), pt(-0.9, -0.85)]
        draw.polygon([pt(1.3*1.25, 0), pt(-0.9*1.3, 0.85*1.3), pt(-0.4*1.3, 0), pt(-0.9*1.3, -0.85*1.3)], fill='white')
        draw.polygon(shape, fill='#17d8b0')

    # -- 0.74.26 (the maintainer: "the phone and the app's map the same - the layers I leave on in the app show on the phone"):
    # clouds (GOES infrared through NASA GIBS, "screen" over the map as in the app), temperature (the GFS grid of the
    # wind layer, the app's colours), wind (arrows from the same grid), the NWS alerts at the truck ---------------------
    @staticmethod
    def lonlat(px, py, zoom):
        """The (lat, lon) of a world pixel at a zoom (the inverse of pixel())."""
        n = 256 * 2 ** zoom
        return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * py / n)))), px / n * 360 - 180

    def scaled_layer(self, url, max_z, left, top):
        """A layer served up to zoom max_z under the map's zoom, scaled up (as radar_layer does for z7)."""
        from PIL import Image
        f = 2 ** max(0, self.zoom - max_z)
        z = self.zoom - int(math.log2(f))
        lz, tz = left // f, top // f
        wz, hz = WIDTH // f + 2, HEIGHT // f + 2
        canvas = Image.new('RGBA', (wz, hz), (0, 0, 0, 0))
        tiles = [(x, y) for y in range(tz // 256, (tz + hz - 1) // 256 + 1)
                 for x in range(lz // 256, (lz + wz - 1) // 256 + 1) if 0 <= y < 2 ** z]
        with ThreadPoolExecutor(max_workers=4) as pool:
            images = list(pool.map(self.tile, [url.format(z=z, x=x % 2 ** z, y=y) for x, y in tiles]))
        for (x, y), tile in zip(tiles, images):
            canvas.alpha_composite(tile, (x * 256 - lz, y * 256 - tz))
        if f == 1:
            return canvas.crop((0, 0, WIDTH, HEIGHT))
        big = canvas.resize((wz * f, hz * f), Image.BILINEAR)
        return big.crop((left - lz * f, top - tz * f, left - lz * f + WIDTH, top - tz * f + HEIGHT))

    @staticmethod
    def cloud_times(now=None):
        """The GOES infrared steps to try (every 10 minutes; the newest 20 minutes back, as GIBS has it by then)."""
        t = (time.time() if now is None else now) - 20 * 60
        t -= t % 600
        return [time.strftime('%Y-%m-%dT%H:%M:00Z', time.gmtime(t - k * 600)) for k in range(3)]

    def clouds_layer(self, ll, left, top):
        sat = 'GOES-West_ABI_Band13_Clean_Infrared' if ll[1] < -105 else 'GOES-East_ABI_Band13_Clean_Infrared'
        for ts in self.cloud_times():
            try:
                return self.scaled_layer(GIBS + sat + '/default/' + ts + '/GoogleMapsCompatible_Level6/{z}/{y}/{x}.png',
                                         6, left, top)
            except Exception:
                continue                                # not there yet: the step before
        return None

    TSTOPS = ((-40, (150, 90, 210)), (-28, (118, 104, 230)), (-18, (96, 140, 240)), (-8, (110, 190, 235)),
              (0, (120, 220, 210)), (6, (80, 190, 140)), (12, (60, 165, 95)), (18, (150, 200, 70)), (24, (240, 205, 50)),
              (30, (245, 145, 40)), (37, (225, 70, 50)), (45, (150, 25, 70)))   # the app map's colours (map.js TSTOPS)

    @classmethod
    def tcolor(cls, c):
        st = cls.TSTOPS
        if c <= st[0][0]:
            return st[0][1]
        for (a, ca), (b, cb) in zip(st, st[1:]):
            if c <= b:
                k = (c - a) / (b - a)
                return tuple(round(ca[i] + (cb[i] - ca[i]) * k) for i in range(3))
        return st[-1][1]

    def temp_layer(self, grids, left, top, alpha=120):
        """The GFS temperature as the app's colour field, a cell every 8 px, smoothed."""
        from PIL import Image
        from .wind_grid import sample_any
        cell = 8
        cw, ch = WIDTH // cell + 1, HEIGHT // cell + 1
        small = Image.new('RGBA', (cw, ch), (0, 0, 0, 0))
        px = small.load()
        for j in range(ch):
            for i in range(cw):
                s = sample_any(grids, *self.lonlat(left + i * cell, top + j * cell, self.zoom))
                if s is not None:
                    px[i, j] = self.tcolor(s[2]) + (alpha,)
        return small.resize((cw * cell, ch * cell), Image.BILINEAR).crop((0, 0, WIDTH, HEIGHT))

    def wind_arrows(self, draw, grids, left, top, every=72):
        """An arrow where the wind blows to, every 72 px (2026-11-05, the maintainer's phone screenshot: every 40 px hid the
        roads on the small screen); longer = stronger."""
        from .wind_grid import sample_any
        for j in range(every // 2, HEIGHT, every):
            for i in range(every // 2, WIDTH, every):
                s = sample_any(grids, *self.lonlat(left + i, top + j, self.zoom))
                if s is None:
                    continue
                u, v = s[0], s[1]
                speed = math.hypot(u, v)
                if speed < 0.5:
                    continue
                n = min(16.0, 5 + speed * 0.9)
                dx, dy = u / speed * n, -v / speed * n
                x0, y0, x1, y1 = i - dx / 2, j - dy / 2, i + dx / 2, j + dy / 2
                draw.line((x0, y0, x1, y1), fill=(255, 255, 255, 210), width=2)
                a = math.atan2(dy, dx)
                for d in (2.6, -2.6):                     # the head: two short wings at +-150 degrees
                    draw.line((x1, y1, x1 + 5 * math.cos(a + d), y1 + 5 * math.sin(a + d)), fill=(255, 255, 255, 210), width=2)

    def alert_shapes(self, draw, alerts, left, top):
        """The NWS warnings' areas: their colour as the outline, faintly filled (the app map's alerts)."""
        for a in alerts or []:
            col = a.get('color') or '#b0b8c8'
            rgb = tuple(int(col[k:k + 2], 16) for k in (1, 3, 5))
            for poly in a.get('polys') or []:
                pts = [(self.pixel((lat, lon))[0] - left, self.pixel((lat, lon))[1] - top) for lon, lat in poly]
                if len(pts) > 2:
                    draw.polygon(pts, fill=rgb + (45,), outline=rgb + (230,), width=2)

    def render(self, ll, frame=None, night=False, marker=True, bearing=None, trail=None, base='satellite',
               layers=None, grids=None, alerts=None):
        """marker False: the probe draws the truck itself (live heading, 0.7.3+). bearing: arrow instead of a dot.
        base: the map style of Settings > Weather (satellite = NASA Blue Marble + our road layer; dark / light / osm =
        OpenStreetMap, which has every road, dark = OSM with its lightness turned round like the radar window)."""
        from PIL import Image, ImageDraw, ImageEnhance
        self.zoom = 8                                  # 0.69.7: one closer zoom for every style (secondary roads show)
        left, top = self.origin(ll)
        image = Image.new('RGBA', (WIDTH, HEIGHT), '#15202b')
        tiles = [(x, y) for y in range(top//256, (top+HEIGHT-1)//256+1)
                 for x in range(left//256, (left+WIDTH-1)//256+1) if 0 <= y < 2**self.zoom]
        def layer(url, opacity=1):
            urls = [url.format(z=self.zoom, x=x % 2**self.zoom, y=y) for x, y in tiles]
            with ThreadPoolExecutor(max_workers=4) as pool:
                images = list(pool.map(self.tile, urls))
            for (x, y), tile in zip(tiles, images):
                tile = tile.copy()
                if opacity != 1:
                    tile.putalpha(tile.getchannel('A').point(lambda a: round(a*opacity)))
                image.alpha_composite(tile, (x*256-left, y*256-top))
        osm = base in ('dark', 'light', 'osm')
        if osm:
            # 2026-11-06: our own map (ofm_tiles.py) - the dark one is drawn dark, not OSM's turned round
            layer(OFM + ('dark' if base == 'dark' else 'light') + '/{z}/{x}/{y}.png')
        else:
            layer(GIBS+'BlueMarble_NextGeneration/default/GoogleMapsCompatible_Level8/{z}/{y}/{x}.jpeg')
        if night:
            image = ImageEnhance.Brightness(image).enhance(.55)
        layers = layers or {}
        radar_ok = False
        if layers.get('clouds'):
            try:
                from PIL import ImageChops
                cl = self.clouds_layer(ll, left, top)
                if cl is not None:
                    image = ImageChops.screen(image.convert('RGB'), cl.convert('RGB')).convert('RGBA')
            except Exception:
                pass  # no clouds is better than no map
        if layers.get('temp') and grids:
            try:
                image.alpha_composite(self.temp_layer(grids, left, top))
            except Exception:
                pass
        if frame and layers.get('precip', True):
            try:
                image.alpha_composite(self.radar_layer(frame['host']+frame['path']+'/256/{z}/{x}/{y}/2/0_0.png',
                                                       left, top, .75))
                radar_ok = True
            except Exception:
                pass  # Explicitly label unavailable radar; never invent a dry observation.
        if not osm:
            # 2026-11-03 (the maintainer: "drop the roads on the phone, lay the in-game map on the real one - more correct and
            # cheaper, everyone has other mods"): no road overlay of ours on the satellite - its borders and names only
            for name in ('Reference_Features', 'Reference_Labels'):
                layer(GIBS+name+'/default/GoogleMapsCompatible_Level9/{z}/{y}/{x}.png')
        draw = ImageDraw.Draw(image, 'RGBA')
        if layers.get('alerts') and alerts:               # on its own layer: a faint fill over the map, not a block
            shapes = Image.new('RGBA', (WIDTH, HEIGHT), (0, 0, 0, 0))
            self.alert_shapes(ImageDraw.Draw(shapes), alerts, left, top)
            image.alpha_composite(shapes)
            draw = ImageDraw.Draw(image, 'RGBA')
        if layers.get('wind') and grids:
            self.wind_arrows(draw, grids, left, top)
        if trail:                                     # 0.69: the roads you drove (trail.py), on top of the real roads
            seg = []
            for p in list(trail) + [None]:
                if p is None:
                    if len(seg) > 1:
                        draw.line(seg, fill=(20, 24, 28, 255), width=6, joint='curve')
                        draw.line(seg, fill=(79, 227, 166, 255), width=3, joint='curve')
                    seg = []
                    continue
                fx, fy = self.pixel(p)
                seg.append((fx - left, fy - top))
        x, y = WIDTH//2, HEIGHT//2
        if marker and bearing is not None:
            self.arrow(draw, x, y, bearing)
        elif marker:
            draw.ellipse((x-8, y-8, x+8, y+8), fill='#17d8b0', outline='white', width=3)
        draw.rectangle((0, 0, WIDTH, 21), fill='#101820')
        label = time.strftime('%H:%M', time.localtime(frame['time'])) if radar_ok else 'unavailable'
        draw.text((5, 5), 'LIVE radar '+label, fill='white')
        draw.rectangle((0, HEIGHT-25, WIDTH, HEIGHT), fill='#101820')
        # 2026-11-06: the map (and the satellite's road lines) are drawn from OpenFreeMap / OpenMapTiles data
        draw.text((4, HEIGHT-23), '(c) OpenFreeMap (c) OpenMapTiles (c) OSM' + ('' if osm else ' | NASA'), fill='white')
        extra = ' | GOES/GIBS' if layers.get('clouds') else ''
        extra += ' | NOAA GFS' if (layers.get('temp') or layers.get('wind')) and grids else ''
        draw.text((4, HEIGHT-12), 'Weather: RainViewer' + extra + ' | truck: ATS', fill='white')
        return image.convert('RGB')

    # -- 0.73.38: the game's own roads (the maintainer: "the arrow is off the green line, the roads do not match our mods") --
    GAME_COLORS = {"gravel": (150, 140, 120), "parking": (110, 118, 128)}

    def _surfaces(self):
        """The roads of the parsed map (<data>/road_surface.json: the game + DLC + the map mods), loaded once."""
        if getattr(self, "_surf", None) is None:
            from .road_surface import Surfaces
            self._surf = Surfaces.load(Path(self.folder).parent / "road_surface.json")
        return self._surf

    def render_game(self, pos, frame=None, night=False, mpp=6.0, project=None, trail=None, heading=None):
        """North-up map in game metres around pos (x, y, z): the game's road centre lines, the radar laid over them
        (its corners placed with project(x, z) -> (lat, lon), the projection used everywhere), the trail (game x, z)
        and the truck exactly where the game has them."""
        from PIL import Image, ImageDraw
        from .road_surface import classify
        x0, z0 = pos[0] - WIDTH / 2 * mpp, pos[2] - HEIGHT / 2 * mpp
        image = Image.new('RGBA', (WIDTH, HEIGHT), (14, 20, 27, 255) if night else (24, 32, 40, 255))
        radar_ok = False
        if frame and project:
            try:
                image.alpha_composite(self._radar_quad(frame, project, x0, z0, mpp))
                radar_ok = True
            except Exception:
                pass  # labelled unavailable, never invented
        draw = ImageDraw.Draw(image)
        surf = self._surfaces()
        segs = []
        if surf:
            c = surf.cell
            for cx in range(int(x0 // c) - 1, int((x0 + WIDTH * mpp) // c) + 2):
                for cz in range(int(z0 // c) - 1, int((z0 + HEIGHT * mpp) // c) + 2):
                    for seg in surf.cells.get(f"{cx},{cz}", ()):
                        look = surf.looks[seg[4]] if 0 <= seg[4] < len(surf.looks) else None
                        cls = classify(look)
                        if cls == "rail":
                            continue
                        segs.append(((seg[0] - x0) / mpp, (seg[1] - z0) / mpp, (seg[2] - x0) / mpp,
                                     (seg[3] - z0) / mpp, cls))
        w = max(2, int(round(12 / mpp)) + 2)
        for a in segs:
            draw.line(a[:4], fill=(8, 12, 16, 255), width=w + 3)
        for a in segs:
            col = self.GAME_COLORS.get(a[4]) or (255, 196, 77)
            draw.line(a[:4], fill=col + (255,), width=w)
        if trail:
            seg = []
            for q in list(trail) + [None]:
                if q is None:
                    if len(seg) > 1:
                        draw.line(seg, fill=(20, 24, 28, 255), width=6, joint='curve')
                        draw.line(seg, fill=(79, 227, 166, 255), width=3, joint='curve')
                    seg = []
                    continue
                seg.append(((q[0] - x0) / mpp, (q[1] - z0) / mpp))
        if heading is not None:
            self.arrow(draw, WIDTH // 2, HEIGHT // 2, -heading * 360)
        draw.rectangle((0, 0, WIDTH, 21), fill='#101820')
        label = time.strftime('%H:%M', time.localtime(frame['time'])) if radar_ok else 'unavailable'
        draw.text((5, 5), 'LIVE radar ' + label, fill='white')
        draw.rectangle((0, HEIGHT - 14, WIDTH, HEIGHT), fill='#101820')
        draw.text((4, HEIGHT - 12), 'Roads: your game | weather: RainViewer', fill='white')
        return image.convert('RGB')

    def _radar_quad(self, frame, project, x0, z0, mpp):
        """The z7 radar tiles under the view, bent onto it by its four corners."""
        from PIL import Image
        corners = [(x0, z0), (x0, z0 + HEIGHT * mpp), (x0 + WIDTH * mpp, z0 + HEIGHT * mpp), (x0 + WIDTH * mpp, z0)]
        lls = [project(x, z) for x, z in corners]
        if any(not ll for ll in lls):
            raise ValueError("no projection")
        keep = self.zoom
        self.zoom = 7
        try:
            px = [self.pixel(ll) for ll in lls]
        finally:
            self.zoom = keep
        left, top = int(min(q[0] for q in px)) - 1, int(min(q[1] for q in px)) - 1
        right, bottom = int(max(q[0] for q in px)) + 2, int(max(q[1] for q in px)) + 2
        if right - left > 2048 or bottom - top > 2048:
            raise ValueError("view too large for the radar")
        url = frame['host'] + frame['path'] + '/256/{z}/{x}/{y}/2/0_0.png'
        canvas = Image.new('RGBA', (right - left, bottom - top), (0, 0, 0, 0))
        tiles = [(x, y) for y in range(top // 256, (bottom - 1) // 256 + 1)
                 for x in range(left // 256, (right - 1) // 256 + 1) if 0 <= y < 2 ** 7]
        with ThreadPoolExecutor(max_workers=4) as pool:
            images = list(pool.map(self.tile, [url.format(z=7, x=x % 2 ** 7, y=y) for x, y in tiles]))
        for (x, y), tile in zip(tiles, images):
            canvas.alpha_composite(tile, (x * 256 - left, y * 256 - top))
        quad = [v for q in px for v in (q[0] - left, q[1] - top)]
        out = canvas.transform((WIDTH, HEIGHT), Image.QUAD, quad, Image.BILINEAR)
        out.putalpha(out.getchannel('A').point(lambda a: round(a * .75)))
        return out

    def _tick_game(self, radar, enabled, night, now, every, live_arrow, pos, trail, project, heading, mpp):
        if not enabled:
            return {'map_ready': 0, 'map_status': 'LIVE map off'}
        if not (isinstance(pos, (list, tuple)) and len(pos) == 3
                and all(isinstance(v, (int, float)) and math.isfinite(v) for v in pos)):
            return {'map_ready': 0, 'map_status': 'Waiting for truck position'}
        frame = None
        if radar:
            try:
                frame = latest_frame({'host': radar.get('host'), 'radar': {'past': [radar]}}, time.time())
            except (ValueError, TypeError, KeyError):
                pass
        step = 4 * mpp
        mark = 'live' if live_arrow else (None if heading is None else round(heading * 18) % 18)
        key = ('game', int(pos[0] // step), int(pos[2] // step), str(frame), bool(night), mark, bool(trail), mpp)
        with self.lock:
            result = dict(self.result)
            if result.get('map_ready'):
                result['map_at'] = str(int(time.time()))
                o = result.pop('_origin', None)
                if live_arrow and o and result.pop('_live', None):
                    result['map_tx'] = f'{(pos[0] - o[0]) / mpp:.2f}'
                    result['map_ty'] = f'{(pos[2] - o[1]) / mpp:.2f}'
                    result['map_north'] = '0'
                    result['map_gx'], result['map_gz'] = f'{pos[0]:.1f}', f'{pos[2]:.1f}'
                    result['map_j'] = f'{1 / mpp:.6f},0,0,{1 / mpp:.6f}'
                result.pop('_live', None)
            if self.key and self.key[0] == 'game' and (abs(key[1] - self.key[1]) > WIDTH // 8
                                                       or abs(key[2] - self.key[2]) > HEIGHT // 8):
                result = {}
            if not self.busy and now - self.at >= every and key != self.key:
                self.busy = True
                self.at = now
                threading.Thread(target=self._work_game, args=(tuple(pos), frame, night, key, live_arrow, trail,
                                                               project, heading, mpp), daemon=True).start()
        return result or {'map_ready': 0, 'map_status': 'Loading map...'}

    def _work_game(self, pos, frame, night, key, live_arrow, trail, project, heading, mpp):
        try:
            image = self.render_game(pos, frame, night, mpp, project, trail, None if live_arrow else heading)
            self.folder.mkdir(parents=True, exist_ok=True)
            slot = 1 - self.slot
            target = self.folder / f'frame-{slot}.png'
            temp = target.with_suffix('.tmp')
            image.save(temp, format='PNG')
            os.replace(temp, target)
            with self.lock:
                self.slot, self.key = slot, key
                self.result = {'map_ready': 1, 'map_slot': slot, 'map_rev': str(time.time_ns()),
                               'map_status': 'LIVE map', 'map_at': str(int(time.time())),
                               '_origin': (pos[0] - WIDTH / 2 * mpp, pos[2] - HEIGHT / 2 * mpp),
                               '_live': bool(live_arrow)}
        except Exception:
            with self.lock:
                self.result = {'map_ready': 0, 'map_status': 'Map unavailable; retrying'}
        finally:
            with self.lock:
                self.busy = False

    def tick(self, ll, radar, enabled, night=False, now=None, every=15, live_arrow=False, bearing=None, north=None,
             pos=None, trail=None, base='satellite', project=None, heading=None, mpp=6.0, layers=None, grids=None,
             alerts=None):
        """every: seconds between redraws - 15 while the page is on screen, longer in the background (0.64.4: the
        page opened on a black "Loading map..." for seconds after the truck had moved).
        live_arrow (probe 0.7.3+): the probe draws the truck itself, every frame, with the game's own heading - the
        map then carries no marker and gets map_tx / map_ty (where the truck is now on the shown image) and map_north
        (where the game's north points on it, degrees). Older probe: the arrow (bearing) or the dot is in the image.
        pos (game x, y, z): also sends map_gx / map_gz and map_j (image pixels per game metre, 2 x 2), so the probe moves
        the arrow every frame from the live position instead of once a second."""
        now = time.monotonic() if now is None else now
        if base == 'game':
            return self._tick_game(radar, enabled, night, now, every, live_arrow, pos, trail, project, heading, mpp)
        if not enabled or not ll:
            return {'map_ready': 0, 'map_status': 'LIVE map off' if not enabled else 'Waiting for truck position'}
        if (not isinstance(ll, (tuple, list)) or len(ll) != 2 or
                not all(type(v) in (int, float) and math.isfinite(v) for v in ll) or
                not (-85 < ll[0] < 85 and -180 <= ll[1] <= 180)):
            return {'map_ready': 0, 'map_status': 'Waiting for truck position'}
        frame = None
        if radar:
            try:
                frame = latest_frame({'host': radar.get('host'), 'radar': {'past': [radar]}}, time.time())
            except (ValueError, TypeError, KeyError):
                pass
        # At z7, four pixels are roughly 3-5 km. No redraw while stationary with unchanged data.
        self.zoom = 8
        tx, ty, px, py = tile_point(ll, self.zoom)
        mark = 'live' if live_arrow else (None if bearing is None else round(bearing / 20) % 18)
        # 0.74.26: the layers that are on, the wind / temperature grid's time and the cloud step redraw it too
        lkey = tuple(sorted(k for k, v in (layers or {}).items() if v))
        gkey = getattr((grids or [None])[0], 'time', None)
        ckey = self.cloud_times()[0] if (layers or {}).get('clouds') else None
        akey = len(alerts or ()) if (layers or {}).get('alerts') else None
        key = ((tx*256+px)//4, (ty*256+py)//4, str(frame), bool(night), mark, base, lkey, gkey, ckey, akey)
        with self.lock:
            result = dict(self.result)
            if result.get('map_ready'):              # 0.64.4: the last snapshot stays until the next one is ready
                result['map_at'] = str(int(time.time()))
                o = result.pop('_origin', None)
                if live_arrow and o and result.get('_live'):
                    result['map_tx'] = str(tx*256+px - o[0])
                    result['map_ty'] = str(ty*256+py - o[1])
                    result['map_north'] = f'{north:.1f}' if isinstance(north, (int, float)) else '0'
                    j = self.jacobian(pos, ll)
                    if j:
                        fx, fy = self.pixel(ll)
                        result['map_tx'], result['map_ty'] = f'{fx - o[0]:.2f}', f'{fy - o[1]:.2f}'
                        result['map_gx'], result['map_gz'] = f'{pos[0]:.1f}', f'{pos[2]:.1f}'
                        result['map_j'] = ','.join(f'{v:.6f}' for v in j)
                result.pop('_live', None)
            # Hide a pre-teleport snapshot until its replacement arrives (a ferry, a teleport: half a map or more).
            # 0.74.19 (the maintainer: switching the base to "Like the radar window" -> a TypeError box every second): the game
            # base's key holds other things first - only a key of this kind is compared, any other is a switch
            same_kind = bool(self.key) and all(isinstance(v, int) for v in self.key[:2])
            if self.key and not same_kind:
                result = {}
            elif self.key and (abs(key[0]-self.key[0]) > WIDTH//8 or abs(key[1]-self.key[1]) > HEIGHT//8):
                result = {}
            if not self.busy and now-self.at >= every and key != self.key:
                self.busy = True
                self.at = now
                threading.Thread(target=self._work, args=(tuple(ll), frame, night, key),
                                 kwargs={'live_arrow': live_arrow, 'bearing': bearing, 'trail': trail, 'base': base,
                                         'layers': layers, 'grids': grids, 'alerts': alerts},
                                 daemon=True).start()
        return result or {'map_ready': 0, 'map_status': 'Loading map...'}

    def jacobian(self, pos, ll):
        """Image pixels per game metre around pos: (dpx/dx, dpx/dz, dpy/dx, dpy/dz). None when unknown."""
        from .radar_weather import ats_latlon
        if not isinstance(pos, (list, tuple)) or len(pos) != 3:
            return None
        a, bx, bz = ats_latlon(pos), ats_latlon([pos[0]+500, pos[1], pos[2]]), ats_latlon([pos[0], pos[1], pos[2]+500])
        if not (a and bx and bz):
            return None
        (x0, y0), (x1, y1), (x2, y2) = self.pixel(a), self.pixel(bx), self.pixel(bz)
        return ((x1-x0)/500, (x2-x0)/500, (y1-y0)/500, (y2-y0)/500)

    def _work(self, ll, frame, night, key, live_arrow=False, bearing=None, trail=None, base='satellite', layers=None,
              grids=None, alerts=None):
        try:
            image = self.render(ll, frame, night, marker=not live_arrow, bearing=bearing, trail=trail, base=base,
                                layers=layers, grids=grids, alerts=alerts)
            self.folder.mkdir(parents=True, exist_ok=True)
            slot = 1-self.slot
            target = self.folder / f'frame-{slot}.png'
            temp = target.with_suffix('.tmp')
            image.save(temp, format='PNG')
            os.replace(temp, target)
            with self.lock:
                self.slot, self.key = slot, key
                self.result = {'map_ready': 1, 'map_slot': slot, 'map_rev': str(time.time_ns()),
                               'map_status': 'LIVE map', 'map_at': str(int(time.time())),
                               '_origin': self.origin(ll), '_live': bool(live_arrow)}
        except Exception:
            with self.lock:
                self.result = {'map_ready': 0, 'map_status': 'Map unavailable; retrying'}
        finally:
            with self.lock:
                self.busy = False
