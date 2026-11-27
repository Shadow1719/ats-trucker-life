"""0.65 / 2026-11-05: the service book (companion/maintenance.py) - the Mechanical addon's. It lived in duty_ui (Hours &
Logbook), so in Base the Maintenance card and "every gameplay card back to Default" failed with "no attribute
'_maint_init'", and the book never ticked without the hours addon. host._services_tick calls _maint_tick."""
from __future__ import annotations

from . import probe_dashboard


class MaintMixin:
    def _maint_init(self):
        from .maintenance import Maintenance, MaintConfig
        cfg = self.settings.get("maint_cfg") or {}
        self.maint_path = self.data_dir / "maintenance.json"
        self.maint = Maintenance.load(self.maint_path, MaintConfig(**{k: v for k, v in cfg.items()
                                                                      if k in MaintConfig.__dataclass_fields__}))
        self._maint_n = 0

    def _maint_truck(self, d):
        """(vehicle id, model, engine, gearbox, odometer km) of the truck now, or None when not known yet.
        0.74.23.41 (an audit): the book is this profile's truck (its plate from the save), not its configuration."""
        from .maintenance import vehicle_id
        cab = getattr(self, "cab", None) or {}
        parts = cab.get("parts") or {}
        odo = d.get("truck.odometer")
        #  S12: the cab detection (model + engine + gearbox from the save) is the needs addon's; without it
        # the game's own brand + name (telemetry) - the engine / gearbox families then fall back to the book's defaults
        model = cab.get("model") or f"{d.get('truck.brand') or ''} {d.get('truck.name') or ''}".strip() or None
        if not model or not isinstance(odo, (int, float)) or odo <= 0:
            return None
        lg = getattr(self, "ledger", None)
        plate = (getattr(self, "_fleet", None) or {}).get("player_truck")
        vid = vehicle_id(lg.profile if lg is not None else None, plate, model)
        return vid, model, parts.get("engine"), parts.get("transmission"), float(odo)

    def _maint_tick(self, d):
        if not hasattr(self, "maint"):
            self._maint_init()
        self._maint_n += 1
        if self._maint_n % 10 or not self.maint.config.enabled:
            return
        truck = self._maint_truck(d)
        if truck is None:
            return
        for s in self.maint.news(*truck):
            if self.maint.config.remind:
                self._toast(self.t("maint_" + s["state"], i=self.t("maint_i_" + s["item"]), m=s["since_mi"]),
                            "road", "warn", self.t("maint_card"), "warn" if s["state"] == "due" else "bad")
            self._log(f"Maintenance: {s['item']} {s['state']} ({s['since_mi']} mi since, every {s['every_mi']} mi)")
        if self._maint_n % 600 == 0:
            self.maint.save(self.maint_path)

    def _maint_pretrip_note(self):
        """The walk-around also looks at the service book: overdue items as a warning."""
        if not hasattr(self, "maint") or not self.maint.config.enabled:
            return
        d = probe_dashboard.telemetry()
        truck = self._maint_truck(d)
        late = self.maint.overdue(*truck) if truck else []
        if late:
            self._toast(self.t("maint_pretrip", i=", ".join(self.t("maint_i_" + i) for i in late)), "road", "warn",
                        self.t("pretrip_title"), "bad")

    def maint_service(self, item):
        """A service done (the v5 Done button / the web UIs): booked at the truck's odometer, charged when costs are on."""
        if not hasattr(self, "maint"):
            self._maint_init()
        d = probe_dashboard.telemetry()
        truck = self._maint_truck(d)
        if truck is None:
            return None
        m = self.maint
        cost = m.serviced(*truck[:4], item, truck[4])
        m.save(self.maint_path)
        if cost and hasattr(self, "_ow_expense"):
            self._ow_expense("misc", cost * 100, f"Maintenance: {self.t('maint_i_' + item)}", d.get("game.time"))
        self._log(f"Maintenance: {item} done" + (f", ${cost}" if cost else ""))
        return cost

    def maint_rows(self):
        """For the web UIs: the truck and its service items (None when the truck is not known yet)."""
        from .maintenance import ENGINES, GEARBOXES, family
        if not hasattr(self, "maint"):
            self._maint_init()
        d = probe_dashboard.telemetry()
        truck = self._maint_truck(d)
        if truck is None:
            return None
        vid, model, engine, gearbox, odo = truck
        fe, fg = family(engine, ENGINES), family(gearbox, GEARBOXES)
        return {"truck": f"{model} · {fe[0] if fe else engine or '?'} · {fg[0] if fg else gearbox or '?'}",
                "items": [{"item": st["item"], "name": self.t("maint_i_" + st["item"]), "since": st["since_mi"],
                           "every": st["every_mi"], "state": st["state"], "state_text": self.t("maint_s_" + st["state"]),
                           "cost": st["cost"] if self.maint.config.costs else 0}
                          for st in self.maint.status(vid, model, engine, gearbox, odo)]}


__all__ = ["MaintMixin"]
