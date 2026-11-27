"""0.73.62 (the maintainer: "graphics for the fuel station cards - when you refuel, the card on screen with your points, like
an ATM screen, and what options there are; an animation of inserting the card - go wild"): after a refuel at a chain,
the probe's card terminal (tools/spf-probe/pump_terminal.hpp) slides in, the rewards card goes into the reader, the
screen counts the points up, shows a shower credit and the way to the next tier; soft keys: a receipt (printed out of
the terminal, into the log) or done. No card at that chain: the terminal offers to join (one click = a bronze card).
Card faces: companion/assets/cards/card_<chain>_<tier>.png, else the probe draws one."""
from __future__ import annotations

from . import res  # 0.80.0: the Framework's / the addons' own files (res.find)
import math
import struct
import time
import wave
from pathlib import Path

from . import probe_dashboard

CARDS = res.find("assets", "cards")
SOUNDS = res.find("assets", "sounds", "pump")      # GPT's, when they come
CHAIN_IDS = {"Gallon Oil": "gallon_oil", "Chemron": "chemron", "GP": "gp", "Hearts": "hearts", "Vortex": "vortex",
             "Green Petrol": "green_petrol", "WP": "wp", "Aron": "aron", "Fusion": "fusion", "NAF": "naf"}
NEXT = {"bronze": "silver", "silver": "gold"}


def member_number(chain: str) -> str:
    """A stable made-up member number per chain (only shown, never used)."""
    h = 0
    for ch in "trucker-life|" + chain:
        h = (h * 131 + ord(ch)) % 10_000_000_000
    return f"**** {h % 10000:04d}"


def home_zip(chain: str = "") -> str:
    """The driver's ZIP code the pump asks for: one made-up code, always the same (real life: your billing ZIP)."""
    h = 0
    for ch in "trucker-life-zip":
        h = (h * 131 + ord(ch)) % 100_000
    return f"{h:05d}"


def terminal_png() -> str:
    f = CARDS / "terminal.png"
    return str(f) if f.is_file() else "-"


def card_png(chain: str, tier: str) -> str:
    cid = CHAIN_IDS.get(chain, "generic")
    for name in (f"card_{cid}_{tier}.png", f"card_generic_{tier}.png"):
        if (CARDS / name).is_file():
            return str(CARDS / name)
    return "-"


def _tone(path: Path, parts):
    """A small synthesized sound (until GPT's): parts = [(hz, seconds, volume)], hz 0 = noise-ish click."""
    rate, frames = 22050, bytearray()
    seed = 1
    for hz, secs, vol in parts:
        n = int(rate * secs)
        for i in range(n):
            env = min(1.0, i / 200, (n - i) / 400)
            if hz:
                v = math.sin(2 * math.pi * hz * i / rate)
            else:
                seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
                v = (seed / 0x7FFFFFFF * 2 - 1) * (0.5 + 0.5 * math.sin(i / 9))
            frames += struct.pack("<h", int(max(-1, min(1, v * vol * env)) * 30000))
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path.with_suffix(".tmp")), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    path.with_suffix(".tmp").replace(path)


SYNTH = {"card_in": [(0, 0.35, 0.35)], "card_out": [(0, 0.3, 0.3)], "beep_ok": [(1400, 0.09, 0.5), (0, 0.05, 0), (1800, 0.12, 0.5)],
         "beep_key": [(1200, 0.06, 0.45)], "print": [(0, 0.18, 0.3), (0, 0.05, 0)] * 6}


class PumpMixin:
    def _pump_sound(self, name: str):
        s = self.settings
        if s.get("pump_sounds") is False:
            return
        f = SOUNDS / f"{name}.wav"
        if not f.is_file():
            f = Path(self.data_dir) / "pump_audio" / f"{name}.wav"
            if not f.is_file() and name in SYNTH:
                try:
                    _tone(f, SYNTH[name])
                except OSError:
                    return
        if f.is_file():
            probe_dashboard.send_command(f"SND play 0.35 -0.2 0.6 0.8 {f}")    # right, a little ahead: the pump

    def _pump_next(self, chain: str):
        """('120 GAL TO GOLD', 0.94) toward the next tier, or ('', 1) at the top."""
        from .loyalty import TIERS, tier
        card = self.loyalty.cards.get(chain)
        if card is None:
            return "", 0.0
        gal = card.window_gallons(getattr(self, "_loy_time", None))
        now = tier(gal)[0]
        nxt = NEXT.get(now)
        if not nxt:
            return self.t("pump_top"), 1.0
        need = dict((n, g) for n, g, _m in TIERS)[nxt]
        return self.t("pump_next", g=max(1, int(math.ceil(need - gal))), t=self.t("loy_tier_" + nxt).upper()), max(0.0, min(1.0, gal / need))

    def pump_show(self, chain: str, ev: dict | None, gallons: float = 0.0, demo: bool = False) -> bool:
        """The terminal for this refuel: with the card (ev from loyalty.on_refuel) or the offer to join (ev None)."""
        s = self.settings
        if s.get("pump_on") is False or not chain:
            return False
        try:
            secs = max(6, min(60, int(s.get("pump_secs") or 14)))
        except (TypeError, ValueError):
            secs = 14
        clean = lambda x: str(x).replace("\t", " ").replace("|", "/")      # noqa: E731
        if ev:
            nxt, frac = self._pump_next(chain) if not demo else (self.t("pump_next", g=640, t="GOLD"), 0.68)
            shower = self.t("pump_shower", n=ev["showers"]) if ev.get("showers") else ""
            if ev.get("tier_up"):
                shower = self.t("pump_tier_up", t=self.t("loy_tier_" + ev["tier_up"]).upper())
            opts = (f"receipt:{clean(self.t('pump_receipt'))}|t_pts:{clean(self._pump_pts_label(chain, demo))}"
                    f"|done:{clean(self.t('pump_done'))}")
            receipt = [chain.upper(), self.t("pump_r_fuel", g=f"{ev.get('gallons', gallons):.1f}"),
                       self.t("pump_r_points", p=ev["points"]), self.t("pump_r_total", t=f"{ev['total']:,}"),
                       self.t("pump_r_worth", v=self._pump_worth(chain, ev["total"])),
                       self.t("pump_r_card", n=member_number(chain)), self.t("pump_r_thanks")]
            fields = [secs, clean(chain), ev.get("tier") or "bronze", member_number(chain), ev["points"], ev["total"],
                      clean(shower), clean(nxt),
                      f"{frac:.3f}", opts, "|".join(clean(r) for r in receipt), card_png(chain, ev.get("tier") or "bronze"),
                      "card", self.t("pump_reading"), self.t("pump_pts"), self.t("pump_total"), home_zip(),
                      clean(self.t("pump_zip")), terminal_png(), self._pump_perks(chain)]
            self._pump_mode = ("card", chain)
        else:
            opts = f"join:{clean(self.t('pump_join'))}|no:{clean(self.t('pump_no'))}"
            fields = [secs, clean(chain), "none", "", 0, 0, clean(self.t("pump_join_q")), clean(self.t("pump_join_hint")), "0",
                      opts, "", "-",
                      "join", self.t("pump_reading"), self.t("pump_pts"), self.t("pump_total"), "", "", terminal_png(),
                      self._pump_perks(chain)]
            self._pump_mode = ("join", chain)
        ok = probe_dashboard.send_command("PUMP show " + "\t".join(str(f).replace("\t", " ") for f in fields))
        if ok:
            self._pump_seen = self._pump_event().get("seq") or 0
            self._pump_open_until = time.monotonic() + secs + 3
            if ev:                                     # in step with the probe's timeline (pump_terminal.hpp)
                self._pump_after(500, "card_in")
                zip_n = len(home_zip())
                for d in range(zip_n + 1):                 # the ZIP digits, then #
                    self._pump_after(2400 + 300 * d, "beep_key")
                self._pump_after(int((2.4 + 0.3 * zip_n + 0.7) * 1000), "beep_ok")
            else:
                self._pump_after(300, "beep_key")
        return ok

    def _pump_worth(self, chain: str, total) -> str:
        from .loyalty import program
        return f"${int(total or 0) * program(chain).cents_per_point / 100:,.2f}"

    def _pump_pts_label(self, chain: str, demo: bool = False) -> str:
        """The middle key: do the points pay the store here (ON) or wait (SAVE)."""
        card = self.loyalty.cards.get(chain)
        on = getattr(self, "_pump_demo_pts", True) if demo or card is None else card.use_points
        return self.t("pump_pts_on" if on else "pump_pts_off")

    def _pump_perks(self, chain: str) -> str:
        """The sticker beside the terminal: what this chain's card gives (title|line|...), '' = off."""
        from .loyalty import TIERS, program
        if self.settings.get("pump_perks") is False:
            return ""
        prog = program(chain)
        lines = [self.t("pp_title", c=chain.upper()),
                 self.t("pp_pts", p=f"{prog.points_per_gallon:g}", c=f"{prog.cents_per_point:g}")]
        if prog.shower_gallons:
            lines.append(self.t("pp_shower", g=f"{prog.shower_gallons:g}", d=prog.shower_days))
        if prog.store_discount:
            lines.append(self.t("pp_disc", p=prog.store_discount))
        lines.append(self.t("pp_store"))
        mult = {n: m for n, _g, m in TIERS}
        lines.append(self.t("pp_tiers", s=f"{mult['silver']:g}", g=f"{mult['gold']:g}"))
        lines.append(self.t("pp_fuel"))
        return "|".join(str(x).replace("|", "/").replace("\t", " ") for x in lines)

    def _pump_after(self, ms, name):
        try:
            self.root.after(ms, lambda: self._pump_sound(name))
        except Exception:  # noqa: BLE001 - tests without Tk
            self._pump_sound(name)

    def _pump_event(self) -> dict:
        return probe_dashboard.core_event("spf.pump")

    def _pump_tick(self):
        """From the 50 ms key loop while a terminal is up: what was clicked on it."""
        if time.monotonic() > getattr(self, "_pump_open_until", 0):
            return
        ev = self._pump_event()
        seq = ev.get("seq") or 0
        if seq == (getattr(self, "_pump_seen", 0) or 0):
            return
        self._pump_seen = seq
        self._pump_pick(str(ev.get("pick") or ""))

    def _pump_pick(self, pick: str):
        mode, chain = getattr(self, "_pump_mode", ("", ""))
        self._log(f"Pump terminal: {pick} ({chain})")
        if pick == "receipt":
            self._pump_sound("print")
            self._pump_after(1700, "card_out")
        elif pick == "done":
            self._pump_sound("beep_key")
            self._pump_after(300, "card_out")
        elif pick == "join" and mode == "join" and chain:
            self._pump_sound("beep_ok")
            if self.loyalty.join(chain, getattr(self, "_loy_time", 0) or 0) is not None:
                self.loyalty.save(self.loyalty_path)
                self._toast(self.t("pump_joined", c=chain), "money", "money", self.t("loy_title", c=chain), "good")
        elif pick == "t_pts" and mode == "card":
            self._pump_sound("beep_key")
            card = self.loyalty.cards.get(chain)
            if card is None:                           # the test card
                self._pump_demo_pts = not getattr(self, "_pump_demo_pts", True)
            else:
                card.use_points = not card.use_points
                self.loyalty.save(self.loyalty_path)
                self._log(f"Loyalty: {chain} points {'pay the store' if card.use_points else 'saved for later'}")
            probe_dashboard.send_command(f"PUMP opt t_pts\t{self._pump_pts_label(chain, card is None)}")
        elif pick == "no":
            self._pump_sound("beep_key")
