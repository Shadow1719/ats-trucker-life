"""0.74.26: the Base "promo" module (the maintainer 2026-11-02: "Base must also have the 'ads' for Patreon, Discord, YouTube -
they can be pop-ups"). A card with the three links, a welcome on the first start, then now and then a pop-up in the
app window - only after a drive ended (parked a while, or the game closed) and at most one per PLAY_GAP_S of play.
The text rotates (no line twice in a row). The links live in data/promo.json, so they change without a code change.
2026-11-05 (the maintainer: "there is no FULL VERSION any more, now we have addons"; "the startup pop-up can be bigger, a page
that presents a random addon"; "a Patreon supporter gets no ads at all"): the "full version" became the Addons tab, the
pop-up at each start is an addon spotlight (a random one from the catalog, never the same twice in a row), and
promo_ui.py shows nothing to a paying supporter. Pure logic here; promo_ui.py shows it."""
from __future__ import annotations

import json
import random
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data" / "promo.json"
LINKS = {"patreon": "https://www.patreon.com/shadow1719",
         "discord": "https://discord.gg/Cc33Dv2k99",
         "youtube": "https://www.youtube.com/@BE_Shadow1719"}
ORDER = ("spot", "discord", "patreon", "youtube")   # "spot" = an addon spotlight (the Addons tab)

# 0.74.26 (the maintainer: "it must be intrusive, annoying even - this is the free version, we promote the full one; the links
# visible everywhere"): a pop-up at every start, then one per PLAY_GAP_S of play once a drive ends; a bar on every page
PLAY_GAP_S = 45 * 60           # at most one pop-up per 45 minutes of play
DRIVE_MIN_S = 10 * 60          # a "drive" = at least 10 minutes connected to the game
PARKED_S = 60                  # ... ended: parked this long (or the game closed)

LINES = {
    "patreon": (
        "Trucker Life is made by one trucker-at-heart in his free time. If it adds something to your drives, a coffee on Patreon keeps it rolling.",
        "Every new feature starts as an idea from the road. Supporters on Patreon get to see them first - and help pick what comes next.",
        "No ads in your cab, no data sold. Trucker Life lives on Patreon support - even a small one counts.",
        "Enjoying the live weather and the radio? Patreon is where the next things get built.",
        "Long haul ahead? Patreon supporters keep the updates coming, mile after mile.",
        "Like what you hear on the radio tonight? Patreon helps pay for the late nights behind it.",
    ),
    "discord": (
        "Spotted a bug, or have an idea for your cab? Tell us on the Trucker Life Discord - it is read every day.",
        "Drivers swap setups, screenshots and stories on the Trucker Life Discord. Pull in for a while.",
        "Something did not work the way you expected? The Discord is the fastest way to get it fixed.",
        "New versions are announced on Discord first - with what changed and what to test.",
        "Got a favourite station or a weather story from the road? Share it on the Trucker Life Discord.",
        "Testers wanted: the next features are tried on the Discord before they ship.",
    ),
    "youtube": (
        "See what is coming next: the Trucker Life videos show new features on the road.",
        "Want to see the walk-around, the weather and the radio in action? It is all on the YouTube channel.",
        "Short clips, long hauls - the Trucker Life YouTube channel has both.",
        "New feature? There is a video for it. Subscribe so you do not miss one.",
        "Night drive, live storm, local radio - watch how it looks on the YouTube channel.",
        "Setup guides and first looks: the Trucker Life YouTube channel.",
    ),
}
TITLES = {"patreon": "Support Trucker Life", "discord": "Join the drivers", "youtube": "Watch it on the road"}
BUTTONS = {"patreon": "Open Patreon", "discord": "Join Discord", "youtube": "Open YouTube"}
# the bar: one line per start, picked at random (the maintainer: never the same thing every time)
BARS = (
    "Trucker Life Base is free - add only the addons you want",
    "Every part of the trucker's life is an addon: switch on what you like, leave the rest",
    "New addons land in the Addons tab - the free ones install with one click",
    "Build your own Trucker Life, one addon at a time",
    "Weather, radio and walking are only the start - see what else is in the Addons tab",
)
BAR = BARS[0]
SPOT_EYEBROWS = ("Addon spotlight", "Have you tried this?", "Make the drive yours", "One more piece of the road",
                 "From the Addons tab")
WELCOME = ("Welcome to Trucker Life! Live weather in the game, the local radio, and walking in and around your truck. "
           "Come say hi on Discord, follow the channel on YouTube, and if you like it, Patreon keeps it going.")


def url_for(link: str, path: Path = DATA) -> str | None:
    """A pop-up's link id -> its URL (the addons are a page of the app, not a URL: None)."""
    return links(path).get(link)


def spot_pool() -> list[dict]:
    """The addons a spotlight may show: every catalog addon with a name and a text (the licence test one never)."""
    try:
        from .addon_catalog import CATALOG
    except ImportError:                                  # a build without the catalog: no spotlight
        return []
    return [a for a in CATALOG if a.get("name") and a.get("description") and not a.get("test")]


def spotlight(addon: dict, rng: random.Random) -> dict:
    """The pop-up that presents one addon: what it is, what you get, and what it does with the others."""
    paid, ready = addon.get("kind") == "paid", bool(addon.get("ready"))
    badge = ("Paid addon" if ready else "Paid addon - coming soon") if paid else ("Free" if ready else "Free - coming soon")
    together = []
    try:
        from .addon_catalog import COMBOS
        names = {a["id"]: a["name"] for a in spot_pool()}
        for c in COMBOS:
            if addon["id"] in c["with"]:
                others = [names.get(w, w) for w in c["with"] if w != addon["id"]]
                together.append({"with": " + ".join(others), "gives": c["gives"]})
    except ImportError:
        pass
    feats = list(addon.get("features") or ())
    return {"kind": "spot", "link": "addons", "addon": addon["id"], "eyebrow": rng.choice(SPOT_EYEBROWS),
            "title": addon["name"], "badge": badge, "paid": paid, "ready": ready, "glyph": addon.get("glyph") or "",
            "text": addon["description"], "features": feats[:5], "together": together[:2],
            "button": "See it in Addons"}


def links(path: Path = DATA) -> dict:
    """The three URLs (data/promo.json wins over the built-in ones)."""
    out = dict(LINKS)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        out.update({k: str(v) for k, v in (raw.get("links") or {}).items() if k in LINKS and str(v).startswith("https://")})
    except (OSError, ValueError, AttributeError):
        pass
    return out


class PromoClock:
    """When a pop-up is due. State (a plain dict, kept in settings "promo_state"): welcomed, play_s since the last
    pop-up, the last link and line shown."""

    def __init__(self, state: dict | None = None, rng: random.Random | None = None):
        st = dict(state or {})
        self.welcomed = bool(st.get("welcomed"))
        self.play_s = float(st.get("play_s") or 0.0)
        self.last_link = st.get("last_link") if st.get("last_link") in ORDER else None
        self.last_line = int(st.get("last_line") or -1)
        self.last_spot = st.get("last_spot") if isinstance(st.get("last_spot"), str) else None
        self.drive_s = 0.0                      # this drive, connected
        self.parked_s = 0.0
        self.started = False                    # this app start had its pop-up
        self.rng = rng or random.Random()

    def state(self) -> dict:
        return {"welcomed": self.welcomed, "play_s": round(self.play_s, 1), "last_link": self.last_link,
                "last_line": self.last_line, "last_spot": self.last_spot}

    def tick(self, dt: float, connected: bool, moving: bool) -> dict | None:
        """Once a poll: returns a pop-up ({"kind", "link", "title", "text", "button"}) when one is due, else None."""
        if not self.welcomed:
            self.welcomed = self.started = True
            return {"kind": "welcome", "link": None, "title": "Welcome", "text": WELCOME, "button": None}
        if not self.started:                    # every start of the app: an addon spotlight (the maintainer 2026-11-05)
            self.started = True
            return self.next_spot() or self.next_popup()
        if connected:
            self.play_s += dt
            self.drive_s += dt
            self.parked_s = 0.0 if moving else self.parked_s + dt
        ended = self.drive_s >= DRIVE_MIN_S and (not connected or self.parked_s >= PARKED_S)
        if not ended:
            if not connected:
                self.drive_s = 0.0
            return None
        self.drive_s = 0.0
        if self.play_s < PLAY_GAP_S:
            return None
        self.play_s = 0.0
        return self.next_popup()

    def next_spot(self) -> dict | None:
        pool = spot_pool()
        pick = [a for a in pool if a["id"] != self.last_spot] or pool
        if not pick:
            return None
        a = self.rng.choice(pick)
        self.last_spot = a["id"]
        return spotlight(a, self.rng)

    def next_popup(self) -> dict:
        nxt = ORDER[(ORDER.index(self.last_link) + 1) % len(ORDER)] if self.last_link else self.rng.choice(ORDER)
        if nxt == "spot":
            self.last_link = nxt
            spot = self.next_spot()
            if spot:
                return spot
            nxt = self.last_link = "discord"
        pool = [i for i in range(len(LINES[nxt])) if not (nxt == self.last_link and i == self.last_line)]
        i = self.rng.choice(pool)
        self.last_link, self.last_line = nxt, i
        return {"kind": "link", "link": nxt, "title": TITLES[nxt], "text": LINES[nxt][i], "button": BUTTONS[nxt]}
