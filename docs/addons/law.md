# Addon: Law & Road

<!-- GENERATED:BEGIN (tools/audit/addon_cards.py - do not edit by hand) -->
**Law & Road** - id `law`, tier `paid`, removable

- card: `knock` - A KNOCK ON THE WINDOW
- switch: `s.knock_on` - turns 'knock' on/off
- card: `overweight` - HEAVY LOADS (US WEIGHT LIMITS)
- switch: `ow.enabled` - turns 'overweight' on/off
- card: `traffic` - TRAFFIC
- switch: `s.traffic_enabled` - turns 'traffic' on/off
- card: `inspections` - HOURS-OF-SERVICE CHECKS
- switch: `s.inspections` - turns 'inspections' on/off
- card: `lights` - LONGER TRAFFIC LIGHTS
- switch: `s.lights_mod` - turns 'lights' on/off
- card: `scenes` - POLICE, DOT AND GATE SCENES
- switch: `s.scenes_on` - turns 'scenes' on/off
- mixin: `actions_law.LawActionsMixin`
- mixin: `scenes_ui.ScenesMixin`
- mixin: `knock_ui.KnockMixin`
- ring: `weigh`
- asset: `needs/act_police*`
- asset: `sounds/cab/knock`
- data: `knockers`
<!-- GENERATED:END -->

## What it does
Law & Road (PAID): police knock / pull-over scenes, overweight, traffic law, inspections / weigh stations, lights.

## Confirmed in game (the maintainer)
- none recorded yet (fill from his reports; old ones: grep CHANGELOG.md for 'confirmed')

## Open bugs
- police without lights / pull-over: scenes were held off by the split; restored 0.80.0 - NOT confirmed
- 2026-11-07: "You got weighed. All good." twice passing a scale at 60 mph - needs his log
- 2026-11-10 traffic vs  (his "traffic correct per the research"): trucks were 2-2.5x busier at night,
  the "real" preset's strong made nights ~2.7x too quiet (audit T05), the 0.1 / 30 s ramp lagged after sleeps.
  Fixed on dev (runtime curve mode, see Notes) - built + tests pass, NOT run in game

## Decisions
- weigh frequency: Real 10 %, Easy 5 %, Relaxed 2 % (-10-14)
(full list: docs/DECISIONS.md)

## Removed (why)
(the refresh adds every item that leaves this addon; replace the placeholder with the real reason)

## Notes
- Traffic (2026-11-10,  "runtime curve mode"): one owner of the hours = the app. With our traffic mod
  (Game mods) the car rules are FLAT; g_traffic = the real FHWA hourly index x day factor x weather (~0.22 at night,
  ~1.73 at the 16:00 peak, clamp 0.1-4). The truck rules hold research truck count / car index per segment
  (traffic.truck_profile; road 2.26 / 1.15 / 0.84 / 0.88 / 1.46 at 0 / 5 / 9 / 18 / 22 h, town 2.90 / 0.96 / 0.88 /
  0.86 / 1.50), so trucks x g_traffic = the research truck curve (0.53-0.58 at night, ~1.3 by day; only their share
  rises at night). The app reads the bundle: "(ATS Trucker Life flat)" = flat, "(ATS Trucker Life)" = an older
  stepped build (its steps divided out until rebuilt), none = the game's shape. A game-clock jump > 30 min (sleep,
  skip, load) sends the new value at once. "How strong" only scales the old schedule (traffic_real off).
  Not modelled: the weekend truck drop (research 0.65 / 0.5), ice (our weather model never reports ice).
  g_lod_factor_traffic in the player's config is his own setting, not ours.
