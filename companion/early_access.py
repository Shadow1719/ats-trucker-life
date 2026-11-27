"""2026-11-04 (the maintainer: "we keep promoting the Patreon - its members should get something"): early access for the
members of Trucker Life's Patreon (services/licence-worker: /v1/patreon/*).

"Connect Patreon" opens the Worker's link in the browser; the player allows it on Patreon (the plain "identity" scope:
Patreon tells the Worker only whether this account is an active member of OUR campaign, and at what amount). The app
picks up an "early" token signed by our licence key (licences.PUBLIC), bound to this PC, valid 14 days offline and
renewed weekly while the membership lasts. An addon whose signed manifest says "early_until": "YYYY-MM-DD" loads before
that date only with a valid token (feature_addons.checked); from that date it is everybody's.

Stored in <data>/addons/early.json: {token, tried, early: {addon: date}} - no Patreon login, no e-mail."""
from __future__ import annotations

import json
import time
from datetime import date
from pathlib import Path

from . import addons, licences

RENEW_AFTER = 7 * 86400          # the token (14 days) is renewed after a week, while online
RETRY_AFTER = 6 * 3600
POLL_EVERY = 3.0                 # seconds between "did the player allow it yet?"
POLL_FOR = 600.0                 # the Worker keeps the request 15 min; we stop asking after 10
GONE = {"not_member", "token"}   # answers that end early access on this PC
MESSAGES = {
    "not_member": "This Patreon account is not an active member of Trucker Life's Patreon. Early access comes with "
                  "a membership.",
    "denied": "Patreon was not connected.",
    "expired": "The Patreon page was not answered in time. Press Connect Patreon again.",
    "pending": "Waiting for Patreon - allow Trucker Life in the browser page.",
    "offline": "The licence server cannot be reached - check the internet connection and try again.",
    "error": "Patreon did not answer. Try again in a minute.",
    "no_name": "Patreon gave no name for this account yet - disconnect and connect Patreon again.",
    "members_only": "The Supporters list is for paying members.",
    "plus_only": "25% off the paid addons comes with the $5 Patreon tier (with early access and the LAB).",
    "not_set_up": "The member discount is not set up in the store yet - the normal price opens.",
}
# 2026-11-05 (the maintainer: "a clear difference between them - the one who pays must get something concrete"):
#   follower (connected, $0) = nothing early; member ($3) = the early addons + the LAB; plus ($5) = the early addons
#   + the LAB + 25% off the paid addons; dev (his own account) = everything.
LAB_TIERS = ("member", "plus", "dev")
DISCOUNT_TIERS = ("plus", "dev")
TIER_NAMES = {"follower": "free follower", "member": "member ($3)", "plus": "member ($5)", "dev": "dev"}


def message(error: str) -> str:
    return MESSAGES.get(error, f"The licence server answered: {error}")


def _file(data: Path) -> Path:
    return addons.addons_dir(data) / "early.json"


def load(data: Path) -> dict:
    try:
        d = json.loads(_file(data).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(data: Path, d: dict) -> None:
    f = _file(data)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    tmp.replace(f)


def valid(data: Path, mh: str | None = None, public: bytes | None = None, now: float | None = None) -> dict | None:
    """The early token's claims when this PC holds a valid one (offline)."""
    return licences.claims(load(data).get("token", ""), mh=mh or licences.machine_hash(), now=now, kind="early",
                           public=public)


def locked(data: Path, until: str | None, today: date | None = None, **kw) -> bool:
    """An addon with "early_until" before that date and no valid early token here: not loaded."""
    if not until:
        return False
    try:
        day = date.fromisoformat(str(until))
    except ValueError:
        return True                                   # a date we cannot read: never loaded early by mistake
    return (today or date.today()) < day and tier(data, **kw) not in LAB_TIERS   # 2026-11-05: followers wait too


def tier(data: Path, **kw) -> str | None:
    """The tier of this PC's valid early token (an old token without one = member), None when not connected."""
    c = valid(data, **kw)
    return ((c or {}).get("tier") or "member") if c else None


def lab(data: Path, **kw) -> bool:
    """The LAB (the features not confirmed in game yet) for the paying members."""
    return tier(data, **kw) in LAB_TIERS


def discount(data: Path, **kw) -> bool:
    """25% off the paid addons (the $5 tier)."""
    return tier(data, **kw) in DISCOUNT_TIERS



def connect(data: Path, open_url=None, send=licences.post, wait=time.sleep, poll_for: float = POLL_FOR,
            log=lambda m: None, public: bytes | None = None) -> dict:
    """Connect Patreon: the browser page, then the token once the player allowed it. Blocks (run it in a thread)."""
    if open_url is None:
        import webbrowser
        open_url = webbrowser.open
    mh = licences.machine_hash()
    b = send("/v1/patreon/begin", {"machine_hash": mh})
    url = str(b.get("url") or "")
    if not b.get("ok") or not url.startswith("https://www.patreon.com/"):
        return {"ok": False, "error": b.get("error") or "error", "message": message(b.get("error") or "error")}
    open_url(url)
    end = time.monotonic() + poll_for
    while True:
        r = send("/v1/patreon/poll", {"state": b.get("state"), "machine_hash": mh})
        if r.get("ok"):
            if licences.claims(r.get("token", ""), mh=mh, kind="early", public=public) is None:
                return {"ok": False, "error": "bad_token", "message": message("bad_token")}
            tier = (licences.claims(r["token"], mh=mh, kind="early", public=public) or {}).get("tier") or "member"
            _save(data, {"token": r["token"], "tried": time.time(), "early": r.get("early") or {}})
            log(f"Patreon: connected ({tier})")
            return {"ok": True, "tier": tier}
        err = r.get("error") or "error"
        if err not in ("pending", "offline") or time.monotonic() > end:
            err = "expired" if err == "pending" else err
            log(f"Patreon: not connected ({err})")
            return {"ok": False, "error": err, "message": message(err)}
        wait(POLL_EVERY)


def renew(data: Path, send=licences.post, log=lambda m: None, public: bytes | None = None, force: bool = False,
          now: float | None = None) -> dict:
    d = load(data)
    if not d.get("token"):
        return {"ok": False, "error": "none"}
    now = time.time() if now is None else now
    d["tried"] = now
    r = send("/v1/patreon/refresh", {"token": d["token"], "machine_hash": licences.machine_hash()})
    if r.get("ok") and licences.claims(r.get("token", ""), mh=licences.machine_hash(), kind="early", public=public):
        d.update(token=r["token"], early=r.get("early") or d.get("early") or {})
        _save(data, d)
        return {"ok": True}
    err = r.get("error") or "error"
    if err in GONE:
        _save(data, {})
        log(f"Patreon: early access ended ({err})")
    else:
        _save(data, d)                                # offline: the token keeps working until it runs out
    return {"ok": False, "error": err}


def tick(data: Path, send=licences.post, log=lambda m: None, now: float | None = None) -> bool:
    """From the app's hourly tick: renew a week-old token (not again within 6 h of a try). True = it tried."""
    d = load(data)
    if not d.get("token"):
        return False
    now = time.time() if now is None else now
    try:
        body = licences._unb64(d["token"].split(".")[0])          # noqa: SLF001 - the claims, signature checked on use
        iat = float(json.loads(body).get("iat") or 0)
    except (ValueError, IndexError):
        iat = 0.0
    if now - iat < RENEW_AFTER or now - float(d.get("tried") or 0) < RETRY_AFTER:
        return False
    renew(data, send=send, log=log, now=now)
    return True


def disconnect(data: Path, send=licences.post, log=lambda m: None) -> None:
    d = load(data)
    if d.get("token"):
        send("/v1/patreon/disconnect", {"token": d["token"]})
    _save(data, {})
    log("Patreon: disconnected")


def show_name(data: Path, show: bool, send=licences.post) -> dict:
    """2026-11-04 (the maintainer: "the name from Patreon - else anyone can write ugly things; only a button: show my name"):
    the member's PATREON name in the app's Supporters list, on / off. Nothing is typed. Needs early access."""
    d = load(data)
    if not d.get("token"):
        return {"ok": False, "error": "token"}
    r = send("/v1/patreon/name", {"token": d["token"], "show": bool(show)})
    if r.get("ok"):
        d["name"] = r.get("name") or ""
        _save(data, d)
    return r


def dev(data: Path, **kw) -> bool:
    """2026-11-04: the dev tier (the Worker's PATREON_DEV - the maintainer's own Patreon account): every addon, paid too."""
    c = valid(data, **kw)
    return bool(c) and c.get("tier") == "dev"


def supporters(base: str = licences.WORKER) -> list[str]:
    """The names the members chose to show (the Worker's /v1/supporters); [] offline."""
    import urllib.request
    try:
        req = urllib.request.Request(base + "/v1/supporters", headers={"User-Agent": "TruckerLife-app"})
        with urllib.request.urlopen(req, timeout=15) as r:
            names = json.loads(r.read() or b"{}").get("names") or []
    except (OSError, ValueError):
        return []
    return [str(n)[:32] for n in names if isinstance(n, str)][:500]


def status(data: Path) -> dict:
    """For the Addons tab: connected?, until when, the addons in early access now."""
    c = valid(data)
    d = load(data)
    today = date.today().isoformat()
    # 2026-11-05: follower (nothing early) / member / plus / dev - LAB and discount say what this tier gets
    t = ((c or {}).get("tier") or "member") if c else None
    return {"connected": c is not None, "tier": t, "lab": t in LAB_TIERS, "discount": t in DISCOUNT_TIERS,
            "until": time.strftime("%Y-%m-%d", time.localtime(c["exp"])) if c else None,
            "early": {a: u for a, u in (d.get("early") or {}).items() if str(u) > today}, "name": d.get("name") or ""}
