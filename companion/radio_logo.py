"""0.73.4: the station's logo for the phone's radio line.

The station data may carry a `logo` URL. The logo is fetched once in the background, cut to a 64 x 64 PNG
(transparent padding, kept in proportion) and cached in the app's data folder (radio-logos/<id>.png). For the phone it
is copied into one of two atomic slots, phone-map/radio-logo-<0|1>.png, as the map frames are; the probe reads only
those two fixed paths. No logo (none in the data, or it failed) = the phone draws the call letters in a badge.
"""
from __future__ import annotations

import io
import os
import re
import threading
import time
import urllib.request
from pathlib import Path

SIZE = 64
MAX_BYTES = 2 * 1024 * 1024
UA = "ATSTruckerLife (radio logo)"


class RadioLogos:
    def __init__(self, data_dir: Path, fetch=None):
        self.cache = Path(data_dir) / "radio-logos"
        self.slots = Path(data_dir) / "phone-map"
        self.fetch = fetch or self._fetch
        self.lock = threading.Lock()
        self.busy: set = set()
        self.failed: dict = {}                      # id -> when (retry after an hour)
        self.slot, self.shown, self.rev = 1, None, ""

    @staticmethod
    def _fetch(url: str) -> bytes:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=10) as r:
            data = r.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise OSError("logo too big")
        return data

    def _file(self, sid: str) -> Path:
        return self.cache / (re.sub(r"[^A-Za-z0-9._-]", "_", sid) + ".png")

    def _make(self, sid: str, url: str) -> None:
        try:
            from PIL import Image
            img = Image.open(io.BytesIO(self.fetch(url)))
            if getattr(img, "n_frames", 1) > 1:
                img.seek(0)
            img = img.convert("RGBA")
            img.thumbnail((SIZE, SIZE), Image.LANCZOS)
            out = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
            out.paste(img, ((SIZE - img.width) // 2, (SIZE - img.height) // 2))
            self.cache.mkdir(parents=True, exist_ok=True)
            tmp = self._file(sid).with_suffix(".tmp")
            out.save(tmp, format="PNG")
            os.replace(tmp, self._file(sid))
        except Exception:  # noqa: BLE001 - any bad logo: the badge instead
            with self.lock:
                self.failed[sid] = time.monotonic()
        finally:
            with self.lock:
                self.busy.discard(sid)

    def fields(self, st: dict | None) -> dict:
        """The phone fields for this station's logo: radio_logo_slot / radio_logo_rev (empty rev = no logo)."""
        sid, url = (st or {}).get("id"), (st or {}).get("logo")
        if not sid or not url or not str(url).startswith(("http://", "https://")):
            return {"radio_logo_rev": ""}
        f = self._file(sid)
        if not f.exists():
            with self.lock:
                bad = self.failed.get(sid)
                if sid in self.busy or (bad is not None and time.monotonic() - bad < 3600):
                    return {"radio_logo_rev": ""}
                self.busy.add(sid)
            threading.Thread(target=self._make, args=(sid, url), daemon=True).start()
            return {"radio_logo_rev": ""}
        if self.shown != sid:
            try:
                self.slots.mkdir(parents=True, exist_ok=True)
                slot = 1 - self.slot
                target = self.slots / f"radio-logo-{slot}.png"
                tmp = target.with_suffix(".tmp")
                tmp.write_bytes(f.read_bytes())
                os.replace(tmp, target)
                self.slot, self.shown, self.rev = slot, sid, str(time.time_ns())
            except OSError:
                return {"radio_logo_rev": ""}
        return {"radio_logo_slot": self.slot, "radio_logo_rev": self.rev}
