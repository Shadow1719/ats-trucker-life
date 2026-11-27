# Mapping proposal — vanilla key → Real Life / Relaxed (ATS 1.60.1.8)

## Decisions taken (2026-10-06, by Claude at the user's request; change any of them later)
1. `driver_revenue_coef_per_km` (quick job + hired drivers) = **0.45** in both presets: quick jobs pay ≈ $1.10/mi on dry van
   (between company-driver pay and owner-operator rates; the company covers fuel/repairs), and hired drivers keep a thin real-world
   margin (≈ $1.10/mi gross vs ≈ $0.95/mi costs). No app-side compensation.
2. `minimal_driver_salary` stays 350 until the calibration test shows its unit.
3. Loans: amounts and durations stay vanilla; interest_rate = the realistic annual values in §4 (re-check after the test).
4. Vehicle/paint/trailer prices: **not changed in v1** (avoids conflicts with truck mods); later an optional module, default off.
5. One calibration session before the generator (marker mod: revenue_per_km_base, multi-unit cargo, loan interest, salary, load time).
Tanker 2.85 / heavy haul 4.25 / car hauler 3.10 $/mi (Real Life) accepted as D-grade starting points.

Rules: only existing vanilla keys/units, same file paths; Relaxed = handoff §7 (revenue ×1.10, fuel ×0.90,
repair/maintenance ×0.80, insurance ×0.80, fines ×0.60). km = full-scale km (the game reports full-scale distances).
Grades as in the handoff (A/B/C/D). "TEST" = must be confirmed with one in-game job before generating.

## 1. Job revenue (the big one: vanilla ≈ 30–40× real)
Evidence: cargo `unit_reward_per_km` (median 2.99) × `revenue_per_km_base` 15 ≈ 44.9 $/km ≈ 72 $/mi = community quick-job pay,
so `revenue_per_km_base` **is** most likely used (TEST). Pay per job ≈ fixed_revenue + unit_reward_per_km × 15 × km × market coef × urgency/skill bonuses.

**Proposal:** keep `revenue_per_km_base` 15 and the market coefs' ratios; set every cargo's `unit_reward_per_km` from the
body-type target below: `unit_reward = target_$per_mi / 1.609344 / 15 / 0.9` (0.9 = freight market coef), so freight market pays the target.
Per-cargo files let each body type have its own rate (a single global key cannot). TEST: multi-unit cargo may multiply by units.

| Body type (cargo body_types[]) | Real Life $/mi | Relaxed $/mi | unit_reward RL | Grade / source |
|---|---|---|---|---|
| Dry van, curtain, container | 2.19 | 2.41 | 0.1008 | A, DAT Aug 2026 |
| Reefer | 2.61 | 2.87 | 0.1201 | A, DAT |
| Flatbed, dropdeck, logging | 2.70 | 2.97 | 0.1243 | A, DAT (logging D proxy) |
| Livestock, dump, bulk/hopper | 2.16 | 2.38 | 0.0994 | D |
| **Tanker (fuel, chem, food, gas)** | **2.85** | **3.14** | 0.1312 | D — tank O/O net is the highest segment (ATBS $123k vs dry van); proposed ≈ +30% over dry van |
| **Lowboy / heavy haul (oversize/overweight)** | **4.25** | **4.68** | 0.1956 | D — specialised heavy haul ≈ 1.5–2× flatbed; permits/escorts are paid by the shipper in reality |
| **Car hauler** | **3.10** | **3.41** | 0.1427 | D — ≈ +40% over dry van (multi-unit, low volume, damage risk) |
| ADR (adr_class set) | +0.05/mi on top | +0.07 | — | handoff §6 |

| Key | Vanilla | Real Life | Relaxed | Note |
|---|---|---|---|---|
| fixed_revenue | 600 | 75 | 85 | D — stop/handling pay, not a lump |
| revenue_coef_per_km (freight market) | 0.9 | 0.9 | 0.9 | ratio kept; rate lives in cargo files |
| cargo_market_revenue_coef_per_km | 1.0 | 1.12 | 1.12 | own trailer earns more (≈ own-authority premium is app-side; trailer premium ~+12%, D) |
| driver_revenue_coef_per_km (quick job **and** hired drivers) | 0.67 | 0.45 | 0.45 | Decision 1 — one key for two things |
| driver_cargo_market_revenue_coef_per_km | 0.77 | 0.77 | 0.77 | hired drivers on own trailers |
| delivery_window_coef[1..2] | 1.15 / 1.4 | 1.15 / 1.4 | same | expedited premium is realistic, keep |
| cargo_damage_cost / _factor | 5.0 / 0.04 | 5.0 / 0.04 | 3.0 / 0.024 | claims are app-side insurance; keep |
| abandoned_job_fine | 12000 | 750 | 450 | D — cancellation/TONU-type penalty |

## 2. Fuel
| Key | Vanilla | Real Life | Relaxed |
|---|---|---|---|
| country_data.fuel_price ($/L) — 20 vanilla + 40 map-mod states/provinces | 0.82–1.99 | live EIA/NRCan (handoff §5), USD/gal ÷ 3.785411784 | ×0.90 |
| fuel_discount_in_garage | 0.15 | 0.07 (on-site bulk ≈ $0.30–0.50/gal, D) | 0.10 |
| refuel_price_base / refuel_price_factor | 150 / 3 | 175 / 1.5 (mobile fuel delivery: call-out fee + ~1.5× pump, C/D) | 140 / 1.5 |
| tow_price_base / tow_price_factor ($/m crow-flies) | 150 / 0.4 | 500 / 0.124 (heavy tow ≈ $500 hook-up + $10/real mi; map 1:20 → $10/1609 m × 20) | 400 / 0.10 |
Vanilla has no `petrol_price` (it only exists in Quper's files) → do not add it.

## 3. Hired drivers (vanilla keys only; the app Fleet layer must not charge these again)
| Key | Vanilla | Real Life | Relaxed | Source |
|---|---|---|---|---|
| fuel_cost_per_km | (0.6, 1.0) | (0.27, 0.33) | (0.24, 0.30) | ATRI fuel 0.482 $/mi = 0.30 $/km ±10%; static (not live) |
| driver_maintenance_cost (maint + insurance) | (0.9, 1.5) | (0.21, 0.25) | (0.17, 0.20) | ATRI R&M 0.215 + tires 0.050 + insurance 0.106 = 0.371 $/mi |
| minimal_driver_salary | 350 | **Decision 2** | — | unit unclear (per day? per job?) — TEST |
| driver_hire_cost | 1500 | 1500 | 1200 | recruiting cost per hire is ~$5–10k in reality (D); kept |

## 4. Bank (Decision 3)
| Key | Vanilla | Real Life | Relaxed |
|---|---|---|---|
| loan1..4 amount | 10k/50k/100k/400k | keep | keep |
| loan1..4 interest_rate | 0.23/0.20/0.18/0.12 | 0.105/0.095/0.084/0.0599 annual (Prime 7.00% + spread; 5.99% new-truck example, 8.4% used) | 0.09/0.08/0.07/0.05 |
| loan1..4 duration (weeks) | 4/6/8/10 | ? | ? |
Real loans run 36–60 months; in-game weeks pass in ~8 real hours of driving. TEST whether interest_rate is annual or per loan before choosing.
`.insurance coinsurance_fixed_*` (deductible 200–10,000, base 1000): realistic already (B: typical $1,000–2,500) → keep.
`credit_limit[]` 130k/500k, starting money 1500 (initial_save) → keep (gameplay pacing, no anchor).

## 5. Fines (police_data fine_amounts[], D — US state fines vary widely)
| Offence | Vanilla | Real Life | Relaxed |
|---|---|---|---|
| crash | 900 | 1000 | 600 |
| mandatory break (HOS) | 500 | 1000 | 600 |
| wrong way | 250 | 400 | 240 |
| speeding (camera) / speeding | 200 / 200 | 150 / 250 | 90 / 150 |
| no lights at night | 250 | 150 | 90 |
| red light | 700 | 250 | 150 |
| avoid weighing | 700 | 1000 | 600 |
| illegal trailer / at scale (overweight) | 1500 / 1500 | 1500 / 2000 | 900 / 1200 |
| avoid inspection | 3000 | 2500 | 1500 |
| damaged vehicle | 500 | 500 | 300 |
Probabilities and delays stay vanilla (not money).

## 6. Vehicles, garages, used trucks (Decision 4)
- Complete vanilla truck ≈ $125–145k (engine median 43.8k + cabin 27.6k + chassis 26.2k + interior 20.5k + transmission 11.1k) vs real new $185k (B) → ×1.35 on cabin/chassis/engine/transmission/interior `price` (≈ 900 units across trucks). Paint jobs median $25,000 vs real $3–10k (D) → ×0.25. Trailers: box ≤ $70k ≈ real ($50–90k), keep.
- Risk: thousands of override files; collide with truck mods that ship the same files (ZeeMods engines) → generated per loaded mod set, lowest priority.
- `price_small_garage` 180k / `price_garage_upgrade` 100k / `garage_prod_plan_*`: **no realistic anchor** → keep vanilla.
- `truck_refund` 0.6 and used_vehicle_config price factors: keep (realistic resale band).

## 7. Tolls, ferries
- `trigger_action.sii` pay_toll 25 / pay_toll1..6 2.45–11.40 / park_toll 20: per-gate $, the road→unit mapping is in the map. Real 5-axle tolls ≈ 3–5× car toll; **no per-road anchor** → keep vanilla (Real Life) / ×0.6 (Relaxed). Exact toll paid comes from the gameplay event.
- `ferry_connection.price` (36 connections, 0–1100): TX/LA state ferries found in the files (Bolivar, Cameron, Holly Beach, Cote Blanche, Fourchon) are free in reality → 0; Canadian ferries per operator commercial tariffs (research item, C). Relaxed ×0.80.

## 8. Keep vanilla (no money meaning or no anchor)
damage_data (break rates), skill_data revenue +5…30% per rank, economy_data_xp, oversize_data, used_vehicle timing, delivery windows, simulation/HOS values (1.60 adds its own HOS), currency ratios.

## 9. App-side only (no vanilla key)
Personal costs (food, shower, laundry, parking, motel, phone…), insurance (liability, physical damage, cargo, occupational), maintenance reserve ≈ $0.15/mi, HVUT/UCR/IRP/IFTA, load board/dispatch/factoring, taxes, detention/layover (dropped), per-station/brand fuel price (no mechanism in vanilla: fuel is only `country_data.fuel_price`).

## Calibration results (2026-10-06, marker mod, ATS 1.60.1.8, only that mod active)
- `revenue_per_km_base` 15 → 1: **no effect** on newly generated quick-job offers (after 24 h sleep) → the key is ignored.
- Pay is linear in cargo `unit_reward_per_km` × units: Mobile Crusher (1 unit, 45.325) 82.9 $/km = ×1.83; Log Harvester (1, 30) 51.3 $/km = ×1.71;
  Yard Truck (2 units × 15) 60.9 $/km = ×2.03 (urgency/skills/fixed part explain the spread). → Revenue is set per cargo (§1 method), scale ≈ ÷40.
- Bank: `interest_rate` is **per year** (UI "Interest rate (p.a.)"), `duration` in game weeks, paid daily (amortised):
  10k @ 1.0 / 28 d → $375/day (calc 372); 50k @ 0.20 / 42 d → $1,207/day (calc 1,205).
- Mod manifest: category "economy" is not valid in 1.60 (game log warning) → use a valid category in the generator.
- Still to check: freight/cargo market coefs, hired-driver salary unit (needs XP / a hired driver).
