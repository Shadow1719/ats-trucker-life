# Economy overhaul — audit and plan (2026-10-27)

the maintainer: "overhaul our economy module - I don't think it is implemented correctly and completely; the bank and the
loans were never finished." This is the audit (what exists, what is wrong, what is missing) and the plan. Nothing is
built until he picks.

## What exists

| Part | Where | What it does | State |
|---|---|---|---|
| Economy mod | `economy_mod.py` → zz_trucker_life.scs | Rewrites vanilla keys: cargo pay per body type (DAT Jan 2026), job keys, load market (fill %, offer life, market day), fuel (EIA weekly by PADD), hired-driver fuel / maintenance, loan offers, credit tiers, fines, ferries, weigh %, wear, unlocks | Works. Rebuilt with ATS closed. |
| Bank trust | `credit.py` + `settings_store.credit_assess / _bank_trust_tick` | Tier 0–4 from the Ledger (jobs, net 30/60 days, fines, crashes). It caps the game's credit limit (special_event_data) at the tier's limit and rebuilds the mod when the tier changes (ATS closed). | Half done (see below) |
| Ledger | `ledger.py`, `ledger_ui.py` | Per-profile money book from game events (pay, tolls, ferries, fines, cancellations, refuels) + the app's own charges | Misses many game expenses |
| Living expenses | `expense_engine.py`, rules, `economy.py` | Food, hotel / motel, shower, misc, commodities; a price-profile % (vanilla / GDC / custom) | Works; the GDC profile is obsolete (we decided: no GDC) |
| Loyalty, pump | `loyalty.py`, pump | Fuel cards, points, tiers | Works |
| Money writes | probe CHARGE / CREDIT (BANKRANGE) | Live changes to the player's bank, switchable | Works |

## What is wrong or missing

### Bank and loans (the part the maintainer meant)
1. **The app knows nothing about the loans you took.** No loan list, no balance, no installments, no interest paid,
   no payoff date. The game takes the installments silently. They are not in the Ledger, so "net profit" (and the
   bank's own trust) ignores debt service.
2. ~~The loan terms are probably wrong (interest as a total)~~ - **corrected by :** ATS's `interest_rate`
   is ANNUAL (observed installments reject the "23 % in total" reading), so our APRs were fine. The real problem was
   the very short terms ($150k over 26 weeks = ~$840 / game day). 0.74.13: real-length terms (26 / 52 / 156 / 260
   weeks at 18 / 14 / 12 / 9 %, Relaxed 16 / 12 / 10 / 7 %), an optional "compressed" switch (the old 8-26 weeks),
   Relaxed: looser ceilings ($35k-450k) and 10 overdraft days. The exact installment formula / payoff / timer are
   still in-game tests T1-T3.
3. **Trust only goes up and down with the tier, never with your debt.** A player with $300k of loans and a weak month
   keeps the same tier. Overdraft (the game's `overdraft_warn_count`), missed payments and debt-to-income are not
   looked at.
4. **The limit changes only at the next game start** (the mod is read once), and the player is not told
   ("your bank raised your limit to $75k - it applies the next time you start ATS").
5. **Insurance is untouched.** The game has a real deductible system (`insurance_data`: coinsurance fixed $ and %, which
   grow with your accidents). It is perfect for realism, but we leave it at vanilla and the Ledger never sees what
   you pay in accidents.
6. **Overdraft untouched:** 5 days, a warning from day 3, then the game sells your stuff. Fine as it is, but not shown
   in the app.

### Ledger completeness
7. **Expenses that never reach the Ledger:**
   - repairs at a service, truck / trailer / garage purchases and upgrades, paint and parts;
   - driver hiring and wages, the fleet's own revenue and costs;
   - loan installments, insurance deductibles.
   (Only events the SDK reports are booked.) So the Ledger's "net" is too optimistic, and so is the bank trust built on it.
   - Fix: the probe already finds the bank's money in memory (BANKRANGE, used by CHARGE). Reading it every few seconds
     and booking every change no event explains as "Other (game)" closes the books. Each known pattern (a repair
     right after a service stop, a loan day, a purchase in a dealer) gets its own category.

### Other
8. The economy profile still speaks of GDC (auto-detect, %) - we decided no GDC; simplify to one "price level" %.
9. The economy mod's own manifest says `compatible_versions "1.60.*"` (the bundle has its own manifest, so the game
   does not see it; tidy it anyway).
10. Cargo pay: van / reefer / flatbed are sourced (DAT Jan 2026); bulk / tanker / heavy / car are "unverified, kept".
11. No price changes over time except fuel (weekly EIA): rates and repairs are static.

## Plan (phases, each switchable, tests first)

**E1 — Bank and loans, finished (the core of the request)**
- Read the loans from the save, like Fleet does: amount, rate, duration, time left, installment. A **Bank** page in
  the app and on the phone shows each loan with:
  - its balance, the next installment and the payoff date;
  - the total interest;
  - the overdraft state and the countdown of days.
- **Installments and interest go into the Ledger** (category "Loan"), so net profit and the trust are true.
- Fix the loan terms: verify the game's formula, then calibrate the four offers to real small-business equipment and
  working-capital loans (rate, term, size by tier). The values come from research.
- **Trust 2.0:** add debt-to-income, missed payments / overdraft and recent profit trend. Tell the player when the
  limit changes and when it applies (the next start).

**E2 — Closed books**
- The probe reads the bank balance live; every unexplained change becomes a Ledger entry, with known patterns
  classified: repair, purchase, wages, loan, insurance, "other (game)".
- The Wallet / Calendar show real net, not only what events report.

**E3 — Insurance** (0.74.13: the deductible part is an opt-in module "insurance", : $2,500 / $1,000, ratio 0 -
needs test T8; the monthly premium formula is in  section 5, waiting for the maintainer's yes / no)
- Tune `insurance_data` to real deductibles for an owner-operator (physical damage deductible, rising with claims).
  An accident shows on the phone with what it cost you.
- Optional: a monthly premium (CHARGE) by truck value and record, as real owner-operators pay. Research in .

**E4 — Clean-up**
- Drop GDC; one "price level" %.
- Source the remaining cargo classes.
- Tidy the economy manifest.
- Optional: rates drift weekly like fuel (a small index, real when a source exists).

## Questions for the maintainer
1. Order: E1 → E2 → E3 → E4 as above, or E2 first (closed books make the bank trust right from day one)?
2. Insurance premium (E3, monthly CHARGE): yes, or keep only the game's deductibles, made realistic?
3. Loans: real-world terms (months, low APR, i.e. cheap but long), or "game" terms (short, expensive, like vanilla)
   made fair? Real terms = loans last a long time in game days.
