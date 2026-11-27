"""0.74.26 (docs/ADDONS.md): the Addons tab's side in the app - what is installed, install from a file, on / off and
the restart that applies it. Base's own data folder holds the addons; the dev app started by the Dev addon is told
where it is (TL_BASE_DATA, TL_BASE_EXE), so the same tab switches back to Base from there."""
from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

from . import addons, free_addons, ui_state


def base_exe() -> str | None:
    """Base's EXE when this app was started by the Dev addon (else None)."""
    exe = os.environ.get("TL_BASE_EXE")
    return exe if exe and Path(exe).is_file() else None


class AddonsMixin:
    ACTION_HANDLERS = ((1500, "_act_devaddon_base"),)

    def _act_devaddon_base(self, fid, action, arg):
        """The dev app started by the Dev addon: the addon off, Base starts on its own (and its core goes back in)."""
        if action != "devaddon_base":
            return False
        addons.set_enabled(self._addons_data(), "dev", False)
        self._addons_restart()
        return True

    def _addons_data(self) -> Path:
        return Path(os.environ.get("TL_BASE_DATA") or self.data_dir)

    def addons_list(self) -> list[dict]:
        import time
        now = time.monotonic()
        cached = getattr(self, "_addons_cache", None)
        if cached and now - cached[0] < 5:                # the signature check is ~10 ms: not on every refresh
            return cached[1]
        try:
            got = addons.installed(self._addons_data())
        except OSError:
            got = []
        out = [{k: a[k] for k in ("id", "name", "version", "kind", "description", "on")} for a in got]
        self._addons_cache = (now, out)
        return out

    def addon_cmd(self, req: dict) -> None:
        what = req.get("what")
        if what == "install":
            self._addon_install()
        elif what == "toggle" and isinstance(req.get("id"), str):
            addons.set_enabled(self._addons_data(), req["id"], bool(req.get("on")))
            self._addons_cache, self._addons_pending = None, True
            self._log(f"Addons: {req['id']} {'on' if req.get('on') else 'off'} - applied at the next start")
            self._addons_feed()
        elif what == "restart":
            self._addons_restart()
        elif what == "free" and req.get("id") in [f[0] for f in free_addons.FREE]:
            self._free_set(req["id"], bool(req.get("on")))
        elif what == "source":                      # "Based on real life": only a link the catalog names opens
            from .addon_catalog import BASIS
            try:
                url = BASIS[req["id"]]["sources"][int(req.get("i"))][1]
            except (KeyError, IndexError, TypeError, ValueError):
                url = ""
            if url.startswith("https://"):
                import webbrowser
                webbrowser.open(url)
        elif what in ("licence_activate", "licence_deactivate", "licence_download") and req.get("id") in self._paid_ids():
            self._licence_cmd(what, req["id"], str(req.get("key") or ""))
        elif what in ("patreon_connect", "patreon_disconnect"):
            self._patreon_cmd(what)
        elif what == "patreon_name":
            from . import early_access
            data, show = self._addons_data(), bool(req.get("show"))

            def done(res, exc):
                self._pt_msg = ("Your Patreon name is in the Supporters list." if res and res.get("ok") and res.get("name")
                                else "Your name is not shown." if res and res.get("ok")
                                else early_access.message((res or {}).get("error") or "error"))
                self._supporters_at = 0                      # the list read again
                self._addons_feed()
            self._run(lambda: early_access.show_name(data, show), done)
        elif what == "buy" and req.get("id") in self._paid_ids():
            self._buy(req["id"])
        elif what == "lab":                              # 2026-11-05: the LAB switch of the paying Patreon tiers
            from . import early_access
            if early_access.lab(self._addons_data()) or not self._lab_gated():
                self.settings.set("scope_lab", bool(req.get("on")))
                self._lab_gate()
                self._log(f"LAB: {'shown' if req.get('on') else 'hidden'}")
            self._addons_feed()
        elif what == "module" and req.get("id") in self._module_ids():
            from . import feature_addons             # 0.74.26 (docs/FRAMEWORK.md): applied at the next start
            feature_addons.set_on(self._addons_data(), req["id"], bool(req.get("on")))
            if req["id"] == "physics":                   # 0.76.1: one addon - its brakes mod follows the switch
                on = bool(req.get("on"))
                self.settings.set("phys_want", on)
                if not on or hasattr(self, "_physics_build"):   # switched on from off: built at the next start
                    self._fa_wait = dict(getattr(self, "_fa_wait", {}), brakes=on)
                    self._free_addons_tick(reschedule=False)
            self._addons_pending = True
            self._log(f"Addons: {req['id']} {'on' if req.get('on') else 'off'} - applied at the next start")
            self._addons_feed()

    # -- 2026-11-03: the paid addons' licences (licences.py, services/licence-worker) ---------------------------------
    def _paid_ids(self) -> set:
        from . import edition
        from .addon_catalog import CATALOG
        return {c["id"] for c in CATALOG if c["kind"] == "paid" and c["ready"] and (not c.get("test") or edition.dev())}

    def _buy(self, addon: str):
        """2026-11-05 (the maintainer: "after you paid, can the app validate the licence by itself?"): the Worker's checkout
        for this PC; the app waits for the payment and activates the key itself (licences.buy). An addon the Worker
        cannot sell yet falls back to the catalog's checkout link (the key then typed from the e-mail)."""
        from . import early_access, licences
        from .addon_catalog import CATALOG
        busy = getattr(self, "_lic_busy", set())
        if addon in busy:
            return
        self._lic_busy = busy | {addon}
        self._lic_msg = dict(getattr(self, "_lic_msg", {}), **{addon: "Waiting for the payment in the browser - the "
                             "addon activates by itself. (Or type the key from the Polar e-mail.)"})
        self._addons_feed()
        data = self._addons_data()
        tok = early_access.load(data).get("token") if early_access.discount(data) else None

        def done(res, exc):
            self._lic_busy = self._lic_busy - {addon}
            res = res or {}
            msg = f"{type(exc).__name__}: {exc}" if exc else res.get("message", "")
            if res.get("error") == "not_set_up":
                url = next((c.get("buy") or "" for c in CATALOG if c["id"] == addon), "")
                if url.startswith("https://"):           # only the checkout link the catalog names
                    import webbrowser
                    webbrowser.open(url)
                    msg = "Buy it on the Polar page, then type the key from the e-mail here."
            if res.get("bought"):
                self._log(f"Licences: {addon} bought and activated")
                if hasattr(self, "_toast"):
                    self._toast("Bought - the addon is installed. Restart the app to use it.", "road", "info",
                                "Addons", "info")
            if res.get("installed"):
                self._addons_pending = True
            self._lic_msg[addon], self._addons_cache = msg, None
            self._addons_feed()
        self._run(lambda: licences.buy(data, addon, tok, log=self._log), done)

    def _licence_cmd(self, what: str, addon: str, key: str):
        from . import licences
        busy = getattr(self, "_lic_busy", set())
        if addon in busy:
            return
        self._lic_busy = busy | {addon}
        self._lic_msg = dict(getattr(self, "_lic_msg", {}), **{addon: {"licence_activate": "Activating...",
                             "licence_deactivate": "Freeing this PC's slot...", "licence_download": "Downloading..."}[what]})
        self._addons_feed()
        data = self._addons_data()

        def work():
            if what == "licence_activate":
                return licences.activate(data, addon, key, log=self._log)
            if what == "licence_download":
                return licences.download_again(data, addon, log=self._log)
            r = licences.deactivate(data, addon, log=self._log)
            return dict(r, message="Moved off this PC - type the key on the new one." if r.get("freed")
                        else "Off on this PC; the slot is freed as soon as the licence server can be reached.")

        def done(res, exc):
            self._lic_busy = self._lic_busy - {addon}
            msg = f"{type(exc).__name__}: {exc}" if exc else (res or {}).get("message", "")
            if exc:
                self._log(f"Licences: {addon} {what} failed - {msg}")
            if (res or {}).get("installed") or what == "licence_deactivate":
                self._addons_pending = True
            self._lic_msg[addon], self._addons_cache = msg, None
            self._addons_feed()
        self._run(work, done)

    # -- 2026-11-04 (step 4): the dev tier (the maintainer's Patreon account) gets every paid addon ---------------------------
    def _dev_addons_tick(self):
        """The paid addons not here yet, from the licence server (the same signed packages a buyer gets)."""
        from . import addon_updates, early_access, modules
        data = self._addons_data()
        if not early_access.dev(data) or getattr(self, "_dev_addons_busy", False):
            return
        tok = early_access.load(data).get("token")
        extra = (Path(sys.executable).parent,) if getattr(sys, "frozen", False) else ()
        self._dev_addons_busy = True

        def done(res, exc):
            self._dev_addons_busy = False
            if exc:
                self._log(f"Addons (dev): not checked ({type(exc).__name__}: {exc})")
                return
            if res:
                names = ", ".join(f"{a} {v}" for a, v in res)
                self._addons_pending = True
                self._log(f"Addons (dev): {names} installed - restart the app to use them")
                if hasattr(self, "_toast"):
                    self._toast(f"Installed: {names}. Restart the app to use them.", "road", "info", "Addons", "info")
                self._addons_feed()
        self._run(lambda: addon_updates.dev_missing(data, modules.PAID, tok, addon_updates.early_get_from_server,
                                                    extra=extra, log=self._log), done)

    # -- 2026-11-04: each addon updated on its own (addon_updates.py) ------------------------------------------------
    def _addon_update_tick(self, reschedule=True):
        """Every 6 h a look, at most one check a day: newer signed addons into the data folder (the next start loads
        them); early ones with the Patreon early token; paid ones with this PC's licence (0.79.0: every build reads its
        update channel's catalog - before, the Base apps had no place and never looked)."""
        import time
        if reschedule and hasattr(self, "root"):
            self.root.after(6 * 3600 * 1000, self._addon_update_tick)
        if not getattr(self, "_dev_addons_checked", False):      # 2026-11-04: once a run, the dev tier's paid addons
            self._dev_addons_checked = True
            self._dev_addons_tick()
        if self.settings.get("addon_auto_update") is False or getattr(self, "_addon_upd_busy", False):
            return
        if time.time() - float(self.settings.get("addon_update_at") or 0) < 20 * 3600:
            return
        from . import addon_updates, early_access, licences
        from .ade import VERSION
        data = self._addons_data()
        extra = (Path(sys.executable).parent,) if getattr(sys, "frozen", False) else ()
        c = early_access.valid(data)
        tok = early_access.load(data).get("token") if c else None
        tier = (c or {}).get("tier") or ("member" if c else None)
        # 0.79.0: the update channel's catalog on the licence server (a dev build's own place, if it has one, first);
        # the test channel only with the dev tier's token, as the app's own updates
        where = self.settings.get("addon_update_src") or ""
        test = self.settings.get("update_channel") == "test" and tier == "dev"
        src = addon_updates.Source(where) if where else addon_updates.Source(
            addon_updates.channel_url("test" if test else "public"), token=tok)   # 2026-11-09: public asks for a paying patron's token too
        self._addon_upd_busy = True

        def done(res, exc):
            self._addon_upd_busy = False
            self.settings.set("addon_update_at", time.time())
            if exc:
                self._log(f"Addon updates: not checked ({type(exc).__name__}: {exc})")
                return
            if res:
                names = ", ".join(f"{a} {v}" for a, v in res)
                self._addons_pending = True
                self._log(f"Addon updates: {names} installed - restart the app to use them")
                if hasattr(self, "_toast"):
                    self._toast(f"Updated: {names}. Restart the app to use them.", "road", "info", "Addons", "info")
                self._addons_feed()
        self._run(lambda: addon_updates.run(data, src, extra, tok, tier, addon_updates.early_get_from_server,
                                            log=self._log, app_version=VERSION,
                                            licensed_get=lambda aid: licences.update_package(data, aid, log=self._log)),
                  done)

    def _licence_tick(self, reschedule=True):
        """About each hour: the tokens refreshed while online (a refund / revocation ends the licence here); the
        Patreon early access renewed weekly the same way (early_access.py)."""
        if reschedule and hasattr(self, "root"):
            self.root.after(3600 * 1000, self._licence_tick)
        from . import early_access, licences
        data = self._addons_data()
        self._lab_gate()
        if early_access.load(data).get("token"):
            self._run(lambda: early_access.tick(data, log=self._log), lambda res, exc: self._addons_feed() if res else None)
        if not licences.load(data):
            return
        self._run(lambda: licences.tick(data, log=self._log), lambda res, exc: self._addons_feed() if res else None)

    # -- 2026-11-04: Patreon early access (early_access.py, the Worker's /v1/patreon/*) --------------------------------
    def _patreon_cmd(self, what: str):
        from . import early_access
        data = self._addons_data()
        if getattr(self, "_pt_busy", False):
            return
        if what == "patreon_disconnect":
            self._pt_msg = "Patreon disconnected."
            self._run(lambda: early_access.disconnect(data, log=self._log), lambda res, exc: self._addons_feed())
            return
        self._pt_busy, self._pt_msg = True, early_access.message("pending")
        self._addons_feed()

        def done(res, exc):
            self._pt_busy = False
            t = (res or {}).get("tier") if res and res.get("ok") else None
            self._pt_msg = ("Connected as a free follower: the news and screenshots are on Patreon. Early access "
                            "and the LAB come with the $3 tier; the $5 tier adds 25% off the paid addons."
                            if t == "follower" else
                            "Connected - early access, the LAB and 25% off the paid addons are on. Restart the app "
                            "to load the early addons." if t == "plus" else
                            "Connected - early access and the LAB are on. Restart the app to load the early addons."
                            if t else (res or {}).get("message") or f"{type(exc).__name__}: {exc}")
            self._lab_gate()
            if res and res.get("ok"):
                self._addons_pending = True
                if res.get("tier") == "dev":
                    self._pt_msg = "Connected - dev access: every addon, paid ones too. They download now."
                    self._dev_addons_tick()
            self._addons_feed()
        self._run(lambda: early_access.connect(data, log=self._log), done)

    def _lab_gated(self) -> bool:
        from . import release_scope
        return release_scope._base()

    def _lab_gate(self):
        """2026-11-05: the LAB (release_scope) only for the paying Patreon tiers in a Base build."""
        from . import early_access, release_scope
        release_scope.LAB_OK = early_access.lab(self._addons_data())

    def patreon_block(self) -> dict:
        import time
        from . import early_access
        self._lab_gate()
        st = early_access.status(self._addons_data())
        if hasattr(self, "_run") and time.monotonic() - getattr(self, "_supporters_at", -1e9) > 3600 \
                and not getattr(self, "_supporters_busy", False):
            self._supporters_at, self._supporters_busy = time.monotonic(), True     # the names, once an hour

            def got(res, exc):
                self._supporters_busy = False
                if isinstance(res, list):
                    self._supporters = res
                    self._addons_feed()
            self._run(early_access.supporters, got)
        return dict(st, busy=bool(getattr(self, "_pt_busy", False)), status=getattr(self, "_pt_msg", ""),
                    supporters=list(getattr(self, "_supporters", [])),
                    lab_on=bool(self.settings.get("scope_lab")) if hasattr(self, "settings") else False)

    def _licence_row(self, addon: str) -> dict:
        from . import licences
        c = licences.valid(self._addons_data(), addon)
        here = any(a["id"] == addon for a in self.addons_list())
        return {"licensed": c is not None, "installed": here, "busy": addon in getattr(self, "_lic_busy", set()),
                "status": getattr(self, "_lic_msg", {}).get(addon, "")}

    def _module_ids(self) -> set:
        """The Framework's own free addons this run can switch (none in the dev app: it always has them all)."""
        from . import modules
        return {m.id for m in modules.MODULES if m.removable} if modules.ACTIVE is not None else set()

    # -- 0.74.26: the free addons (free_addons.py): Brakes & weight, Tyre wear, Truck dirt ---------------------------
    def _free_plugins(self):
        fp = getattr(self, "_fa_plugins", None)
        if fp is None:                                   # the game folder found once (the Steam libraries are slow)
            from . import updater
            from .autostart import find_ats_dir
            ats = find_ats_dir()
            if ats is None:
                return None
            fp = self._fa_plugins = free_addons.FreePlugins(ats / "bin" / "win_x64" / "plugins", self.data_dir,
                                                            updater.ats_running, log=self._log)
        return fp

    def _free_on(self, addon: str) -> bool:
        if addon == "brakes":
            return bool(hasattr(self, "_physics_part") and self._physics_part().is_file())
        if addon == "motioncab":                          # the components keep it in / park it (spf_components.py)
            return self.settings.get("cam_motioncab") is not False
        return bool(self.settings.get("fa_" + addon))

    def _free_set(self, addon: str, on: bool):
        if addon == "brakes":
            if not hasattr(self, "_act_physics"):
                self._log("Free addons: Brakes & weight needs the Physics addon (switched off or not in this build)")
                return
            self._fa_wait = dict(getattr(self, "_fa_wait", {}), brakes=on)
        elif addon == "motioncab":
            self.settings.set("cam_motioncab", on)       # the components tick (each minute, ATS closed) does it
        else:
            self.settings.set("fa_" + addon, on)
        self._log(f"Free addons: {addon} {'on' if on else 'off'}")
        self._free_addons_tick(reschedule=False)

    def _free_addons_tick(self, reschedule=True):
        """Every minute (and at once after a switch): what is switched on goes in, what is off goes out - ATS closed."""
        if reschedule and hasattr(self, "root"):
            self.root.after(60000, self._free_addons_tick)
        if getattr(self, "_fa_busy", False):
            return
        from . import updater
        fp = self._free_plugins()
        want = {a: bool(self.settings.get("fa_" + a)) for a in free_addons.PLUGINS}
        brakes = getattr(self, "_fa_wait", {}).get("brakes")
        todo = fp.todo(want) if fp is not None else []
        if brakes is not None and brakes == self._free_on("brakes"):
            self._fa_wait.pop("brakes", None)
            brakes = None
        if not todo and brakes is None:
            self._addons_feed()
            return
        if updater.ats_running():
            self._fa_status = "ats"
            self._addons_feed()
            return
        self._fa_busy, self._fa_status = True, "busy"
        self._addons_feed()

        def work():
            for addon, on in todo:
                (fp.install if on else fp.remove)(addon)
            if brakes is True and hasattr(self, "_physics_build"):     # the physics addon's (set only with it)
                self._physics_build(force=True)
            elif brakes is False:
                from . import physics_mod as pm
                pm.remove()
            return len(todo) + (brakes is not None)

        def done(res, exc):
            self._fa_busy = False
            self._fa_status = f"error: {exc}" if exc else None
            if exc:
                self._log(f"Free addons: {type(exc).__name__}: {exc}")
            self._fa_wait = {}
            if hasattr(self, "_physics_done") and brakes is not None:
                self._phys_state = None
            self._addons_feed()
        self._run(work, done)

    def catalog_list(self) -> list[dict]:
        """0.74.26 (the maintainer: "every addon visible - install the free ones, buy the paid ones"): addon_catalog.CATALOG with
        the free ones' state."""
        from .addon_catalog import CATALOG
        free = {x["id"]: x for x in self.free_list()}
        out = []
        mods, paid = self._module_ids(), self._paid_ids()
        for c in CATALOG:
            if c.get("module"):
                if c["id"] not in mods:
                    continue
                from . import feature_addons, modules
                on, loaded = feature_addons.is_on(self._addons_data(), c["id"]), c["id"] in (modules.ACTIVE or ())
                here = feature_addons.present(modules.BY_ID[c["id"]])     # not in this build: "Coming soon"
                out.append({k: c[k] for k in ("id", "name", "by", "description", "kind", "glyph")} |
                           {"ready": here, "on": on and here, "module": True,
                            "status": "" if not here or on == loaded else "applied at the next start"})
                continue
            if c["kind"] == "paid":
                if c.get("test") and c["id"] not in paid:
                    continue                             # the licence test row: the dev app only
                out.append({k: c[k] for k in ("id", "name", "by", "description", "kind", "glyph")} |
                           {"ready": c["id"] in paid, "on": False, "test": bool(c.get("test")), "buy": True,
                            "features": list(c.get("features") or ())} |
                           (self._licence_row(c["id"]) if c["id"] in paid else {"status": ""}))
                continue
            row = dict(free.get(c["id"]) or {"id": c["id"], "name": c["name"], "by": c["by"],
                                               "description": c["description"], "on": False, "status": ""})
            row.update(kind=c["kind"], ready=c["ready"] and c["id"] in free, glyph=c["glyph"],
                       features=list(c.get("features") or ()))
            if c["id"] == "brakes" and not hasattr(self, "_act_physics"):
                # FW-06: the brakes mod is built by the physics addon - without it an "Install" would do nothing
                row.update(ready=False, on=False, requires=["physics"], blocked="Needs Physics",
                           status="Switch on Physics (Brakes & weight) above, then restart the app.")
            out.append(row)
        for r in out:
            r["state"] = self._addon_state(r)
        return out

    @staticmethod
    def addon_state(r: dict, loaded: bool | None = None) -> str:
        """2026-11-05 (the maintainer: "active ones coloured differently from inactive ones, and one that waits for a
        restart"): one state per addon row, coloured the same everywhere in the tab -
        active (green) / pending (amber: applied at the next start, or a download / ATS to close) / off (grey) /
        blocked (red: it cannot work as things are) / buy (gold: a paid addon not owned) / soon (dim)."""
        if r.get("blocked"):
            return "blocked"
        if r.get("kind") == "paid":
            if not r.get("ready"):
                return "soon"
            if r.get("busy"):
                return "pending"
            if r.get("installed") or r.get("licensed"):
                return "active" if r.get("installed") and loaded is not False else "pending"
            return "buy"
        if not r.get("ready"):
            return "soon"
        if r.get("module"):
            return "pending" if r.get("status") else ("active" if r.get("on") else "off")
        if r.get("status") in ("to do", "waiting for ATS to close", "an update waits"):
            return "pending"
        return "active" if r.get("on") else "off"

    def _addon_state(self, r: dict) -> str:
        loaded = None
        if r.get("kind") == "paid":
            from . import modules
            loaded = None if modules.ACTIVE is None else r["id"] in modules.ACTIVE
        return self.addon_state(r, loaded)

    def free_list(self) -> list[dict]:
        fp = self._free_plugins()
        out = []
        for addon, name, by, text in free_addons.FREE:
            on = getattr(self, "_fa_wait", {}).get(addon, self._free_on(addon))
            st = ""
            if addon == "motioncab" and fp is not None:
                st = self._motioncab_status(fp.plugins, on)
            if addon in free_addons.PLUGINS and fp is not None:
                s = fp.state(addon)
                st = {"installed": f"v{free_addons.PLUGINS[addon]['version']} in the game", "old": "an update waits"}.get(s, "")
                if on and s != "installed" or not on and addon in fp.installed():
                    st = "waiting for ATS to close" if getattr(self, "_fa_status", None) == "ats" else "to do"
            out.append({"id": addon, "name": name, "by": by, "description": text, "on": bool(on), "status": st})
        return out

    def _motioncab_status(self, plugins, on: bool) -> str:
        from . import updater
        from .spf_components import COMPONENTS
        there = (Path(plugins) / COMPONENTS["motioncab"]["folder"]).is_dir()
        if there == on:
            return f"v{COMPONENTS['motioncab']['version']} in the game" if on else ""
        return "waiting for ATS to close" if updater.ats_running() else "within a minute"

    def _addons_feed(self):
        if hasattr(self, "_web_feed"):
            self._web_feed(force=True)

    def _addon_install(self):
        from tkinter import filedialog
        path = filedialog.askopenfilename(parent=self.root, title="Install an addon",
                                          filetypes=(("Trucker Life addon", "*.tladdon"), ("All files", "*.*")))
        if not path:
            return
        self._addons_busy = "Installing..."
        self._addons_feed()

        def work():
            try:
                m = addons.install(Path(path), self._addons_data(), log=self._log)
                msg = f"{m.get('name') or m['id']} {m.get('version', '')} installed - switch it on in Installed packages (above)"
            except Exception as e:  # noqa: BLE001 - shown in the tab, nothing installed
                msg = f"Not installed: {e}"
                self._log(f"Addons: {msg}")
            self.root.after(0, lambda: self._addons_done(msg))
        threading.Thread(target=work, daemon=True).start()

    def _addons_done(self, msg):
        self._addons_busy, self._addons_cache = msg, None
        self._addons_feed()

    def _addons_restart(self):
        """Start Base again (it hands over to the Dev addon when that is on) and close this app."""
        exe = base_exe() or (sys.executable if getattr(sys, "frozen", False) else None)
        if exe is None:                                  # Base from source (a source checkout): the usual relaunch
            return self._relaunch() if hasattr(self, "_relaunch") else None
        from .host import start_after_exit
        try:
            start_after_exit(exe)
        except OSError as e:
            self._log(f"Addons: restart failed ({e})")
            return
        self._log("Addons: restarting through Base")
        if hasattr(self, "close_for_restart"):
            self.close_for_restart()
        else:
            self.root.after(300, getattr(self, "on_close", None) or self.root.destroy)


def cards() -> list:
    """The "Dev addon" card - only in the dev app that Base started (settings_schema loads this by name)."""
    if base_exe() is None:
        return []
    from .settings_schema import Feature
    return [(1, Feature("dev_addon", "general", "devaddon_card", "devaddon_hint",
                        actions=(("devaddon_base", "devaddon_base"),)))]


WEB_IMAGES = Path(__file__).resolve().parent / "web" / "v6" / "addons"


def image_of(addon_id: str) -> str:
    """0.74.26 (the maintainer: "tiles with a picture and a description"): web/v6/addons/<id>.jpg / .png / .svg when there is
    one (relative to the v6 page) - else the page draws the addon's own icon."""
    for ext in ("jpg", "png", "svg"):
        if (WEB_IMAGES / f"{addon_id}.{ext}").is_file():
            return f"addons/{addon_id}.{ext}"
    return ""


def combos(rows: list[dict]) -> list[dict]:
    """addon_catalog.COMBOS with each addon's name and state; an addon this build has no row for (the dev app holds
    the Framework's ones always) counts as on."""
    from .addon_catalog import CATALOG, COMBOS
    by = {r["id"]: r for r in rows}
    names = {c["id"]: c.get("name") for c in CATALOG}
    out = []
    for c in COMBOS:
        parts = [{"id": i, "name": (by.get(i) or {}).get("name") or names.get(i) or i,
                  "on": bool((by.get(i) or {"on": True})["on"]),
                  "ready": bool((by.get(i) or {"ready": True}).get("ready", True))} for i in c["with"]]
        out.append({"with": parts, "gives": c["gives"], "active": all(x["on"] for x in parts)})
    return out


def addons_block(app) -> dict:
    from .addon_catalog import BASIS, REQUIRES
    cat = app.catalog_list()
    for r in cat:
        r["image"] = image_of(r["id"])
        r["requires"] = list(REQUIRES.get(r["id"], ()))
        b = BASIS.get(r["id"])
        r["basis"] = {"why": b["why"], "sources": [{"label": t, "link": bool(u)} for t, u in b["sources"]]} if b else None
    return {"list": app.addons_list(), "pending": bool(getattr(app, "_addons_pending", False)),
            "busy": getattr(app, "_addons_busy", None), "as_dev": base_exe() is not None,
            "catalog": cat, "combos": combos(cat), "free_status": getattr(app, "_fa_status", None),
            "patreon": app.patreon_block() if hasattr(app, "patreon_block") else None}


ui_state.state_block("addons", lambda app, d, gt: addons_block(app) if hasattr(app, "addons_list") else None)
