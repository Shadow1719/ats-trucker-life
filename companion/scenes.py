"""0.73.19: police, DOT and gate scenes, step by step (26 speakers, 370 lines in data/knockers/
scene_lines.jsonl; the  window knocks stay in knock.py).

A scene is one speaker through the steps of a reason, played one line per step:
  inspections / stops / scale / HOS / defects:  greet -> ask -> check -> ONE result -> release
  gate check-in:  greet -> ask -> direct (or wait) -> release      gate check-out:  greet -> ask -> direct -> release
  pretrip_seen:   one friendly line (rare - the app decides how rare)
The result is chosen by what really happened (a game fine -> result_ticket, a scale that passed -> result_ok, an open
defect written up with a fine -> result_ticket ...), never at random ( playback contract).
Who: speakers whose lines exist for that reason and step, of the right country (US troopers / DOT in the US; OPP,
RCMP, MTO, Quebec in Canada - GPT: never route a Canadian officer to a US stop or the reverse), on shift (day / night
lines). HOS stops: US speakers only (Canadian HOS lines were left out on purpose). A line heard lately is avoided.
Placeholders: {speed} / {limit} in the country's unit, {defect} (a noun phrase), {door}, {city}.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

from .knock import load_scenes

CANADA = {"AB", "BC", "MB", "NB", "NL", "NS", "NT", "NU", "ON", "PE", "QC", "SK", "YT"}
STEPS = {
    "gate_checkin": ("greet", "ask", "direct", "release"),
    "gate_checkout": ("greet", "ask", "direct", "release"),
    "pretrip_seen": ("greet",),
}
INSPECTION_STEPS = ("greet", "ask", "check", "RESULT", "release")
# the lines carry no outcome tag ("the state gates must be enforced by the scene controller"): when all
# went well, a step's lines that speak of a problem are left out (when another line remains for that step)
TROUBLE = ("exceed", "overweight", "over the limit", "doesn't match", "does not match", "mismatch", "reweigh",
           "violation", "citation", "ticket", "out of service", "out-of-service", "correction",
           "can't let you", "cannot let you", "too early", "early for", "tomorrow", "come back", "wait in the",
           "not on the list", "no appointment", "wrong door", "problem")
RESULTS = ("result_ok", "result_warning", "result_ticket")


@dataclass
class SceneLine:
    char: str
    name: str
    role: str
    text: str
    line_id: str
    step: str


@dataclass
class Scene:
    reason: str
    char: str
    name: str
    role: str
    lines: list = field(default_factory=list)


class Director:
    def __init__(self, cast: tuple[dict, list[dict]] | None = None, rng: random.Random | None = None):
        self.chars, self.lines = cast or load_scenes()
        self.rng = rng or random.Random()
        self.recent: list[str] = []
        self.last_speaker: dict[str, str] = {}      # reason -> speaker, so the same guard is not always on

    # -- who --------------------------------------------------------------------------------------------------------
    def _canadian(self, cid: str) -> bool:
        return str(self.chars.get(cid, {}).get("home_state") or "").upper() in CANADA

    def _ok_time(self, ln: dict, night: bool) -> bool:
        t = ln.get("time") or ["any"]
        return "any" in t or ("night" in t) == night

    def speakers(self, reason: str, canada: bool, night: bool, steps, calm: bool = False) -> list[str]:
        """Speakers with a line for every step of this scene (results: at least the one asked); calm = for the
        steps before / after the result only lines that speak of no problem count (an all-well scene)."""
        by: dict[str, set] = {}
        for ln in self.lines:
            if ln.get("reason") != reason or not self._ok_time(ln, night):
                continue
            if self._canadian(ln["char"]) != canada:
                continue
            if calm and ln.get("step") not in RESULTS and any(w in ln["text"].lower() for w in TROUBLE):
                continue
            by.setdefault(ln["char"], set()).add(ln.get("step"))
        return [c for c, have in by.items() if all(s in have for s in steps)]

    def pa_line(self, cid: str | None, avoid=()) -> SceneLine | None:
        """0.74.4: one of the officer's loudspeaker lines before a stop (step "pullover"), not one just heard."""
        pool = [ln for ln in self.lines if ln.get("char") == cid and ln.get("step") == "pullover"]
        if not pool:
            return None
        ln = self.rng.choice([x for x in pool if x["id"] not in avoid] or pool)
        ch = self.chars.get(cid, {})
        return SceneLine(cid, ch.get("name") or cid, ch.get("role") or "", ln["text"], ln["id"], "pullover")

    # -- what --------------------------------------------------------------------------------------------------------
    def build(self, reason: str, *, result: str | None = None, canada: bool = False, night: bool = False,
              speed: float | None = None, limit: float | None = None, defect: str | None = None,
              city: str | None = None, prefer: str | None = None) -> Scene | None:
        """One scene for what happened; None when no speaker fits (then the app says nothing)."""
        if reason in STEPS:
            steps = STEPS[reason]
        else:
            if result not in RESULTS:
                result = "result_ok"
            steps = tuple(result if s == "RESULT" else s for s in INSPECTION_STEPS)
        if reason == "hos_violation" and canada:
            return None                                      # GPT: Canadian HOS left out (different rules)
        calm = result in (None, "result_ok")
        cands = self.speakers(reason, canada, night, steps, calm) or self.speakers(reason, canada, night, steps)
        if not cands and reason in STEPS and len(steps) > 1:  # a gate without a 'direct' line: skip that step
            steps = tuple(s for s in steps if s != "direct")
            cands = self.speakers(reason, canada, night, steps, calm) or self.speakers(reason, canada, night, steps)
        if not cands:
            return None
        last = self.last_speaker.get(reason)
        pool = [c for c in cands if c != last] or cands
        cid = prefer if prefer in cands else self.rng.choice(pool)       # a follow-up: the same officer goes on
        self.last_speaker[reason] = cid
        ch = self.chars.get(cid, {})
        name, role = str(ch.get("name") or cid), str(ch.get("role") or "")
        unit = "km/h" if canada else "mph"
        sub = {"speed": f"{int(round(speed))} {unit}" if isinstance(speed, (int, float)) else "",
               "limit": f"{int(round(limit))}" if isinstance(limit, (int, float)) else "",
               "defect": defect or "equipment", "door": str(self.rng.randint(2, 48)), "city": city or "town"}
        sc = Scene(reason, cid, name, role)
        for st in steps:
            mine = [ln for ln in self.lines if ln["char"] == cid and ln.get("reason") == reason
                    and ln.get("step") == st and self._ok_time(ln, night)]
            if calm and st not in RESULTS:                      # all went well: no line about a problem
                quiet = [ln for ln in mine if not any(w in ln["text"].lower() for w in TROUBLE)]
                if not quiet and st not in ("greet", "ask"):
                    continue                                  # a step that only speaks of trouble: left out
                mine = quiet or mine
            if not mine:
                continue
            if reason == "speeding_stop" and not sub["speed"]:
                mine = [ln for ln in mine if "{speed}" not in ln["text"] and "{limit}" not in ln["text"]] or mine
            fresh = [ln for ln in mine if ln["id"] not in self.recent] or mine
            ln = self.rng.choice(fresh)
            self.recent = (self.recent + [ln["id"]])[-60:]
            try:
                text = ln["text"].format(**sub)
            except (KeyError, IndexError, ValueError):
                text = ln["text"]
            sc.lines.append(SceneLine(cid, name, role, text, ln["id"], st))
        return sc
