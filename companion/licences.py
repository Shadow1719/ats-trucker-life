"""0.74.26 (services/licence-worker/README.md; the maintainer 2026-11-03: "what stops a player with the open Framework from
taking the paid addons?" - Polar sells them, our Worker licenses them): a paid addon's licence on this PC.

The player types the key Polar gave him once. The Worker activates it for this PC (a slot of the key's 3) and answers
with a token signed by OUR licence key (PUBLIC below - the Worker's /v1/public-key): the addon, this PC's machine hash,
the activation, an expiry 30 days out. The app checks that token offline at each start; a paid addon folder without a
valid one is not loaded (feature_addons.checked). Once a day while online the token is refreshed - a refunded or
revoked licence stops there. The addon's files come from the Worker too (a 10-minute download token) and install like
any signed addon (addons.install: our addon signature, every file's SHA-256).

Stored in <data>/addons/licences.json: {addon: {key, activation_id, token, tried}} - the player's own key (it is in
his Polar e-mail as well), never sent anywhere but the Worker."""
from __future__ import annotations

import base64
import functools
import hashlib
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import addons, ed25519

WORKER = "https://trucker-life-licences.trucker-life-app.workers.dev"
PUBLIC = base64.urlsafe_b64decode("zi4YnMACUmZ_alWkGeBKWmWWr3iT_ellnalcjWyj3BQ=")   # the licence key, not the addons'
REFRESH_AFTER = 86400            # a token older than a day is refreshed (while online)
RETRY_AFTER = 6 * 3600           # a refresh that could not reach the Worker waits this long
PACKAGE = "package.tladdon"      # the addon's package in the Worker's store: <addon>/package.tladdon
GONE = {"revoked", "not_valid", "wrong_addon", "unknown_key"}   # answers that end the licence on this PC
SALT = b"trucker-life-licence-v1"


@functools.lru_cache(maxsize=1)
def machine_hash() -> str:
    """This PC, as the Worker and the token know it: Windows' MachineGuid, salted and hashed (never the GUID itself)."""
    guid = ""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0,
                            winreg.KEY_READ | getattr(winreg, "KEY_WOW64_64KEY", 0)) as k:
            guid = str(winreg.QueryValueEx(k, "MachineGuid")[0])
    except (ImportError, OSError):
        import uuid
        guid = "node-%012x" % uuid.getnode()
    return base64.urlsafe_b64encode(hashlib.sha256(SALT + guid.encode()).digest()).decode().rstrip("=")


def _file(data: Path) -> Path:
    return addons.addons_dir(data) / "licences.json"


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


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def claims(token: str, addon: str | None = None, mh: str | None = None, now: float | None = None,
           kind: str = "licence", public: bytes | None = None) -> dict | None:
    """The token's claims when our licence key signed it, it is of `kind`, for `addon` and this PC, and not expired."""
    try:
        body, sig = str(token).split(".")
        if not ed25519.verify(public or PUBLIC, body.encode("ascii"), _unb64(sig)):
            return None
        c = json.loads(_unb64(body))
    except (ValueError, TypeError):
        return None
    if not isinstance(c, dict) or c.get("kind") != kind or c.get("v") != 1:
        return None
    if addon is not None and c.get("addon") != addon or mh is not None and c.get("mh") != mh:
        return None
    exp = c.get("exp")
    return c if isinstance(exp, (int, float)) and exp > (time.time() if now is None else now) else None


def valid(data: Path, addon: str, mh: str | None = None, public: bytes | None = None) -> dict | None:
    """The licence claims when this PC holds a valid token for the addon (offline - no network)."""
    got = load(data).get(addon) or {}
    return claims(got.get("token", ""), addon, mh or machine_hash(), public=public)


def post(path: str, body: dict, base: str = WORKER) -> dict:
    req = urllib.request.Request(base + path, json.dumps(body).encode(),
                                 {"Content-Type": "application/json", "User-Agent": "TruckerLife-app"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        raw = e.read()
    except (urllib.error.URLError, OSError) as e:
        return {"ok": False, "error": "offline", "detail": str(e)}
    try:
        got = json.loads(raw or b"{}")
        return got if isinstance(got, dict) else {"ok": False, "error": "bad_answer"}
    except ValueError:
        return {"ok": False, "error": "bad_answer"}


def get_file(addon_token: str, name: str, out: Path, base: str = WORKER) -> Path:
    from urllib.parse import urlencode
    req = urllib.request.Request(f"{base}/v1/download?{urlencode({'t': addon_token, 'f': name})}",
                                 headers={"User-Agent": "TruckerLife-app"})
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".part")
    with urllib.request.urlopen(req, timeout=60) as r, tmp.open("wb") as f:
        for chunk in iter(lambda: r.read(1 << 20), b""):
            f.write(chunk)
    tmp.replace(out)
    return out


MESSAGES = {
    "activation_limit": "This key is already in use on 3 PCs. Move it from one of them first (Licensed - Move to another PC).",
    "unknown_key": "Polar does not know this key. Copy it again from the e-mail or the Polar page.",
    "wrong_addon": "This key is for another addon.",
    "revoked": "This licence was refunded or revoked.",
    "not_valid": "This licence is not valid on this PC any more. Type the key again.",
    "offline": "The licence server cannot be reached - check the internet connection and try again.",
    "bad_request": "That does not look like a licence key.",
    "not_set_up": "Buying this addon in the app is not set up yet.",
    "expired": "The payment page expired - press Buy again.",
    "failed": "The payment did not go through - press Buy again.",
    "buy_timeout": "No payment seen for 30 minutes. If you paid, type the key from the Polar e-mail here.",
    "polar_error": "The store did not answer - try again in a minute.",
    "not_on_sale": "Paid addons are not on sale yet - coming soon.",       # 0.76.1: the server's sales switch
}
BUY_POLL_EVERY = 4.0             # seconds between "paid yet?"
BUY_POLL_FOR = 1800.0            # the Worker keeps the purchase 2 hours; the app waits 30 minutes


def message(error: str) -> str:
    return MESSAGES.get(error, f"The licence server answered: {error}")


def activate(data: Path, addon: str, key: str, send=post, fetch=get_file, install=addons.install,
             log=lambda m: None, public: bytes | None = None) -> dict:
    """Activate the key on this PC, then download and install the addon. {"ok", "error"/"message", "manifest"}."""
    key, mh = str(key or "").strip(), machine_hash()
    r = send("/v1/activate", {"key": key, "addon_id": addon, "machine_hash": mh})
    if not r.get("ok"):
        return {"ok": False, "error": r.get("error", "?"), "message": message(r.get("error", "?"))}
    if not claims(r.get("token", ""), addon, mh, public=public):
        return {"ok": False, "error": "bad_token", "message": "The licence server's answer is not signed by Trucker Life."}
    d = load(data)
    d[addon] = {"key": key, "activation_id": r.get("activation_id"), "token": r["token"], "tried": time.time()}
    _save(data, d)
    log(f"Licences: {addon} activated on this PC")
    return dict(_download(data, addon, r.get("download_token", ""), fetch, install, log), ok=True)


def buy(data: Path, addon: str, early_token: str | None = None, open_url=None, send=None, wait=time.sleep,
        poll_for: float = BUY_POLL_FOR, log=lambda m: None, activate_fn=None) -> dict:
    """2026-11-05 (the maintainer: "can the app validate the licence by itself after you paid?"): Buy opens a Polar checkout the
    Worker made for this PC (25% off with the $5 Patreon tier's early token); the app waits for the payment, gets the
    licence key from the Worker - the same one Polar e-mails - and activates it as if it were typed."""
    send = send or post                              # looked up now (tests patch licences.post)
    mh = machine_hash()
    b = send("/v1/buy/begin", {"addon": addon, "machine_hash": mh, **({"token": early_token} if early_token else {})})
    url = str(b.get("url") or "")
    if not b.get("ok") or not url.startswith("https://"):
        e = b.get("error") or "polar_error"
        return {"ok": False, "error": e, "message": message(e)}
    if open_url is None:
        import webbrowser
        open_url = webbrowser.open
    open_url(url)
    log(f"Licences: {addon} - checkout opened{' (25% off)' if b.get('discount') else ''}, waiting for the payment")
    waited = 0.0
    while waited < poll_for:
        r = send("/v1/buy/poll", {"state": b.get("state"), "machine_hash": mh})
        if r.get("ok") and r.get("key"):
            log(f"Licences: {addon} - paid, activating")
            res = (activate_fn or activate)(data, addon, r["key"], send=send, log=log)
            return dict(res, bought=True)
        if r.get("error") in ("expired", "failed"):
            return {"ok": False, "error": r["error"], "message": message(r["error"])}
        wait(BUY_POLL_EVERY)
        waited += BUY_POLL_EVERY
    return {"ok": False, "error": "buy_timeout", "message": message("buy_timeout")}


def _download(data: Path, addon: str, download_token: str, fetch, install, log) -> dict:
    pkg = addons.addons_dir(data) / ".downloads" / f"{addon}.tladdon"
    try:
        pkg.parent.mkdir(parents=True, exist_ok=True)
        fetch(download_token, PACKAGE, pkg)
        m = install(pkg, data, log=log)
    except Exception as e:  # noqa: BLE001 - the licence stays; "Download again" retries
        log(f"Licences: {addon} download / install failed ({type(e).__name__}: {e})")
        return {"installed": False, "message": f"Licensed, but the download failed ({e}). Try again later."}
    finally:
        try:
            pkg.unlink()
        except OSError:
            pass
    return {"installed": True, "manifest": m, "message": f"{m.get('name') or addon} {m.get('version', '')} installed - "
                                                           "restart the app to use it."}


def update_package(data: Path, addon: str, send=None, fetch=None, log=lambda m: None) -> bytes | None:
    """0.79.0: the paid addon's current package for a PC licensed for it (the addon catalog says a newer one is out):
    a refresh gives a download token, the package comes from the licence server. None when not licensed here (the
    dev tier's packages come through addon_updates.dev_missing) or the server says no."""
    got = load(data).get(addon)
    if not got or not got.get("token"):
        return None
    r = refresh(data, addon, send or post, log, force=True)
    if not r.get("ok") or not r.get("download_token"):
        log(f"Licences: {addon} - no update download ({r.get('error', '?')})")
        return None
    tmp = addons.addons_dir(data) / ".downloads" / f"{addon}.licensed.tladdon"
    try:
        tmp.parent.mkdir(parents=True, exist_ok=True)
        (fetch or get_file)(r["download_token"], PACKAGE, tmp)
        return tmp.read_bytes()
    finally:
        tmp.unlink(missing_ok=True)


def download_again(data: Path, addon: str, send=post, fetch=get_file, install=addons.install, log=lambda m: None) -> dict:
    """A licensed addon whose files are missing: a refresh gives a new download token."""
    r = refresh(data, addon, send, log, force=True)
    if not r.get("ok"):
        return r
    return dict(_download(data, addon, r.get("download_token", ""), fetch, install, log), ok=True)


def refresh(data: Path, addon: str, send=post, log=lambda m: None, force: bool = False,
            public: bytes | None = None) -> dict:
    """A fresh token for the addon (once a day while online). An answer that ends the licence removes it here."""
    d = load(data)
    got = d.get(addon)
    if not got:
        return {"ok": False, "error": "not_licensed", "message": "Not licensed on this PC."}
    mh = machine_hash()
    r = send("/v1/refresh", {"key": got.get("key"), "addon_id": addon, "machine_hash": mh,
                             "activation_id": got.get("activation_id")})
    got["tried"] = time.time()
    if r.get("ok") and claims(r.get("token", ""), addon, mh, public=public):
        got["token"] = r["token"]
    elif r.get("error") in GONE:
        d.pop(addon, None)
        log(f"Licences: {addon} - {message(r['error'])} The addon is switched off.")
    _save(data, d)
    return r if r.get("ok") else dict(r, message=message(r.get("error", "?")))


def deactivate(data: Path, addon: str, send=post, log=lambda m: None) -> dict:
    """Free this PC's slot (moving to a new PC). The addon stops here even when the Worker cannot be reached."""
    d = load(data)
    got = d.pop(addon, None)
    if not got:
        return {"ok": True}
    r = send("/v1/deactivate", {"key": got.get("key"), "machine_hash": machine_hash(),
                                "activation_id": got.get("activation_id")})
    if not r.get("ok"):
        d[addon] = dict(got, token="")                 # off here; the slot is freed once the Worker answers
        log(f"Licences: {addon} - could not free the slot yet ({r.get('error')}); retried later")
    _save(data, d)
    return {"ok": True, "freed": bool(r.get("ok"))}


def tick(data: Path, send=post, log=lambda m: None, now: float | None = None) -> list:
    """Background (an hour or so apart): refresh the tokens older than a day, retry a slot that was not freed."""
    now = time.time() if now is None else now
    done = []
    for addon, got in list(load(data).items()):
        if now - float(got.get("tried") or 0) < RETRY_AFTER:
            continue
        if not got.get("token"):                     # a deactivation the Worker did not hear yet
            deactivate(data, addon, send, log)
            done.append(addon)
            continue
        c = claims(got["token"], addon, kind="licence", now=now)
        if c is None or now - float(c.get("iat") or 0) > REFRESH_AFTER:
            refresh(data, addon, send, log)
            done.append(addon)
    return done
