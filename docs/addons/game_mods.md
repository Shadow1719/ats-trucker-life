# Addon: Game mods

<!-- GENERATED:BEGIN (tools/audit/addon_cards.py - do not edit by hand) -->
**Game mods** - id `game_mods`, tier `base`, removable

- card: `park_mod` - THE GAME'S OWN TRUCK STOPS
- switch: `s.park_mod` - turns 'park_mod' on/off
- card: `traffic_mod` - TRAFFIC MOD
- switch: `s.traffic_mod` - turns 'traffic_mod' on/off
- card: `rstop` - STOP SIGNS
- card: `rain_mod` - RAIN MOD
- card: `seat` - SEAT (AIR-RIDE SEAT LAYER)
- card: `bundle` - OUR MODS
- card: `cargo` - NEW CARGO (300, PILOT)
- switch: `s.cargo_mod` - turns 'cargo' on/off
- file: `actions_gamemods`
- file: `actions_mods`
- file: `cargo_mod`
- file: `light_mod`
- file: `seat_mod`
- file: `stop_mod`
- file: `weather_mod`
- file: `smoke_mod`
- mixin: `actions_gamemods.GamemodsActionsMixin`
- mixin: `actions_mods.ModsActionsMixin`
- asset: `cargo`
- asset: `smoke`
<!-- GENERATED:END -->

## What it does
Generated game mods: parking, traffic, rest stops, rain, seat, the bundle, cargo; engine smoke assets ship here.

## Confirmed in game (the maintainer)
- none recorded yet (fill from his reports; old ones: grep CHANGELOG.md for 'confirmed')

## Open bugs
- none recorded

## Decisions
(none recorded)
(full list: docs/DECISIONS.md)

## Removed (why)
(the refresh adds every item that leaves this addon; replace the placeholder with the real reason)

## Notes
Studying other mods: text/def files only, copy nothing.
Traffic mod (2026-11-10,  runtime curve mode): the car rules are flat (their daytime value all day; the
app's g_traffic owns the hours, see docs/addons/law.md Notes), the truck / town-truck rules hold the research truck
count over the car curve (traffic.truck_profile, from data/traffic_curves.json "trucks"). Every shaped line carries
"(ATS Trucker Life flat)". Built with "normal" while the real curves are on. An installed older build is rebuilt by
the start-up sync (content differs) the next time the app starts with ATS closed (or 5-min retries while it runs).
