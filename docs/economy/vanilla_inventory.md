# Vanilla economy inventory — ATS 1.60.1.8 (Steam buildid 23967079, updated 2026-09-08)

Source: `extract_vanilla.ps1` → `vanilla_inventory.csv` (56,451 key rows: def.scs, every dlc_*.scs, and the map mods
Coast to Coast 2.23.60.2, Eastern/Western Canada Expansion, More American Cities) and `vehicle_prices.csv`
(price/unlock by category). No file was encrypted. No two archives define the same economy file (0 collisions).
**Unclear** = the meaning is not stated in the file and needs an in-game test.

## def/economy_data.sii — unit `economy.data.storage` (def.scs only; no DLC/mod overrides it)
| Key | Vanilla | Meaning (file comment / evidence) |
|---|---|---|
| revenue_per_km_base | 15 | Base revenue per km. **Evidence it is used:** cargo `unit_reward_per_km` median 2.99 × 15 = 44.9 $/km = 72 $/mi, which matches the community-measured quick job pay (68–91 $/mi). Still confirm with one test job. |
| fixed_revenue | 600 | Fixed $ part of each job's revenue. |
| revenue_coef_per_km | 0.9 | Freight market revenue coefficient. |
| cargo_market_revenue_coef_per_km | 1.0 | Cargo market (own trailer) coefficient. |
| driver_revenue_coef_per_km | 0.67 | "Used during quick job and drivers jobs": quick jobs **and** hired drivers share it. |
| driver_cargo_market_revenue_coef_per_km | 0.77 | Hired drivers on cargo market jobs. |
| delivery_window[0..2] / delivery_window_coef[0..2] | 400/250/90 min; 1.0/1.15/1.4 | Urgency: easy/medium/hard window and revenue multiplier. |
| late_delivery_max_overtime[0..2] | 2880/720/240 | Minutes late before the job fails. |
| cargo_damage_cost / cargo_damage_cost_factor | 5.0 / 0.04 | −$5 and −4% of pay per 1% cargo damage. |
| abandoned_job_fine | 12000 | Cancelling a job. |
| truck_refund | 0.6 | Selling a truck gives 60% of its price. |
| price_small_garage / price_garage_upgrade | 180000 / 100000 | Garage purchase / upgrade. |
| garage_prod_plan_tiny/small/large | 20000/150000/300000 | **Unclear** (garage "production plan" levels). |
| fuel_discount_in_garage | 0.15 | 15% off fuel in your own garage. |
| truck_count_for_online | 3 | Trucks owned before online truck buying. |
| tow_price_base / tow_price_factor / tow_time_base / tow_time_factor / tow_fuel_ratio | 150 / 0.4 per m (crow flies) / 1800 s / 3 / 0.0 | Towing (service). |
| refuel_fuel / refuel_price_base / refuel_price_factor / refuel_time_base | 56.79 L (15 gal) / 150 / 3× fuel / 1800 | Emergency refuel. |
| fuel_cost_per_km | (0.6, 1.0) | Hired drivers' fuel cost range, $/km. |
| driver_maintenance_cost | (0.9, 1.5) | Hired drivers' "maintenance + insurance", $/km. |
| minimal_driver_salary | 350 | "Fixed part of driver's pay". |
| driver_hire_cost | 1500 | Hiring fee. |
| driver_max_cargo_damage, driver_quitwarn_time, driver_quit_time, driver_no_return_job_prob, free_driver_level_cap | 6.0 / 3 d / 5 d / 0.1 / 30 | Hired-driver behaviour. |
| simulation_avg_speed, maximum_driving_time, sleeping_time | 62 km/h / 840 / 600 min | Driver simulation and HOS. |
| no_cargo_prob, cargo_validity_min/max | 0.1 / 180 / 1800 min | Job board. |
| exp_* | see CSV | XP per km and parking bonuses (not money). |
| currency_ratio[] | USD 1, CAD 1.3888, MXN 17.849, EUR 0.8617 | Display conversion only. |

## def/bank_data.sii
`bank.data.storage`: min_after_loan_repay 0; overdraft_duration 5 days; overdraft_warn_day 2; loan_offers = loan1..loan4.
| Loan | amount | interest_rate | duration (weeks) |
|---|---|---|---|
| loan1 | 10,000 | 0.23 | 4 |
| loan2 | 50,000 | 0.20 (comment says 18% — stale) | 6 |
| loan3 | 100,000 | 0.18 (comment 14%) | 8 |
| loan4 | 400,000 | 0.12 (comment 10%) | 10 |
**Unclear:** whether interest_rate is per year or for the whole loan (in-game test). `.insurance` coinsurance_fixed_base 1000, _min 200, _max 10000, _inc 500, _dec 100 = deductible for at-fault damage (rises with accidents, falls without).
`special_event_data.sii`: credit_limit 130,000 (level 0) → 500,000 (level 3); jobs_before_first_loan 2. `initial_save/normal/game.sii`: starting money_account 1500.

## def/police_data.sii
fine_amount_rounding 20; **fine_amounts[0..13]**: crash 900, mandatory break 500, wrong way 250, camera speeding 200, no lights 250, red light 700, speeding 200, avoid weighing 700, illegal trailer 1500, avoid inspection 3000, illegal border 0, hard shoulder 0, damaged vehicle 500, illegal trailer at scale 1500. Probabilities/delays per offence in CSV. Vanilla has no fine_factor_* keys (those are Quper's).

## Other files
- **damage_data.sii** — damage/wear coefficients (truck/trailer_damage_coef 0.0007, wear 2e-6 …). They change how fast things break, not prices. Repair price itself has no key (derived from part prices — **unclear**).
- **used_vehicle_config.sii** — dealer offers: 12–18 trucks, odometer up to 100,000, price factors integrity_wear 3.0 / wear 1.0 / wear_unfixable 2.0, min accessory coef 0.1, range coef 0.2.
- **skill_data.sii** — revenue bonuses per rank: long distance, valuable, fragile, urgent +5…+30%; urgent important_job_revenue_bonus_coef 0.6; ecodriving −10…−25% fuel; ADR/heavy ranks (see CSV).
- **economy_data_xp.sii** — level_xp[0..29] 200…7300, driver_xp_scale 2.0.
- **dlc_oversize: oversize_data.sii** — escort_max_speed 88 km/h only (no money keys).
- **world/trigger_action.sii** — tolls: pay_toll 25, pay_toll1..6 = 2.45 / 7.05 / 8.50 / 3.65 / 9.55 / 11.40, park_toll 20 ($ per gate; which road uses which unit is set in the map, **unclear** per road). weigh 0.6 (**unclear**).
- **country/** — `country_data.<state>` with `fuel_price` ($ per **liter**; refuel_fuel 56.79 = "15 US gallons" confirms liters). No vanilla `petrol_price`.
- **cargo/** — 297 cargoes: `unit_reward_per_km` 0.17–45.3 (median 2.99), mass, volume, fragility, valuable, adr_class, oversize/overweight, body_types[] (trailer bodies that may carry it).
- **company/** — only cargo lists, cities and prefabs (no money keys).
- **ferry/** — 36 `ferry_connection` units: `price` 0–1100 (median 239.5), distance, time (vanilla + map mods).
- **ui/bank.sii** — not present in 1.60 archives.
- **vehicle prices** (`vehicle_prices.csv`, 185 groups): truck engines 37,650–53,490 (median 43,810), cabins 16,600–36,500, chassis ≤36,300, transmissions 8,750–16,470, interiors 15,180–24,540, paint jobs 2,800–33,000 (median 25,000), truck accessories median 190 (max 500,000), owned trailers by type up to 70,000 (box), wheels/tires 145–2,760. A complete truck ≈ $125–145k vs real new $185k.
