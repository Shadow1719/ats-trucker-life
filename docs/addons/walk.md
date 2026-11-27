# Addon: Walking on foot

<!-- GENERATED:BEGIN (tools/audit/addon_cards.py - do not edit by hand) -->
**Walking on foot** - id `walk`, tier `base`, removable

- card: `walk` - Walking on foot
- switch: `s.door_exit_on` - turns 'walk' on/off
- card: `hold` - Truck holds still while you are up
- switch: `s.hold_on` - turns 'hold' on/off
- file: `cab_door`
- file: `motioncab_ui`
- file: `truck_wash`
- file: `wash_ui`
- file: `tyre_sync`
- mixin: `cab_door.CabDoorMixin`
- mixin: `motioncab_ui.MotionCabMixin`
- mixin: `wash_ui.WashMixin`
- ring: `mc_seat`
- ring: `cab_light`
- core: `WALK`
- core: `HOLD`
- core: `CAB`
- asset: `forks/truck_dirt.zip`
- asset: `walk/washer_*`
- data: `truck_washes.json`
<!-- GENERATED:END -->

## What it does
Getting out of the cab and walking on foot (our own walk, MotionCab cabin walk), the hold (game held while on foot / prompts).

## Confirmed in game (the maintainer)
- [F] get out, a 117 m walk, [F] get in (0.74.25.9, his log)
- our legs walk, collision with the truck (2026-10-27, core 0.8.47/48)
- the swaying view on foot fixed (core 0.9.63, confirmed on 0.79.2, 2026-11-06)

## Open bugs
- none recorded

## Decisions
- 2026-10-30: our own walk, no dependency on another walking plugin
- 2026-11-02: on-foot walk without interactions in Base release 1
(full list: docs/DECISIONS.md)

## Removed (why)
(the refresh adds every item that leaves this addon; replace the placeholder with the real reason)

## LAB (written, not tried in game)
- **Cab light in the ring** (2026-11-07, "vreau sa pot aprinde lumina din camion. Tot din radial"): ring item
  `cab_light` (cabin category, parked) -> cab_door.cab_light_toggle -> core CABCTL cabinlight (the game's own toggle,
  core 0.9.59). Pressed by hand = his light: the night auto (_cab_light_auto) never turns it off. Shown only with
  the LAB (radial_ui._radial_actions). Test: companion/test_lab_cab_light.py.
- **Flashlight on foot** (decided: the game's own light, way A only): research in C:/ade/research/flashlight/NOTES.md;
  ring item on foot once the core can add the light.
- **Truck washes** (2026-11-10, the maintainer: "vreau 2 tipuri de spalat"; replaces the 2026-11-07 paid wash at fuel stations):
  truck_wash.py + wash_ui.py, data `truck_washes.json` (98 halls of the game's truck washes one can drive through,
  docs/research/washes_2026-11-10). (1) **The wash bay**: in the cab, parked inside a hall -> "[F] Wash the truck - $X,
  N min": paid (ledger "misc", when Real Economy is here), waiting screen kind `wash`, SKIP, clean to 0. (2) **The pressure
  washer**: on foot, looking at the truck or the trailer within 4 m (core event `wash_aim`, walk_frame.hpp) -> "Hold F:
  pressure wash"; free, no clock skip, every half second a step (`truck|trailer <keep>`) until 15-20 % of its dirt is left
  (`pw_secs` 120 s a unit). Needs our Truck dirt build: tl_caps `wash_request 3` (2 = no trailer-only clean); our build has
  its own F8 wash and Ctrl+F8 menu off (fork 3bf50de, bcd40f3). Switches `s.wash_on` (LAB) + prices / minutes (proposed,
  NOT confirmed) + `s.pw_on`, `s.pw_secs`, `s.pw_floor_min/max`. Tests: test_lab_wash_tyres.
- **The washer in the hands** (2026-11-10, core washer.hpp + washer_math.hpp; the maintainer: "cand speli partea de sus sa treaca pe
  celalalt grip (v2 implicit). v1 sa fie cand incerci sa speli partea de jos ... unul pentru partea medie"): three grips by
  the free camera's pitch - high =  v2, mid =  (asked of GPT; until then high / low split half way), low =
   v1; a change = a re-grip (down 0.16 s, up 0.22 s), hysteresis 0.05 rad; the nozzle's spring, a push back and a
  buzz while F is held; one of a / b / c each time out of the cab; per-material layers (assets/walk/washer_*, made by
  tools/art/make_washer.py; plastic and metal lit alike). App: `WASH pic|on|hold|pitch` (wash_ui._pw_pictures), the light
  via `INSPECT light`. The pitch sign and the lines (0.10 / -0.30 rad) are guesses - the core logs every grip change with
  its pitch. Still to come: the mid set, the sound, the spray (our drawing first, from the nozzle tip in washer_poses.json).
- **To leave the LAB:** (1) his in-game test; (2) host our Truck dirt build on our server (free_addons' truck_dirt entry:
  url + sha256, LICENSE / credits kept); (3) drop the wash keys from release_scope.LAB_FIELDS.

## Notes
Needs (paid) requires this addon. Memory: own-walking-decision, walkaround-plan.
