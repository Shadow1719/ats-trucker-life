"""0.69: the bank's trust, from what you really earn (the player: "it should count the profit you make - a $1,000 load
with three fines paid leaves you in the red, the bank sees that").

From the Ledger of the profile: deliveries (job_pay), what came in and what went out in the last 30 / 60 in-game days
(fuel, fines, repairs, food ... everything the ledger knows), fines since your last 10 loads, crashes on the record.
The tier decides the credit limit the economy mod writes into the game (def/special_event_data.sii), together with
your player level (the lower of the two wins). The rules are a bank's policy - fixed, editable, nothing random.
Tier names / limits:  (estimates); the thresholds are gameplay values.
"""
from __future__ import annotations

from datetime import date, timedelta

from .ledger import signed

NAMES = ("none", "starter", "established", "proven", "strong")
# per tier above "none": deliveries, net profit in the window (dollars), window (days), max fines in the last 10 loads
RULES = {"jobs1": 20, "profit1": 1, "days1": 30, "fines1": 5,
         "jobs2": 35, "profit2": 15000, "days2": 30, "fines2": 2,
         "jobs3": 120, "profit3": 50000, "days3": 60, "fines3": 1,
         "jobs4": 250, "profit4": 120000, "days4": 60, "fines4": 0}


def rules(cfg: dict | None) -> dict:
    out = dict(RULES)
    for k, v in (cfg or {}).items():
        if k in out:
            try:
                out[k] = int(float(v))
            except (TypeError, ValueError):
                pass
    return out


DSCR_MIN = 1.25          #  3.3: a lender wants the cash a month leaves to cover the month's loan payments 1.25x


def loan_payment_30d(loans: list[dict]) -> int | None:
    """Cents the loans in the save cost per 30 days (principal + interest), None when a loan's numbers are not there.
    A save loan holds original_amount ($), duration (weeks), amount (what is left, $) and interest_rate (a year)."""
    total = 0.0
    for ln in loans or []:
        orig, weeks, left, rate = (ln.get("original_amount"), ln.get("duration"), ln.get("amount"),
                                   ln.get("interest_rate"))
        if not all(isinstance(v, (int, float)) for v in (orig, weeks, left, rate)) or weeks <= 0:
            return None
        total += (orig / weeks + left * rate / 52) * 30 / 7
    return int(round(total * 100))


def assess(ledger, today: date | None, cfg: dict | None = None, bank_state: dict | None = None) -> dict:
    """{tier 0-4, name, jobs, net{30,60} (cents), fines_recent, crashes60, missing: what the next tier still needs}.
    bank_state (0.74.23.41, an audit): {"overdraft": bool, "loan_units": [...]} from the newest save - in the red
    = no new credit; with loans the month's payments must be covered (DSCR); loans whose numbers are unknown cap the
    tier at Established (never a guess in your favour)."""
    r = rules(cfg)
    entries = list(getattr(ledger, "entries", []) or [])
    jobs = sorted((e for e in entries if e.cat == "job_pay"), key=lambda e: (e.day or "", e.game_time or 0))
    n_jobs = len(jobs)
    net = {}
    for days in (30, 60):
        if today is None:
            net[days] = 0
            continue
        start = (today - timedelta(days=days)).isoformat()
        win = [e for e in entries if e.day and e.day >= start]
        net[days] = sum(signed(e) for e in win)            # 0.74.23.41 X01: savings are not cash
    since = jobs[-10].day if len(jobs) >= 10 else None
    fines = [e for e in entries if e.cat == "fines" and (since is None or (e.day or "") >= since)]
    crashes = 0
    if today is not None:
        start = (today - timedelta(days=60)).isoformat()
        crashes = sum(1 for ev in getattr(ledger, "record", []) or [] if ev.kind == "CRASH" and (ev.day or "") >= start)
    tier, missing = 0, []
    for k in range(1, 5):
        need = []
        if n_jobs < r[f"jobs{k}"]:
            need.append(("jobs", r[f"jobs{k}"] - n_jobs))
        if net[60 if r[f"days{k}"] > 30 else 30] < r[f"profit{k}"] * 100:
            need.append(("profit", r[f"profit{k}"], r[f"days{k}"]))
        if len(fines) > r[f"fines{k}"]:
            need.append(("fines", len(fines), r[f"fines{k}"]))
        if k == 4 and crashes:
            need.append(("crash", crashes))
        if need:
            missing = need
            break
        tier = k
    bs = bank_state or {}
    loans = bs.get("loan_units") or []
    pay = loan_payment_30d(loans) if loans else 0
    if bs.get("overdraft"):
        tier, missing = 0, [("overdraft",)]
    elif loans and pay is None and tier > 2:
        tier, missing = 2, [("debt_unknown",)]
    elif loans and pay and net[30] < DSCR_MIN * pay and tier > 1:
        tier, missing = 1, [("dscr", round(net[30] / pay, 2), DSCR_MIN)]
    return {"tier": tier, "name": NAMES[tier], "jobs": n_jobs, "net30": net[30], "net60": net[60],
            "fines_recent": len(fines), "crashes60": crashes, "missing": missing, "loan_payment_30d": pay,
            "overdraft": bool(bs.get("overdraft"))}


def limit_for(tier: int, bank: dict) -> int:
    """The credit the bank allows at this tier (0 = no loan yet)."""
    return 0 if tier <= 0 else int(bank.get(f"limit{min(4, tier)}", 0))


def text(a: dict, t) -> str:
    """One line for Settings: the tier, the numbers it stands on, what the next one needs."""
    usd = lambda c: f"${c / 100:,.0f}"                          # noqa: E731
    s = t("credit_now", n=t("credit_" + a["name"]), j=a["jobs"], p30=usd(a["net30"]), p60=usd(a["net60"]), f=a["fines_recent"])
    parts = []
    for m in a["missing"]:
        if m[0] == "jobs":
            parts.append(t("credit_need_jobs", n=m[1]))
        elif m[0] == "profit":
            parts.append(t("credit_need_profit", v=f"${m[1]:,}", d=m[2]))
        elif m[0] == "fines":
            parts.append(t("credit_need_fines", n=m[1], m=m[2]))
        elif m[0] == "crash":
            parts.append(t("credit_need_crash"))
        elif m[0] == "overdraft":
            parts.append(t("credit_need_overdraft"))
        elif m[0] == "dscr":
            parts.append(t("credit_need_dscr", r=m[1], m=m[2]))
        elif m[0] == "debt_unknown":
            parts.append(t("credit_need_debt"))
    return s + ("  " + t("credit_next", w="; ".join(parts)) if parts else "")
