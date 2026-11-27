"""Latest RainViewer observation at the projected truck position, never an animation frame.

Reflectivity is an estimate aloft, not proof of rainfall at road level. dBZ -> ATS intensity
is a simulation choice. No coverage, bad colour, stale data or failed HTTP means unknown.
"""
from __future__ import annotations

import csv
import io
import json
import math
import re
import time
import urllib.request
import xml.etree.ElementTree as ET
from collections import OrderedDict

META = "https://api.rainviewer.com/public/weather-maps.json"
PALETTE = "https://www.rainviewer.com/files/rainviewer_api_colors_table.csv"
# 0.74.25.36: the clouds cover the whole globe, each region from its own geostationary satellite (the map picks by
# longitude, web/common/map.js cloudURL): GOES-West / GOES-East / Himawari through NASA GIBS, Meteosat through
# EUMETSAT's EUMETView. Their latest times come from small per-layer answers (GIBS DescribeDomains ~0.5 kB, one
# EUMETView layer's capabilities ~8 kB) - it was GIBS's whole 5.8 MB catalogue every 10 minutes.
GIBS_DOMAINS = ("https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/1.0.0/{layer}/default/GoogleMapsCompatible_Level6/"
                "all/{start}--{end}.xml")
GIBS_SATS = {"GOES-East": "GOES-East_ABI_Band13_Clean_Infrared", "GOES-West": "GOES-West_ABI_Band13_Clean_Infrared",
             "Himawari": "Himawari_AHI_Band13_Clean_Infrared"}
# Meteosat: the third generation first (Meteosat-12, 0 deg), the second generation if that layer is not there.
# The hourly image only: EUMETSAT's data policy makes hourly Meteosat data "Core" - free for any use, with
# "Contains modified EUMETSAT Meteosat data <year>" shown (the map's attribution line).
METEOSAT = (("mtg_fd:ir105_hrfi", "https://view.eumetsat.int/geoserver/mtg_fd/ir105_hrfi/ows?service=WMS&version=1.3.0"
             "&request=GetCapabilities"),
            ("msg_fes:ir108", "https://view.eumetsat.int/geoserver/msg_fes/ir108/ows?service=WMS&version=1.3.0"
             "&request=GetCapabilities"))
STAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
UA = "ATS-Trucker-Life/0.62 (+https://github.com/Shadow1719/ats-trucker-life)"
MAX_AGE = 1800


def game_night(game_minutes):
    if not isinstance(game_minutes, (int, float)) or not math.isfinite(game_minutes):
        return False
    hour = game_minutes % 1440 / 60
    return hour < 6 or hour >= 20


GAME_DAY = 172             # ATS always has the light of 21 June (i18n day_hint) - unless our daylight mod writes a date
SUNSET_DEG = -0.833        # the sun's top edge on the horizon (refraction included): sunset / sunrise


def summer_time(day_of_year: int) -> bool:
    """US daylight saving time, near enough by the day of the year (2nd Sunday of March to the 1st of November)."""
    return 70 <= day_of_year < 308


def sun_height(game_minutes, lat, day_of_year=GAME_DAY) -> float:
    """Degrees above the horizon at the game's clock and the truck's latitude. The clock is a local one with summer
    time (as the daylight mod writes it): an hour ahead of the sun from March to November."""
    decl = math.radians(23.44) * math.sin(math.radians(360.0 / 365.0 * (day_of_year - 81)))
    solar = game_minutes - (60 if summer_time(day_of_year) else 0)
    h = math.radians(15.0 * ((solar % 1440) / 60.0 - 12.0))
    phi = math.radians(float(lat))
    s = math.sin(phi) * math.sin(decl) + math.cos(phi) * math.cos(decl) * math.cos(h)
    return math.degrees(math.asin(max(-1.0, min(1.0, s))))


def map_dusk(game_minutes, lat=None, day_of_year=GAME_DAY) -> float:
    """2026-11-05 (the maintainer: "the map bright by day and dark at night in game, changing at sunset and sunrise"; then "45
    minutes is too long - 2 game minutes or less, no jump from one frame to the next"): 0 = day, 1 = night, switched at
    sunset / sunrise; the window fades the dark map in or out in a few seconds (map.js, about 2 game minutes).
    Without a position yet: the old fixed 20:00-06:00."""
    if lat is None or not isinstance(game_minutes, (int, float)) or not math.isfinite(game_minutes):
        return 1.0 if game_night(game_minutes) else 0.0
    return 1.0 if sun_height(game_minutes, lat, day_of_year) < SUNSET_DEG else 0.0


def map_night(game_minutes, lat=None, day_of_year=GAME_DAY) -> bool:
    return map_dusk(game_minutes, lat, day_of_year) >= 0.5


def ats_latlon(position):
    """Inverse spherical Lambert (ATS climate projection), [lat, lon]; mods may distort it.

    Constants: ATS climate definition / truckermudgeon maps projections.ts.
    No nearest-city snapping. This is an estimated correspondence, not surveyed road GPS.
    """
    if not isinstance(position, (list, tuple)) or len(position) != 3:
        return None
    x, _, z = position
    if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in (x, z)):
        return None
    r = 6370997.0
    p1, p2, p0 = map(math.radians, (33, 45, 39))
    n = math.log(math.cos(p1) / math.cos(p2)) / math.log(math.tan(math.pi/4+p2/2) / math.tan(math.pi/4+p1/2))
    f = math.cos(p1) * math.tan(math.pi/4+p1/2)**n / n
    rho0 = r * f / math.tan(math.pi/4+p0/2)**n
    xx, yy = x * .000176689948 * r * math.pi/180, z * -.00017706234 * r * math.pi/180
    rho = math.hypot(xx, rho0-yy)
    if rho == 0:
        return None
    lat = math.degrees(2*math.atan((r*f/rho)**(1/n))-math.pi/2)
    lon = -96 + math.degrees(math.atan2(xx, rho0-yy)/n)
    return [lat, lon] if -85 < lat < 85 and -180 < lon < 180 else None



def ats_north(position):
    """Where the game's north points on a north-up map at position, degrees clockwise from true north (the ATS
    projection turns it a few degrees east and west of the middle). None when the position is unknown."""
    a = ats_latlon(position)
    if not a:
        return None
    b = ats_latlon([position[0], position[1], position[2] - 2000])    # game north = -z
    if not b:
        return None
    la1, la2, dl = math.radians(a[0]), math.radians(b[0]), math.radians(b[1] - a[1])
    y = math.sin(dl) * math.cos(la2)
    x = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(dl)
    return math.degrees(math.atan2(y, x))


def ats_bearing(position, heading):
    """The truck's compass bearing on the map (degrees, 0 = north, clockwise). heading = the SDK's: 0..1,
    counter-clockwise from the game's north (0.25 = west)."""
    north = ats_north(position)
    if north is None or not isinstance(heading, (int, float)) or not math.isfinite(heading):
        return None
    return (north - heading * 360.0) % 360.0

def tile_point(ll, zoom=7):
    lat, lon = ll
    if not all(math.isfinite(v) for v in ll) or not (-85 < lat < 85 and -180 <= lon <= 180):
        raise ValueError("invalid coordinates")
    n = 256 * 2**zoom
    x = (lon+180)/360*n
    y = (1-math.asinh(math.tan(math.radians(lat)))/math.pi)/2*n
    return int(x)//256, int(y)//256, int(x)%256, int(y)%256


def current_sample(reading, ll, now=None):
    """Do not apply pre-teleport or old point samples while the worker catches up."""
    if not reading or not ll:
        return None
    now = time.time() if now is None else now
    if not 0 <= now-reading["at"] < 20:
        return None
    lat, lon = reading["sample_ll"]
    km = math.hypot((ll[0]-lat)*111.2, (ll[1]-lon)*111.2*math.cos(math.radians(lat)))
    return reading if km < 5 else None


def latest_frame(data, now):
    host = data.get("host", "")
    # Do not follow arbitrary hosts supplied in network metadata.
    if host not in ("https://tilecache.rainviewer.com", "https://maps.rainviewer.com"):
        raise ValueError("untrusted radar host")
    frames = [f for f in data.get("radar", {}).get("past", [])
              if isinstance(f.get("time"), (int, float)) and now-MAX_AGE <= f["time"] <= now+120
              and isinstance(f.get("path"), str) and re.fullmatch(r"/v2/radar/[A-Za-z0-9_-]{1,96}", f["path"])]
    if not frames:
        raise ValueError("no fresh observation")
    f = max(frames, key=lambda f: f["time"])
    return {"host": host, "path": f["path"], "time": int(f["time"])}


def latest_gibs_time(xml: bytes) -> str | None:
    """The newest COMPLETE time in a GIBS DescribeDomains answer ("start/end/PT10M,..." ranges): one step before the
    last range's end - GIBS lists the newest time while its tiles are still being made (many answer 404 for minutes;
    seen 2026-10-31 over Alaska)."""
    import calendar
    root = ET.fromstring(xml)
    best = None
    for dom in root.iter():
        if dom.tag.split("}")[-1] != "Domain" or not dom.text:
            continue
        for part in dom.text.split(","):
            bits = part.strip().split("/")
            stamp = bits[1] if len(bits) >= 2 else bits[0]
            if not STAMP.fullmatch(stamp) or (best is not None and stamp <= best[0]):
                continue
            step = re.fullmatch(r"PT(\d+)M", bits[2]) if len(bits) >= 3 else None
            start_ok = len(bits) >= 2 and STAMP.fullmatch(bits[0]) and bits[0] < stamp
            best = (stamp, int(step.group(1)) if step and start_ok else 0)
    if best is None:
        return None
    stamp, minutes = best
    if not minutes:
        return stamp
    t = calendar.timegm(time.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")) - minutes * 60
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def eumetview_time(xml: bytes) -> str | None:
    """The default (latest) time of the one layer in an EUMETView per-layer capabilities answer."""
    root = ET.fromstring(xml)
    for el in root.iter():
        if el.tag.split("}")[-1] == "Dimension" and el.get("name") == "time":
            stamp = (el.get("default") or "").strip()
            return stamp if STAMP.fullmatch(stamp) else None
    return None


def hourly(stamp: str | None) -> str | None:
    """The full hour at or before a time stamp (EUMETSAT's free "Core" Meteosat data is the hourly image)."""
    return f"{stamp[:13]}:00:00Z" if stamp and STAMP.fullmatch(stamp) else None


class RadarWeather:
    def __init__(self, fetch=None):
        self.fetch = fetch or self._http
        self.frame = None
        self.status = "waiting"
        self._checked = -1e20
        self._colours = {}
        self._images = OrderedDict()
        self.cloud_times = {}
        self._cloud_checked = -1e20

    @staticmethod
    def _http(url):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=8) as response:
            limit = 2_000_000
            data = response.read(limit+1)
        if len(data) > limit:
            raise ValueError("radar response too large")
        return data

    def refresh_clouds(self, now=None):
        """Use each provider's latest published satellite time, never a guessed now-minus-delay. A satellite that does
        not answer keeps its last time (GOES-East and -West are needed for the layer at all, as before)."""
        now = time.time() if now is None else now
        if now-self._cloud_checked < 600:
            return
        self._cloud_checked = now
        times = dict(self.cloud_times)
        fmt = "%Y-%m-%dT%H:%M:%SZ"
        start, end = time.strftime(fmt, time.gmtime(now - 6 * 3600)), time.strftime(fmt, time.gmtime(now + 3600))
        for sat, layer in GIBS_SATS.items():
            try:
                stamp = latest_gibs_time(self.fetch(GIBS_DOMAINS.format(layer=layer, start=start, end=end)))
                if stamp:
                    times[sat] = stamp
            except Exception:
                pass  # Keep the last known satellite frame, not a guessed replacement.
        for layer, url in METEOSAT:
            try:
                stamp = hourly(eumetview_time(self.fetch(url)))
            except Exception:
                stamp = None
            if stamp:
                times["Meteosat"], times["Meteosat_layer"] = stamp, layer
                break
        if "GOES-East" in times and "GOES-West" in times:
            self.cloud_times = times

    def refresh(self, now=None):
        now = time.time() if now is None else now
        if now-self._checked >= 60:
            self._checked = now
            try:
                candidate = latest_frame(json.loads(self.fetch(META)), now)
                if self.frame is None or candidate["time"] >= self.frame["time"]:
                    self.frame = candidate
                self.status = "ok"
            except Exception:
                self.status = "unavailable"
        if self.frame and now-self.frame["time"] > MAX_AGE:
            self.status = "stale"
        return self.frame

    def _image(self, url):
        if url in self._images:
            self._images.move_to_end(url)
            return self._images[url]
        from PIL import Image
        with Image.open(io.BytesIO(self.fetch(url))) as src:
            if src.size != (256, 256):
                raise ValueError("unexpected tile dimensions")
            image = src.convert("RGBA")
        self._images[url] = image
        while len(self._images) > 24:
            self._images.popitem(last=False)
        return image

    def _palette(self):
        if not self._colours:
            text = self.fetch(PALETTE).decode("utf-8-sig")
            for row in list(csv.reader(io.StringIO(text)))[1:]:
                if not row or not row[0].lstrip("-").isdigit():
                    continue
                dbz = int(row[0])
                if -32 <= dbz <= 95:
                    colour = bytes.fromhex(row[3].lstrip("#"))
                    if len(colour) == 4 and colour[3]:
                        self._colours[tuple(colour)] = dbz
            if not self._colours:
                raise ValueError("unknown radar palette")

    def read(self, ll, place, now=None):
        now = time.time() if now is None else now
        f = self.refresh(now)
        if not ll:
            self.status = "position_unknown"
            return None
        if not f or now-f["time"] > MAX_AGE:
            return None
        try:
            x, y, px, py = tile_point(ll)
            mask = self._image(f"{f['host']}/v2/coverage/0/256/7/{x}/{y}/0/0_0.png")
            if mask.getpixel((px, py))[3] > 127:
                self.status = "no_coverage"
                return None
            tile = self._image(f"{f['host']}{f['path']}/256/7/{x}/{y}/2/0_0.png")
            rgba = tile.getpixel((px, py))
            self._palette()
            if rgba[3] == 0:
                dbz = None
            else:
                # Unsmoothed tiles should match the published palette; unknown is not dry.
                dbz = self._colours.get(rgba)
                if dbz is None:
                    raise ValueError("unknown radar pixel")
            wet = dbz is not None and dbz >= 15
            # 0.73.16: the centre and its 8 neighbours - the median of the wet pixels is the rate, the
            # wet share and the strongest pixel (a nearby core) are kept apart; an unknown colour is not dry
            fp, n = [], 0
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    qx, qy = min(255, max(0, px + dx)), min(255, max(0, py + dy))
                    c = tile.getpixel((qx, qy))
                    n += 1
                    if c[3]:
                        v = self._colours.get(c)
                        if v is not None:
                            fp.append(v)
            fp_sorted = sorted(v for v in fp if v >= 5)
            fp_dbz = fp_sorted[len(fp_sorted) // 2] if fp_sorted else None
            # 0.67:  levels (NWS ~1 / 6 / 24 / 47 mm/h at 25 / 35 / 45 / 50 dBZ)
            intensity = (0.2 if dbz < 25 else 0.45 if dbz < 35 else 0.7 if dbz < 45 else 0.9 if dbz <= 50 else 1.0) if wet else 0.0
            self.status = "ok"
            return {"kind": "rain" if wet else "clear", "game": "bad" if wet else "nice",
                    "en": "Radar rain" if wet else "No radar precipitation",
                    "ro": "Radar rain" if wet else "No radar precipitation",   # English too (see live_weather.WMO)
                    "mm": None, "temp": None, "wind": None, "place": place or "Truck position",
                    "at": now, "sample_ll": ll, "frame_time": f["time"], "dbz": dbz,
                    "radar_intensity": intensity, "source": "radar", "covered": True, "fp_dbz": fp_dbz,
                    "wet_fraction": round(len([v for v in fp if v >= 15]) / n, 3), "core_dbz": max(fp) if fp else None}
        except Exception:
            self.status = "unavailable"
            return None
