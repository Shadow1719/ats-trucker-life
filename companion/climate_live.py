"""0.74.23.13: the sky & weather live dials (the maintainer 2026-10-28: "SPF 1.2.7 has a ton of options, you'd be an idiot not
to use them"; "do it NOW so I can test"). SPF's climate API writes every sun-profile attribute of the game's climate in
memory; probe 0.8.88 (live_climate.hpp "CLIMATE mul <Name>=<factor>") multiplies the extra ones - fog, sun shafts, the
sun's opacity / shadow / colour / halo, bloom's threshold, rain and snow intensity, cloud shadows - by our dials, on
every profile and variation, originals kept and put back on off. Here: the dials (%), the command, the status."""
from __future__ import annotations

# (setting id, the probe's attribute name, default %, lo, hi)
DIALS = (
    ("fog_density", "FogDensity", 100, 0, 400),
    ("fog_color", "FogColor", 100, 20, 250),
    ("sunshaft_size", "SunshaftSize", 100, 0, 400),
    ("sunshaft_color", "SunshaftColor", 100, 0, 300),
    ("sun_opacity", "SunOpacity", 100, 0, 200),
    ("sun_shadow", "SunShadowStrength", 100, 0, 200),
    ("sun_color", "SunColor", 100, 20, 250),
    ("sun_halo", "SunHaloColor", 100, 0, 300),
    ("bloom_threshold", "BloomThreshold", 100, 20, 300),
    ("rain", "RainIntensity", 100, 0, 300),
    ("snow", "SnowIntensity", 100, 0, 300),
    ("cloud_shadow", "CloudShadowWeight", 100, 0, 300),
    ("sky_bottom", "SkyBottomColor", 100, 20, 250),
    ("color_balance", "ColorBalance", 100, 20, 250),
)
DEFAULTS = {"on": False, **{d[0]: d[2] for d in DIALS}}


def settings(raw) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    out = {"on": bool(raw.get("on", False))}
    for sid, _name, default, lo, hi in DIALS:
        try:
            out[sid] = min(max(int(float(raw.get(sid, default))), lo), hi)
        except (TypeError, ValueError):
            out[sid] = default
    return out


def commands(cfg: dict) -> list:
    """What the probe gets: the multipliers that differ from 1 (every other name back to 1), then on / off."""
    parts = []
    for sid, name, _d, _lo, _hi in DIALS:
        parts.append(f"{name}={cfg[sid] / 100.0:.2f}")
    return ["CLIMATE mul " + " ".join(parts), "CLIMATE on" if cfg["on"] else "CLIMATE off"]


class ClimateLiveMixin:
    def _cl_cfg(self) -> dict:
        return settings(self.settings.get("climate_live_cfg"))

    def _cl_send(self, cmds) -> bool:
        from . import probe_dashboard
        try:
            return all(probe_dashboard.send_command(c) for c in cmds)
        except Exception:  # noqa: BLE001
            return False

    def _cl_apply(self) -> str:
        cfg = self._cl_cfg()
        cmds = commands(cfg)
        ok = self._cl_send(cmds)
        changed = [f"{n} {cfg[s]} %" for s, n, d, _lo, _hi in DIALS if cfg[s] != d]
        text = (self.t("cl_sent", n=len(changed), what=", ".join(changed) or "-") if ok else self.t("sky_no_probe")) if cfg["on"] else \
            (self.t("cl_off_sent") if ok else self.t("sky_no_probe"))
        return self.feature_status("climate_live", text)

    def _cl_state(self) -> str:
        """The card's line when it opens: on / off and the dials away from 100 (nothing sent)."""
        cfg = self._cl_cfg()
        changed = [f"{n} {cfg[s]} %" for s, n, d, _lo, _hi in DIALS if cfg[s] != d]
        return self.t("cl_state_on" if cfg["on"] else "cl_state_off", what=", ".join(changed) or "-")

    def _cl_reset(self) -> str:
        self.settings.set("climate_live_cfg", dict(DEFAULTS))
        return self._cl_apply()

    def _cl_status(self) -> str:
        ok = self._cl_send(["CLIMATE status", "CLIMATE names"])
        return self.feature_status("climate_live", self.t("cl_status_sent") if ok else self.t("sky_no_probe"))
