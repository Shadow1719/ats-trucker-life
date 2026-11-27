"""0.74.26: the promo module's side in the app (promo.py): the card's buttons, the pop-up in the window (web state
"promo", core.js draws it), its answers, the bar. 2026-11-05: a paying Patreon supporter sees none of it (the maintainer: "if
you are already a supporter you get no 'ads' at all"); the About window (web state "about") is for everyone.
Needs: self.settings, self._log, self._addons_data (optional)."""
from __future__ import annotations

import random
import time
import webbrowser

from . import probe_dashboard
from .promo import BARS, PromoClock, links, url_for

SUPPORTER_TTL_S = 60.0          # the supporter check (a signed token read from disk) at most once a minute


class PromoMixin:
    def _promo_clock(self) -> PromoClock:
        if getattr(self, "_promo", None) is None:
            self._promo = PromoClock(self.settings.get("promo_state"))
            self._promo_at = time.monotonic()
        return self._promo

    def promo_supporter(self) -> bool:
        """A paying Patreon supporter (member / plus / dev): no promo at all."""
        now = time.monotonic()
        cached = getattr(self, "_promo_sup", None)
        if cached is not None and now - cached[0] < SUPPORTER_TTL_S:
            return cached[1]
        sup = False
        try:
            from . import early_access
            data = self._addons_data() if hasattr(self, "_addons_data") else None
            sup = bool(data is not None and early_access.lab(data))
        except Exception:  # noqa: BLE001 - no token / no file: not a supporter
            sup = False
        self._promo_sup = (now, sup)
        return sup

    def _promo_tick(self):
        """From the poll. Base builds only (the dev build is the maker's own)."""
        from .edition import edition
        if edition() != "base":
            return
        if self.promo_supporter():
            if getattr(self, "_web_promo", None) is not None:
                self._web_promo = None                      # connected mid-session: the pop-up goes too
            return
        clock = self._promo_clock()
        now = time.monotonic()
        dt, self._promo_at = min(5.0, now - self._promo_at), now
        with probe_dashboard.lock:
            st = probe_dashboard.state
            connected = bool(st.get("connected"))
            sp = (st.get("data") or {}).get("truck.speed")
        pop = clock.tick(dt, connected, isinstance(sp, (int, float)) and abs(sp) > 0.5)
        if pop is None and int(now) % 30:
            return
        self.settings.set("promo_state", clock.state())
        if pop is not None and getattr(self, "_web_promo", None) is None:
            pop["links"] = [{"id": k, "url": u} for k, u in links().items()] if pop["kind"] in ("welcome", "spot") else None
            self._web_promo = pop
            self._log(f"Promo: {pop['kind']} {pop.get('addon') or pop.get('link') or ''}".rstrip())

    def promo_bar(self) -> dict | None:
        """0.74.26: the bar on every page of a Base build (the links always in sight) - not for a supporter."""
        from .edition import edition
        if edition() != "base" or self.promo_supporter():
            return None
        if getattr(self, "_promo_bar_text", None) is None:
            self._promo_bar_text = random.choice(BARS)      # one line per start
        return {"text": self._promo_bar_text, "links": list(links())}

    def promo_nav(self, addon: str | None = None):
        """Open the Addons tab (and one addon) in the window: a one-shot request core.js follows."""
        n = (getattr(self, "_web_nav", None) or {}).get("n", 0) + 1
        self._web_nav = {"page": "addons", "addon": addon, "n": n}

    def promo_open(self, link: str) -> bool:
        if link in ("addons", "full"):                      # "full" = an older card's button: the Addons tab now
            self.promo_nav()
            return True
        url = url_for(link)
        if not url:
            return False
        self._log(f"Promo: open {link}")
        try:
            return bool(webbrowser.open(url))
        except Exception:  # noqa: BLE001 - no browser: nothing to do
            return False

    def promo_answer(self, what: str, link: str | None = None, addon: str | None = None):
        """The pop-up's buttons: "open" (its link) / "addons" (the spotlight's addon) / "later"."""
        pop = getattr(self, "_web_promo", None) or {}
        if what == "addons":
            self.promo_nav(addon or pop.get("addon"))
            self._web_promo = None
            return
        if what == "open" and link:
            self.promo_open(link)
            if pop.get("kind") in ("welcome", "spot"):
                return                                     # these stay until their own close button
        self._web_promo = None

    # ---- About (everyone) ----------------------------------------------------------------------------------
    def about_info(self) -> dict:
        from .edition import edition
        try:
            from .ade import VERSION as ver
        except Exception:  # noqa: BLE001
            ver = ""
        tier = None
        try:
            from . import early_access
            st = early_access.status(self._addons_data()) if hasattr(self, "_addons_data") else {}
            tier = early_access.TIER_NAMES.get(st.get("tier") or "") if st.get("connected") else None
        except Exception:  # noqa: BLE001
            tier = None
        view = getattr(self, "_web_about", None) or "open"
        return {"version": ver, "edition": edition(), "supporter": self.promo_supporter(), "tier": tier,
                "links": [{"id": k, "url": u} for k, u in links().items()], "view": view,
                "notices": notices_text() if view == "notices" else None,
                "whats_new": _whats_new(self) if view == "new" else None,
                "real": real_life() if view == "real" else None}


def _whats_new(app=None) -> list:
    try:
        from .whats_new import entries
        dev = False
        try:                                       # 2026-11-06: the dev tier (every addon) gets no Coming soon marks
            from . import early_access
            dev = bool(app is not None and hasattr(app, "_addons_data") and early_access.dev(app._addons_data()))
        except Exception:  # noqa: BLE001
            dev = False
        present = None
        if not dev:                                # the addons this app has (built in, on or off) - the rest are soon
            from . import feature_addons, modules
            present = {m.id for m in modules.MODULES if m.tier == "paid" and m.id in (modules.ACTIVE or ())} | {
                m.id for m in modules.MODULES if m.tier == "base" and feature_addons.present(m)}
        return entries(present=present)
    except Exception:  # noqa: BLE001 - the About window opens without it
        return []


def real_life() -> list:
    """2026-11-05 (the maintainer: "a summary of all the research we did"): each addon's real-world basis - what it follows and
    the sources it was built from (addon_catalog.BASIS, the same text as the addon cards' "based on real life")."""
    try:
        from .addon_catalog import BASIS, CATALOG
    except Exception:  # noqa: BLE001
        return []
    names = {c["id"]: c.get("name") or c["id"] for c in CATALOG}
    return [{"name": names.get(k, k), "why": b["why"], "sources": [t for t, _u in b["sources"]]} for k, b in BASIS.items()]


def notices_text() -> str:
    """The third-party notices: next to the compiled EXE, or the source tree's copy."""
    import sys
    from pathlib import Path
    here = Path(__file__).resolve().parent
    for p in (Path(sys.executable).resolve().parent / "THIRD_PARTY_NOTICES.md", here.parent / "THIRD_PARTY_NOTICES.md",
              here.parent / "docs" / "BASE_THIRD_PARTY_NOTICES.md"):
        try:
            return p.read_text(encoding="utf-8")
        except OSError:
            continue
    return "The third-party notices are in THIRD_PARTY_NOTICES.md, next to the app."
