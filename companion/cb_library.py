"""CB dialogue library: atomic lines from a character bible, composed into conversations at runtime.

Files in <data>/cb_library/ (0.74.18: only the voiced cast - the old classic cast, its local Kokoro / Qwen voices and
the Windows-voice stand-in are gone, the maintainer's wish):
  characters_nas.csv + lines_nas.csv + audio_nas/   the Vocalis cast, imported from the NAS by cb_nas.py
  lines_app.csv   the app's own lines (ids APP_...): the driver's CB reports, voiced by ElevenLabs
                  (driver_voices/elevenlabs/cb/<asset_id>)
  lines columns: asset_id, character_id, semantic_event, kind, text, requires, provides, response_probability, when,
  mood (+ nsfw, fragment, arc). A line without a recording is never heard.

Nothing is scripted as a whole conversation. An opener (question, statement, joke, call) is picked
for the moment (``when`` tags must all hold); with its ``response_probability`` somebody else answers
with a line whose ``requires`` is covered by what was said so far (``provides``); the chain may go on
(another answer, an ack) or simply stop. Calls and questions may get no answer at all.

``when`` tags the app knows: morning, day, evening, night, late_night, moving, stopped, speeding,
rain, hos_low, sleepy, hungry, the events refuel / fine / toll / ferry / delivery, and the season
(fall, winter, spring, summer, from the real date). Tags it cannot know (fog, wind ...) make a line
"weather we cannot see": it plays only now and then and never when it contradicts rain.
"""
from __future__ import annotations

import csv
import os
import random
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

REGIONS = {"canada", "texas", "california", "pacific_northwest", "rockies", "southwest", "plains", "midwest",
           "south", "northeast", "alaska"}
# v3 tags the app detects (see desktop_ui / cb_radio.context_tags)
MORE_TAGS = REGIONS | {"weekday", "weekend", "in_city", "remote", "scale", "border_crossing", "country_crossing"} | {
    "brand_" + b for b in ("volvo", "peterbilt", "kenworth", "freightliner", "mack", "international", "westernstar")}
KNOWN_TAGS = {"morning", "day", "evening", "night", "late_night", "moving", "stopped", "speeding", "rain",
              "hos_low", "sleepy", "hungry", "refuel", "fine", "toll", "ferry", "delivery",
              "fall", "winter", "spring", "summer", "hos_over", "jam", "empty_road", "cold", "hot",
              "eastbound", "westbound", "northbound", "southbound"} | MORE_TAGS   # heading, when known
UNSEEN_WEATHER = {"fog", "wind", "overcast"}       # plausible, but the game does not tell us (0.74.20: fog / overcast
#                                                   it does now, with "wx_known" in the tags - see _fits)
# 0.74.20 (the maintainer: the driver said "sun overhead" in a dense fog - "the CB too must keep that rule"): lines that talk about
# the sun / a clear sky are not heard under rain, fog or an overcast sky (unless the line itself is tagged for rain)
SUNNY = re.compile(r"\b(sun|sunny|sunshine|sunlight|sunrise|sunset|clear sk(?:y|ies)|blue sk(?:y|ies)|bright day|"
                   r"beautiful day|nice day|gorgeous day)\b", re.I)
IGNORED_TAGS = {"any", "fine_weather"}
OPENERS = {"question", "statement", "joke", "call", "story", "complaint", "warning", "greeting", "banter"}
REPLIES = {"answer", "ack", "followup", "response", "reply_driver", "signoff"}
EVENT_TAGS = {"refuel", "fine", "toll", "ferry", "delivery"}
DRIVER = "DRIVER"          # the player's own driver: no radio filter, the driver's voice (male / female)
# 0.74.18: until the cast has thank-yous written for reports, a report is thanked with the cast's own short acks that
# fit any report: every piece of the line is one of these (no "tarp check", no "cooler is shut")
_ACK_PIECE = re.compile(
    r"(?:copy(?: that)?|ten-?four(?: got it)?|10-4|roger|got it|will do|much obliged|good looking out|"
    r"appreciate (?:it|that|the (?:heads-up|warning|report|update|road report|traffic report|clear report)|"
    r"you (?:passing that along|flagging that))|thanks?(?: for the (?:heads-up|update|report|warning|info))?|"
    r"thank you|i owe you one|stay safe(?: folks)?|watching for it|i heard the update|useful report|"
    r"clear report received|i(?:'ll| will) (?:watch for it|keep my eyes peeled|ease off|ease up|take it easy|"
    r"slow it down)|easing off(?: now)?)(?: (?:driver|buddy|man|hand|folks))?", re.I)



# 2026-11-10 (the maintainer: "am auzit de foarte multe ori numere random"): the NAS cast also holds the in-cab voices (the
# tachograph, the navigator, the dispatcher: "seven hours, fifty minutes.", "Speed limit, seventy.") and the player's
# own driver - they are never somebody on channel 19. By archetype (cb_nas writes it), by a "cb": false flag, and for a
# library synced before the archetype column, by the device names.
NOT_ON_CB = {"device", "professional", "driver"}
DEVICE_NAMES = {"dispatch", "tachograph", "navigator"}
_NUMBER_WORDS = {"zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
                 "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty", "thirty",
                 "forty", "fifty", "sixty", "seventy", "eighty", "ninety", "hundred", "thousand", "half", "and", "a"}
_UNIT_WORDS = {"hour", "hours", "minute", "minutes", "second", "seconds", "mile", "miles", "mph", "km", "kmh",
               "percent", "degrees", "feet", "foot", "speed", "limit"}


def number_only(text: str) -> bool:
    """A line that is only a number read out ("seven hours, fifty minutes.", "Speed limit: forty-five.", "75") or a
    lead-in cut off at a colon ("Remaining this week:") - a device's fragment, never a CB opener."""
    t = (text or "").strip()
    if t.endswith(":"):
        return True
    words = re.findall(r"[a-z]+|\d+", re.sub(r"\b(?:ten-?four|10-4)\b", "copy", t.lower()))   # CB talk, not a number
    nums = [w for w in words if w.isdigit() or w in _NUMBER_WORDS - {"and", "a"}]
    return bool(nums) and all(w.isdigit() or w in _NUMBER_WORDS or w in _UNIT_WORDS for w in words)


def on_cb(row: dict) -> bool:
    """False for a cast member who is not a CB voice (see NOT_ON_CB)."""
    if str(row.get("archetype") or "").strip().lower() in NOT_ON_CB:
        return False
    if str(row.get("cb", "")).strip().lower() in ("false", "0", "no"):
        return False
    if not str(row.get("archetype") or "").strip() and str(row.get("full_name") or "").strip().lower() in DEVICE_NAMES:
        return False
    return True


def generic_ack(text: str) -> bool:
    pieces = [p.strip() for p in re.split(r"[.;,!]+", text) if p.strip()]
    return bool(pieces) and all(_ACK_PIECE.fullmatch(p) for p in pieces)


def season(today: date | None = None) -> str:
    m = (today or date.today()).month
    return "winter" if m in (12, 1, 2) else "spring" if m in (3, 4, 5) else "summer" if m in (6, 7, 8) else "fall"


def _split(v) -> list[str]:
    return [x.strip().lower() for x in str(v or "").split("|") if x.strip()]


# 0.63.7: the NAS cast's "presence" keys -> the app's regions (region.py), as shares
PRESENCE_TO_REGION = {
    "texas": {"texas_gulf": 1.0}, "california": {"pacific": 1.0},
    "pacific_northwest": {"pacific_northwest": 1.0, "pacific": 0.5}, "rockies": {"mountain": 1.0},
    "southwest": {"desert_sw": 1.0}, "plains": {"central_plains": 1.0, "northern_plains": 1.0},
    "midwest": {"midwest": 1.0}, "south": {"south": 1.0, "texas_gulf": 0.5}, "northeast": {"east": 1.0},
    "alaska": {"alaska": 1.0}, "canada": {"canada": 1.0},
}


def presence_share(presence: str, region: str | None) -> float | None:
    """How much of their time a driver spends in ``region`` (0..1); None = no data (heard everywhere alike)."""
    if not presence or not region or region not in PRESENCE_TO_REGION:
        return None
    vals = {}
    for part in presence.split("|"):
        k, _, v = part.partition(":")
        try:
            vals[k.strip()] = float(v)
        except ValueError:
            pass
    if not vals:
        return None
    return min(1.0, sum(vals.get(k, 0.0) * f for k, f in PRESENCE_TO_REGION[region].items()))


@dataclass
class Character:
    cid: str
    name: str
    sex: str = ""
    age: int = 40
    pace: str = "steady"
    voice_id: str = ""
    raw: dict = field(default_factory=dict)


@dataclass
class Line:
    asset_id: str
    cid: str
    event: str
    kind: str
    text: str
    requires: list[str]
    provides: list[str]
    p_reply: float
    when: list[str]
    mood: str = ""
    file: str | None = None
    nsfw: bool = False
    fragment: str = "full"         # full | open | body | close
    arc: str = ""                  # "<arc id>:<step>"


class Library:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.characters: dict[str, Character] = {}
        self.lines: list[Line] = []
        self.warnings: list[str] = []
        self.recent: list[str] = []          # asset ids used lately
        self.driver_pack: Path | None = self.folder.parent / "driver_voices" / "elevenlabs" / "cb"   # the driver (ElevenLabs)
        self.allow_nsfw = False              # Settings > CB: the gritty lines (nsfw = 1)
        self.region: str | None = None       # where the player is now (regional characters only there)
        self.arc_progress: dict[str, int] = {}   # arc id -> last step heard (saved by the app)
        self.arcs_changed = False
        self.last_speakers: list[str] = []
        self.regional = True                  # 0.63.7: weight the NAS cast by where they run (Settings > CB)
        self.load()

    # -- loading -----------------------------------------------------------------
    def load(self) -> None:
        self.characters, self.lines, self.warnings = {}, [], []
        cpath = self.folder / "characters_nas.csv"
        if not cpath.is_file():
            return
        with open(cpath, newline="", encoding="utf-8-sig") as f:
            crows = list(csv.DictReader(f))
        for r in crows:
            cid = (r.get("character_id") or "").strip()
            if not cid or not on_cb(r):
                continue                          # 2026-11-10: the in-cab devices / the player's driver: not on the CB
            desc = (r.get("voice_description") or "").strip()
            try:                              # age column, else the first number of the voice description
                age = int(str(r.get("age") or (re.findall(r"\b(\d{2})\b", desc) or ["40"])[0]).strip())
            except ValueError:
                age = 40
            sex = (r.get("sex") or r.get("gender") or "").strip()
            sex = {"m": "male", "f": "female", "x": "other"}.get(sex.lower(), sex)
            self.characters[cid] = Character(cid, (r.get("name") or cid).strip(), sex, age,
                                             (r.get("pace") or "steady").strip(),
                                             (r.get("elevenlabs_voice_id") or "").strip(), dict(r))
        # 0.68: one listing per audio folder instead of an is_file per line (the 10 s start-up on a test PC)
        listed = {}
        for folder in (self.folder / "audio_nas", self.driver_pack):
            try:
                listed[folder] = {e.name for e in os.scandir(folder) if e.is_file()} if folder else set()
            except OSError:
                listed[folder] = set()
        seen = set()
        rows = []
        for lf in (self.folder / "lines_nas.csv", self.folder / "lines_app.csv"):
            if lf.is_file():
                with open(lf, newline="", encoding="utf-8-sig") as f:
                    rows += list(csv.DictReader(f))
        for n, r in enumerate(rows, start=2):
            aid = (r.get("asset_id") or r.get("line_id") or "").strip()
            cid = (r.get("character_id") or "").strip()
            text = (r.get("text") or "").strip()
            if not aid or not text:
                continue
            if aid in seen:
                self.warnings.append(f"line {n}: duplicate asset_id {aid}")
                continue
            seen.add(aid)
            if cid == DRIVER and cid not in self.characters:
                self.characters[cid] = Character(DRIVER, "You", "male", 45, "steady")
            if cid not in self.characters:
                continue                       # a speaker of the old cast (0.74.18: gone) or not voiced yet
            base = aid.split("~")[0]           # 0.39: "<id>~<alt>" = the same recording under other tags
            folder = self.driver_pack if cid == DRIVER else self.folder / "audio_nas"
            file = next((str(folder / f"{base}{ext}") for ext in (".wav", ".mp3") if f"{base}{ext}" in listed[folder]),
                        None)
            if file is None:
                continue                       # 0.74.18: nothing is read by a stand-in voice any more
            kind = (r.get("kind") or "statement").strip().lower()
            req, prov = _split(r.get("requires")), _split(r.get("provides"))
            if kind in OPENERS and req and not prov:     # a question "requiring" what it asks for
                req, prov = [], req
            try:
                p = float(str(r.get("response_probability") or "0").strip())
            except ValueError:
                p = 0.0
            when = _split(r.get("when"))
            ev = (r.get("semantic_event") or "").lower()
            if not ev:                         # format without semantic_event: kind + its token
                ev = f"{(r.get('kind') or 'statement').strip().lower()}." + ((r.get("provides") or r.get("requires") or "").split("|")[0].strip() or "general")
                reported = [t[:-9] for t in prov if t.endswith("_reported")]
                if kind == "report" and reported:      # report.police, report.accident ... (the CB report keys)
                    ev = f"report.{reported[0]}"
            if "semantic_event" in r and "fine" in when and "fine" not in ev and "ticket" not in ev:
                when.remove("fine")                          # "fine" = the ticket event, not fine weather
                self.warnings.append(f"{aid}: when-tag 'fine' means a traffic ticket; ignored here")
            self.lines.append(Line(aid, cid, ev, kind, text, req, prov,
                                   max(0.0, min(1.0, p)), when,
                                   (r.get("mood") or "").strip(), file,
                                   str(r.get("nsfw") or "0").strip() in ("1", "true", "yes"),
                                   (r.get("fragment") or "full").strip().lower() or "full",
                                   (r.get("arc") or "").strip()))

    def __len__(self) -> int:
        return len(self.lines)


    # -- choosing ------------------------------------------------------------------
    def _fits(self, ln: Line, tags: set[str], rng: random.Random) -> bool:
        if ln.nsfw and not self.allow_nsfw:
            return False
        if tags & {"rain", "fog", "overcast"} and "rain" not in ln.when and SUNNY.search(ln.text):
            return False
        ch = self.characters.get(ln.cid)
        home = ((ch.raw.get("region") or "any").strip().lower() if ch else "any") or "any"
        if home != "any" and home != self.region:
            return False                                          # regional people are heard only there
        if ln.arc:
            arc, _, step = ln.arc.partition(":")
            if not step.isdigit() or int(step) != self.arc_progress.get(arc, 0) + 1:
                return False                                      # stories go step by step, across sessions
        for t in ln.when:
            if t in IGNORED_TAGS:
                continue
            if t in UNSEEN_WEATHER:
                if "rain" in tags and t != "wind":   # fog / overcast lines only when we do not see rain
                    return False
                if "wx_known" in tags and t in ("fog", "overcast") and not tags & {"fog", "overcast"}:
                    return False                 # 0.74.20: the sky is known - fog / overcast only when it is so
                continue
            if t == "day" and tags & {"morning", "evening"}:     # "day" also covers morning and evening
                continue
            if t == "night" and "late_night" in tags:
                continue
            if t not in tags:
                return False
        if "rain" not in ln.when and ln.event.startswith("road.ahead.clear") and "rain" in tags:
            return False                                          # "dry road" while it rains on us
        return True

    def _weight(self, ln: Line) -> float:
        w = 1.0
        if ln.asset_id in self.recent or ln.asset_id.split("~")[0] in self.recent:
            return 0.0
        if any(t in UNSEEN_WEATHER for t in ln.when):
            w *= 0.3
        if any(t in EVENT_TAGS for t in ln.when):
            w *= 5                                                # it just happened: talk about it
        elif ln.when:
            w *= 1.5
        if ln.cid in self.last_speakers[-3:]:
            w *= 0.3
        if ln.cid == DRIVER:
            w *= 0.5                                              # you talk now and then, not all the time
        elif self.regional:
            ch = self.characters.get(ln.cid)
            share = presence_share(ch.raw.get("presence") or "", self.region) if ch else None
            if share is not None:                                 # 0.63.7: locals often, drivers passing through rarely
                w *= 0.2 + 3.0 * share
        return w

    def _choose(self, cands: list[Line], rng: random.Random) -> Line | None:
        weighted = [(self._weight(c), c) for c in cands]
        weighted = [(w, c) for w, c in weighted if w > 0]
        if not weighted:
            return None
        r = rng.uniform(0, sum(w for w, _ in weighted))
        for w, c in weighted:
            r -= w
            if r <= 0:
                return c
        return weighted[-1][1]

    def compose(self, tags: set[str], rng: random.Random, max_turns: int = 4, max_answers: int = 2,
                p_more: float = 0.3, chime_in: bool = False) -> list[Line]:
        """One exchange for the moment: an opener, maybe replies, maybe silence.
        0.47.4: max_answers / p_more let the new (NAS) cast talk longer: several drivers chime in on one topic."""
        fits = [ln for ln in self.lines if self._fits(ln, tags, rng)]
        openers = [ln for ln in fits if ln.kind in OPENERS and not ln.requires and ln.fragment in ("full", "body")
                   and not number_only(ln.text)]          # 2026-11-10: a number read out never opens a talk
        first = self._choose(openers, rng)
        if first is None:
            self.recent.clear()
            first = self._choose(openers, rng)
            if first is None:
                return []
        said, spoken = [first], set(first.provides)
        topic = any(t.startswith("t.") for t in first.provides)
        answers = 0
        while len(said) < max_turns:
            last = said[-1]
            p = min(last.p_reply, 0.85) if last is first else (p_more if chime_in else min(last.p_reply, p_more))
            if rng.random() >= p:
                break
            speakers = {s.cid for s in said}
            used = {s.asset_id for s in said}
            pool = [ln for ln in fits if ln.kind in REPLIES and ln.requires and set(ln.requires) <= spoken
                    and ln.asset_id not in used and ln.cid != last.cid]
            acks = [ln for ln in pool if ln.kind == "ack" and ln.cid == first.cid]       # the asker thanks
            facts = [ln for ln in pool if ln.kind != "ack" and ln.cid not in speakers
                     and not (chime_in and ln.kind == "signoff")
                     and (chime_in or not (ln.provides and set(ln.provides) <= spoken))]   # nothing new: skip
            # chime_in (0.47.4, new cast): another driver may add their own take on the same topic; a sign-off
            # comes at most once, from someone who took part, and ends the talk
            nxt = self._choose(facts, rng) if facts and answers < max_answers and (answers == 0 or rng.random() < (0.5 if max_answers <= 2 else 0.65)) else None
            if nxt is None:
                nxt = self._choose(acks, rng) if answers else None
                if nxt is None and chime_in and answers and rng.random() < 0.4:
                    nxt = self._choose([ln for ln in pool if ln.kind == "signoff" and ln.cid in speakers], rng)
                if nxt is None:
                    break
            else:
                answers += 1
            said.append(nxt)
            # 0.63.4: the talk stays on the opener's topic - an answer may touch another topic ("how's the road?" ->
            # "dust out west"), but the next driver chimes in on the question, not on that side topic (no drift
            # weather -> traffic -> truck -> road)
            spoken |= {t for t in nxt.provides if not (t.startswith("t.") and topic)}
            if nxt.kind in ("ack", "signoff"):
                break
        for ln in said:
            if ln.arc:
                arc, _, step = ln.arc.partition(":")
                self.arc_progress[arc] = int(step)
                self.arcs_changed = True
        for ln in said:
            self.recent = (self.recent + [ln.asset_id.split("~")[0]])[-max(10, len(self.lines) // 3):]
            self.last_speakers = (self.last_speakers + [ln.cid])[-6:]
        return said

    def fragments(self, ln: Line, tags: set[str], rng: random.Random) -> tuple[Line | None, Line | None]:
        """Maybe an opener ("Hey westbound,") and/or a closer ("Y'all be safe.") of the same person around a line."""
        if ln.fragment not in ("full", "body") or ln.kind in ("ack", "signoff"):
            return None, None
        mine = [x for x in self.lines if x.cid == ln.cid and x.fragment in ("open", "close") and self._fits(x, tags, rng)]
        opens = [x for x in mine if x.fragment == "open"]
        closes = [x for x in mine if x.fragment == "close"]
        o = rng.choice(opens) if opens and rng.random() < (0.6 if ln.fragment == "body" else 0.3) else None
        c = rng.choice(closes) if closes and rng.random() < (0.5 if ln.fragment == "body" else 0.2) else None
        return o, c

    def compose_report(self, kind: str, tags: set[str], rng: random.Random, fixed: bool = False) -> list[Line]:
        """The player reported something on the CB (police, accident, roadwork, traffic, debris, weather):
        the driver's line (with the heading when known), then maybe a thank-you or two."""
        mine = [ln for ln in self.lines if ln.cid == DRIVER and ln.event == f"report.{kind}" and self._fits(ln, tags, rng)]
        if not mine:
            return []
        directed = [ln for ln in mine if set(ln.when) & {"eastbound", "westbound", "northbound", "southbound"}]
        if fixed:                     # the same key always says the same line
            first = sorted([ln for ln in mine if ln not in directed] or mine, key=lambda ln: ln.asset_id)[0]
        else:
            pool = directed if directed and rng.random() < 0.5 else [ln for ln in mine if ln not in directed] or mine
            first = rng.choice(pool)
        said, spoken = [first], set(first.provides)
        if rng.random() < first.p_reply:
            acks = [ln for ln in self.lines if ln.kind in REPLIES and ln.requires and set(ln.requires) <= spoken
                    and ln.cid != DRIVER and self._fits(ln, tags, rng)]
            if not acks:            # no thank-you written for reports yet: the cast's short acks that fit anything
                acks = [ln for ln in self.lines if ln.kind == "ack" and ln.cid != DRIVER and "~" not in ln.asset_id
                        and generic_ack(ln.text) and self._fits(ln, tags, rng)]
            nxt = self._choose(acks, rng)
            if nxt:
                said.append(nxt)
                if rng.random() < 0.25:
                    second = self._choose([a for a in acks if a.cid != nxt.cid], rng)
                    if second:
                        said.append(second)
        for ln in said[1:]:
            self.recent = (self.recent + [ln.asset_id])[-max(10, len(self.lines) // 3):]
        return said

    def rage(self, kind: str, tags: set[str], rng: random.Random) -> Line | None:
        """Road rage: somebody you cut off ("cutoff") or blinded with your high beams ("highbeam").
        About your truck's brand when there is a line for it."""
        pool = [ln for ln in self.lines if ln.kind == kind and ln.cid != DRIVER and self._fits(ln, tags, rng)]
        branded = [ln for ln in pool if ln.when]
        cands = branded if branded and rng.random() < 0.3 else [ln for ln in pool if not ln.when] or pool
        got = self._choose(cands, rng)
        if got is None and cands:            # all said lately: start over
            ids = {ln.asset_id for ln in cands}
            self.recent = [r for r in self.recent if r not in ids]
            got = self._choose(cands, rng)
        if got:
            self.recent = (self.recent + [got.asset_id])[-max(10, len(self.lines) // 3):]
        return got

    def replies_to(self, token: str, tags: set[str], rng: random.Random) -> list[Line]:
        """Somebody answers something the driver said that is not a library line (e.g. a weather remark)."""
        pool = [ln for ln in self.lines if ln.cid != DRIVER and ln.kind in REPLIES and token in ln.requires
                and self._fits(ln, tags, rng)]
        got = self._choose(pool, rng)
        if got:
            self.recent = (self.recent + [got.asset_id])[-max(10, len(self.lines) // 3):]
        return [got] if got else []

    # -- checking (for the creative side) ---------------------------------------------
    def report(self) -> list[str]:
        out = list(self.warnings)
        req_all = {t for ln in self.lines for t in ln.requires}
        prov_all = {t for ln in self.lines for t in ln.provides}
        for t in sorted(req_all - prov_all):
            out.append(f"requires '{t}' but no line provides it")
        for ln in self.lines:
            odd = [t for t in ln.when if t not in KNOWN_TAGS | UNSEEN_WEATHER | IGNORED_TAGS]
            if odd:
                out.append(f"{ln.asset_id}: unknown when-tags {odd}")
        return out
