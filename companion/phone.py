"""The trucker's phone in the game (core 0.5.4+): what it shows, notifications and text messages.

The probe only draws; the companion decides what is on the screen:
  HUD k=v<TAB>k=v...   fields of the phone, only the ones that changed
  TOAST icon<TAB>title<TAB>text<TAB>seconds<TAB>style
  HUDCFG <on> <phone corner> <toast corner> <scale> <toasts on>
  PHONE open|close|toggle|next
"""
from __future__ import annotations

import random
import time
from pathlib import Path
from typing import Callable

CATEGORIES = ("cb", "needs", "money", "hos", "job", "region", "weather", "road", "sms")

# Text messages: (sender, trigger, texts). Triggers are checked against the moment (see Texts.tick).
SMS = [
    ("Mom", "hungry", ["Did you eat anything today? And not gas station hot dogs.",
                       "Eat something warm, sweetie. Your stomach will thank you.",
                       "Are you eating vegetables out there? Ketchup doesn't count."]),
    ("Mom", "late", ["It's late. Please don't drive tired.",
                     "Text me when you park for the night, ok?",
                     "Your father couldn't sleep either. Get some rest, honey."]),
    ("Mom", "random", ["Your dad wants to know what you're hauling this time.",
                       "Saw a truck just like yours on TV today! Was it you?",
                       "Aunt Linda says hi. She still thinks you drive a bus.",
                       "Don't forget to call your grandma on Sunday."]),
    ("Dispatch", "late_load", ["ETA? Receiver closes soon.",
                               "Customer called asking where the load is. Push it, but drive safe.",
                               "You're cutting it close on this one, driver."]),
    ("Dispatch", "new_job", ["Load's assigned. Drive safe and don't be late.",
                             "Got you a good one. Call if anything comes up.",
                             "Paperwork's in the system. Roll when ready."]),
    ("Dispatch", "delivered", ["Got the POD. Nice work.",
                               "Customer's happy. That's what I like to hear.",
                               "Load delivered, money's on the way. Take a breather."]),
    ("Dispatch", "hos_over", ["Your logs are lit up red. Take your 10, I mean it.",
                              "Safety just called me about your hours. Park it, please."]),
    ("Big Ed", "random", ["You catch the game last night? Unreal.",
                          "Truck stop outside Barstow has the best pie in the west. Trust me.",
                          "Got stuck behind a wide load for 40 miles. Kill me.",
                          "My reefer died in Phoenix. In July. Pray for me."]),
    ("Big Ed", "random_nsfw", ["Lot lizard knocked on my door at 3 AM. Some things never change.",
                               "Some idiot in a 4-wheeler brake checked me. I said words my mama don't know.",
                               "Shower at the Flying J was so nasty I'm calling it a mud bath. Charged me 15 bucks."]),
    ("Big Ed", "rain", ["Raining like hell up here. Hope you got new wipers.",
                        "Roads are slick, buddy. Keep it between the ditches."]),
    ("Sis", "random", ["Kids drew you a truck. It has wings. Don't ask.",
                       "When are you home next? Mom is planning food already.",
                       "Send a picture of wherever you are! Somewhere pretty pls."]),
]



# 0.74.23.40 (the maintainer: "do it like Prism - it has to work"): phone mod 0.7 makes the vent phone a real game screen
# (accessory_addon_int_ui_data, like the game's own cellphone GPS - tools/phone_model/make_ui_screen_mod.py). The app
# ships it and puts it in place of an older copy of ours in the mod folder - same file name, so the game's mod manager
# keeps it switched on, and the same accessory names, so the phone already in a truck stays there.
PHONE_MOD_ASSET = Path(__file__).resolve().parent / "assets" / "phone_mod" / "zz_trucker_life_phone_test.scs"


def update_phone_mod(mods_dir: Path | None = None, asset: Path = PHONE_MOD_ASSET) -> list[str]:
    """Replace every older zz_trucker_life_phone*.scs in the mod folder with the shipped one (only where one is
    already - the phone is never added unasked). The caller checks that ATS is NOT running. Returns the updated names."""
    if mods_dir is None:
        from .game_files import MODS
        mods_dir = MODS
    try:
        new = asset.read_bytes()
    except OSError:
        return []
    done = []
    for p in sorted(Path(mods_dir).glob("zz_trucker_life_phone*.scs")):
        try:
            if p.read_bytes() == new:
                continue
            tmp = p.with_suffix(".tmp")
            tmp.write_bytes(new)
            tmp.replace(p)
            done.append(p.name)
        except OSError:
            continue
    return done


def phone_mod_present() -> bool:
    """0.74.3: our cab phone accessory (zz_trucker_life_phone*.scs) is in the game's mod folder. The game reads its mods
    once, when it loads - so the Phone asks once per game connection (reset), not every time it sends its config."""
    try:
        from .game_files import MODS
        return any(MODS.glob("zz_trucker_life_phone*.scs"))
    except Exception:  # noqa: BLE001 - no mod folder: no accessory
        return False

class Texts:
    """Picks a text message now and then, fitting the moment; never the same one twice in a row."""

    def __init__(self, rng: random.Random | None = None):
        self.rng = rng or random.Random()
        self.next_random = time.monotonic() + self.rng.uniform(300, 900)
        self.cooldown: dict[str, float] = {}
        self.recent: list[str] = []

    def _pick(self, trigger: str) -> tuple[str, str] | None:
        pool = [(who, t) for who, trig, texts in SMS if trig == trigger for t in texts if t not in self.recent]
        if not pool:
            self.recent.clear()
            pool = [(who, t) for who, trig, texts in SMS if trig == trigger for t in texts]
        if not pool:
            return None
        who, text = self.rng.choice(pool)
        self.recent = (self.recent + [text])[-20:]
        return who, text

    def event(self, trigger: str, now: float, cooldown: float = 1800) -> tuple[str, str] | None:
        """Something happened (new_job, delivered, hos_over...): maybe a text about it."""
        if now < self.cooldown.get(trigger, 0):
            return None
        self.cooldown[trigger] = now + cooldown
        return self._pick(trigger)

    def tick(self, now: float, moment: set[str], every_minutes: float, nsfw: bool = False) -> tuple[str, str] | None:
        """Every now and then: a text that fits the moment (hungry, late, rain) or just a random one."""
        if every_minutes <= 0 or now < self.next_random:
            return None
        self.next_random = now + every_minutes * 60 * self.rng.uniform(0.6, 1.4)
        for trig in ("late_load", "hungry", "late", "rain"):
            if trig in moment and now >= self.cooldown.get(trig, 0) and self.rng.random() < 0.7:
                self.cooldown[trig] = now + 3600
                return self._pick(trig)
        if nsfw and self.rng.random() < 0.25:
            return self._pick("random_nsfw")
        return self._pick("random")


class Phone:
    def __init__(self, settings, send: Callable[[str], bool], play: Callable[[str], None] | None = None):
        self.settings, self.send, self.play = settings, send, play
        self.sent: dict[str, str] = {}
        self.cfg_sent: str | None = None
        self.full_at = 0.0
        self.texts = Texts()
        self.cab_key = ""                      # the truck: where its phone sits in the cab
        self.cab_sent: str | None = None
        self.screen_sent: str | None = None

    def reset(self) -> None:
        """After a reconnect the probe knows nothing: send everything again."""
        self.sent.clear()
        self.cfg_sent = None
        self.cab_sent = None
        self.screen_sent = None
        self.hold_sent = None
        self.mod_on = None                           # 0.74.3: the phone accessory mod, looked up again for this game

    def config(self) -> None:
        s = self.settings
        # 0.74.23.23 the maintainer: "leave the phone on all the time" - no on / off any more (hud_enabled is ignored)
        on = 1                                           # 0.74.26: Base too (the maintainer 2026-11-02: "the drawn phone can stay")
        line = (f"HUDCFG {on} {int(s.get('hud_phone_corner') or 0)} "
                f"{int(s.get('hud_toast_corner') or 0)} {int(s.get('hud_scale') or 100) / 100:.2f} "
                f"{1 if s.get('hud_toasts') else 0}")
        if line != self.cfg_sent and self.send(line):
            self.cfg_sent = line
        p = cab_place(s, self.cab_key)
        line = (f"PHONE3D {1 if on and s.get('hud_phone_mode') == 'cab' else 0} {p['x'] / 100:.3f} {p['y'] / 100:.3f} "
                f"{-p['z'] / 100:.3f} {p['yaw']:.1f} {p['pitch']:.1f} {p['size'] / 100:.3f} {1 if s.get('hud_cab_flip') else 0} "
                f"{0 if s.get('hud_cab_head') is False else 1} {max(0, min(400, int(s.get('hud_cab_sway') or 100))) / 100:.2f}")
        if line != self.cab_sent and self.send(line):
            self.cab_sent = line
        bright = max(10, min(100, int(s.get('hud_phone_bright') or 65)))
        # on the cab accessory (probe 0.8.8+). 0.73.x the maintainer: "the phone in the cab is a blue screen" - in the screen /
        # cab modes the accessory kept its stand-in picture; now it mirrors the phone (2), the drawn phone stays
        # - only when our phone accessory mod is in the mod folder (the screen hook stays off for everybody else)
        mode = s.get('hud_phone_mode')
        if getattr(self, "mod_on", None) is None:
            self.mod_on = phone_mod_present()
        # 0.74.25.57: the mirror is OFF unless asked (s.phone_screen_mirror) - the crashes after every sleep (a test PC's
        # event log: spf-framework c0000409 + heap corruption since 10-27) came with the core's screen hooks on, which
        # copy SPF's ImGui draw data / textures into the vent phone's texture; and the vent phone never showed it anyway
        # (SCREENTEST 2026-11-01: the screen does not change). The "accessory" mode stays an explicit choice.
        mirror = bool(self.mod_on) and s.get("phone_screen_mirror") is True
        line = f"PHONESCREEN {1 if mode == 'accessory' else 2 if mirror else 0} {bright}"
        if line != self.screen_sent and self.send(line):
            self.screen_sent = line
        # 0.73.69's HOLD (the truck holds still while you are out of the seat) is the walk addon's, not the phone's:
        # FW-05 (audit 2026-11-03) - sent by app_keys.AppKeysMixin._hold_sync, with or without the phone

    def feed(self, fields: dict[str, object]) -> None:
        """Send the phone fields that changed (everything again every 30 s)."""
        now = time.monotonic()
        if now - self.full_at > 30:
            self.sent.clear()
            self.full_at = now
        out = []
        for k, v in fields.items():
            v = clean(v)
            if self.sent.get(k) != v:
                out.append(f"{k}={v}")
        if not out:
            return
        line, chunk = "HUD ", []
        for item in out:                       # keep each line short
            if len(line) + len(item) > 3000:
                if self.send(line.rstrip("\t")):
                    self.sent.update(dict(i.split("=", 1) for i in chunk))
                line, chunk = "HUD ", []
            line += item + "\t"
            chunk.append(item)
        if chunk and self.send(line.rstrip("\t")):
            self.sent.update(dict(i.split("=", 1) for i in chunk))

    def notify(self, category: str, icon: str, title: str, text: str, style: str = "info", seconds: float = 6) -> bool:
        s = self.settings
        if not s.get("hud_toasts") or not s.get("hud_n_" + category):
            return False
        ok = self.send(f"TOAST {clean(icon)}\t{clean(title)}\t{clean(text)}\t{seconds:.0f}\t{clean(style)}")
        # 0.74.26 (the maintainer's Base test: a ping at every volume step): the radio's banners (station, volume, on / off)
        # are silent - the radio itself is the sound
        if ok and self.play and s.get("hud_sound") and icon != "radio":
            self.play("phone_sms" if category == "sms" else "phone_note")
        return ok

    def sms(self, who: str, text: str) -> bool:
        return self.notify("sms", "sms", who, text, "sms", 8)


CAB_DEFAULT = {"x": -30.0, "y": -12.0, "z": 60.0, "yaw": 0.0, "pitch": 0.0, "size": 15.0}   # cm / degrees


def cab_place(settings, cab_key: str) -> dict:
    """Where the phone sits in this truck's cab: cm from the driver's eyes (x right, y up, z forward),
    turned / tilted from facing the driver (degrees), size = phone height in cm."""
    places = settings.get("hud_cab_places") or {}
    return dict(CAB_DEFAULT, **(places.get(cab_key or "default") or places.get("default") or {}))


def clean(v) -> str:
    return str("" if v is None else v).replace("\t", " ").replace("\n", " ").replace("\r", " ")[:400]
