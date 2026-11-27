# Addon: Real Economy

<!-- GENERATED:BEGIN (tools/audit/addon_cards.py - do not edit by hand) -->
**Real Economy** - id `economy`, tier `base`, removable

- card: `ins_premium` - INSURANCE PREMIUM (MONTHLY)
- switch: `s.ins_on` - turns 'ins_premium' on/off
- card: `live_charge` - LIVE CHARGING
- switch: `s.live_charging` - turns 'live_charge' on/off
- card: `truck` - CURRENT TRUCK
- card: `prices` - PRICES & RULES
- card: `loyalty` - FUEL LOYALTY CARDS
- switch: `loy.enabled` - turns 'loyalty' on/off
- card: `pump` - Card terminal at the pump
- switch: `s.pump_on` - turns 'pump' on/off
- card: `foot_fuel` - Refuel on foot
- switch: `s.foot_on` - turns 'foot_fuel' on/off
- card: `econ_mod` - ECONOMY MOD (GENERATED FROM YOUR GAME)
- card: `market_day` - MARKET DAY
- switch: `s.market_day` - turns 'market_day' on/off
- card: `market` - LOADS - how many and for how long
- card: `bank` - BANK TRUST
- switch: `s.bank_trust` - turns 'bank' on/off
- file: `actions_economy`
- file: `pump_ui`
- file: `foot_fuel`
- file: `foot_fuel_ui`
- file: `insurance_ui`
- file: `ledger_ui`
- file: `economy`
- file: `economy_mod`
- file: `fuel_prices`
- file: `credit`
- file: `insurance`
- file: `loyalty`
- file: `live_charger`
- file: `used_truck_mod`
- file: `used_truck_catalog`
- file: `used_truck_skins`
- mixin: `actions_economy.EconomyActionsMixin`
- mixin: `pump_ui.PumpMixin`
- mixin: `foot_fuel_ui.FootFuelMixin`
- mixin: `insurance_ui.InsuranceMixin`
- mixin: `ledger_ui.LedgerMixin`
- asset: `cards`
- asset: `sounds/pump`
- asset: `needs/nozzle_*`
- data: `gas_stations.json`
- data: `pumps.json`
- data: `truck_fillers.json`
<!-- GENERATED:END -->

## What it does
Real Economy: insurance premium, live charging, truck, prices, loyalty cards, the pump terminal, the economy mod, market day / market, bank; the ledger.

## Confirmed in game (the maintainer)
- the loyalty card is offered at the pumps (2026-10-27)

## Open bugs
- empty Quick jobs list: the market's no_cargo_prob is global - workaround given, console research pending
- pump / ledger / live charging switches held off by the split; put back on 0.80.0 - NOT confirmed
- economy audit 2026-10-27: loans not tracked, interest likely wrong (economy-overhaul-plan)

## Refuel on foot (2026-11-09, dev, core 0.9.73, not run in game)
foot_fuel.py + foot_fuel_ui.py + core foot_fuel.hpp. (F) at a pump, the hand + nozzle on screen (3 pictures + a rubber colour per chain, light per material, sway), hose limit (Settings, 6 m), (F) held at the filler on the LEFT side only, (F) back at the pump: charged at the game's own price, the points card; no clock moved. Marker switch: rings at the filler and the pumps. The game's Enter on its marker does not appear while this is on (core hook, docs/research/ghidra_refuel_2026-11-09.md), single player only, not for the electric truck, not without the walk; no pump known there: one beside the truck. DEF: not yet. A filling sound: none yet. Data: docs/research/pumps_2026-11-09.

## Decisions
- money writes approved if switchable, editable, realistic (2026-10-21)
- 2026-11-06: quick jobs must have offers; a reputation system for offers and the bank (idea)
(full list: docs/DECISIONS.md)

## Removed (why)
(the refresh adds every item that leaves this addon; replace the placeholder with the real reason)

## Notes
Memory: economy-overhaul-plan, feedback-money-writes.
