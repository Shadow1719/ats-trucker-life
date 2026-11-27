# Addon: Mechanical problems

<!-- GENERATED:BEGIN (tools/audit/addon_cards.py - do not edit by hand) -->
**Mechanical problems** - id `mechanical`, tier `paid`, removable

- card: `pt_findings` - PRE-TRIP FINDINGS
- switch: `s.ptf_on` - turns 'pt_findings' on/off
- card: `spare_tire` - SPARE TIRE
- switch: `s.spare_on` - turns 'spare_tire' on/off
- card: `flat_tyres` - FLAT TYRES
- switch: `s.flat_on` - turns 'flat_tyres' on/off
- card: `grip` - ROAD GRIP · ICE & WIND
- switch: `s.grip_on` - turns 'grip' on/off
- card: `pretrip` - PRE-TRIP INSPECTION
- switch: `duty.pretrip_enabled` - turns 'pretrip' on/off
- card: `maint` - MAINTENANCE
- switch: `maint.enabled` - turns 'maint' on/off
- card: `engine_smoke` - ENGINE SMOKE
- switch: `smoke.on` - turns 'engine_smoke' on/off
- file: `tyre_sync`
- mixin: `actions_mechanical.MechanicalActionsMixin`
- mixin: `inspect_ui.InspectMixin`
- mixin: `flat_ui.FlatMixin`
- mixin: `grip_ui.GripMixin`
- mixin: `maint_ui.MaintMixin`
- mixin: `ptf_ui.PtfMixin`
- mixin: `engine_smoke.EngineSmokeMixin`
- asset: `needs/insp_*`
- asset: `sounds/cab/tyre`
- asset: `forks/tire_wear.zip`
- data: `pretrip_findings.json`
<!-- GENERATED:END -->

## What it does
Mechanical problems (PAID): pre-trip findings + book, spare tyre, random flats, grip, maintenance, engine smoke.

## Confirmed in game (the maintainer)
- the flat on the right wheel, truck and trailer (0.74.25.18/20)

## Open bugs
- engine smoke was in no module after the split: restored 0.80.0 - never run in game

## Decisions
- pre-trip check = what was seen (inspection book)
(full list: docs/DECISIONS.md)

## Removed (why)
(the refresh adds every item that leaves this addon; replace the placeholder with the real reason)
- settings pretrip_mode (quick/walk), s.pretrip_foot (auto/on/off), pretrip_window, pretrip_seconds,
  pretrip_ingame and _ptf_after_pretrip (findings after the quick walk-through) - removed 2026-11-07 with the quick
  pre-trip (the maintainer: "Scoatem pretripul vechi"); on foot (this addon's inspection book) is the only pre-trip.

## LAB (written, not tried in game)
- **Tyre sync with our Tyre wear build** (2026-11-07, his go): tyre_sync.py + flat_ui. Our flat decides when / which
  wheel / tilt / sound / pull / drag; when the core names the wheel -> `blow <unit> <wheel>` to our Tyre wear build
  (its shredded texture); the spare / a service -> `new <unit> <wheel>`. Its own random blowouts, effect and notices
  off in its INI ([blowout] enabled = 0, [effect] enabled = 0, [trucker_life] external = 1; next game start).
  Worn tyres go flat more often: x1 up to 30 % wear, up to x4 at 100 % (flat_factor). Switch `s.tyre_sync` (LAB field
  in the flat tyres card). Nothing is asked of the original plugin (no tl_caps.txt).
- **Grip with tyre wear** (2026-11-07): road_grip WEAR_SLIDE 0.50 - on a wet road (rain or < 4 game h after), hard
  braking or a quick turn at speed can slide (FX steer pulse + react_slip), more with more wear. Switch `s.grip_wear`
  (LAB field in the grip card). Note: the steering FX needs the core's steering axis (no_steering_axis.txt on his PC
  meant no FX before - check first).
- **To leave the LAB:** his in-game test; host our Tyre wear build (C:/ade/forks/tire-wear, 9965d2e) and point
  free_addons' tire_wear entry at it; drop `s.tyre_sync` / `s.grip_wear` from release_scope.LAB_FIELDS.
- Watch: inspect_ui's Tyre wear watcher sees our requested blowouts too (red in the book - same wheel, fine) and the
  "new" as a repair (after_repair on that zone) - check the book after a spare change.
- Tests: test_lab_wash_tyres (TyreSyncModelTests, FlatSyncTests, GripWearTests).

## Notes
0.81.0: thumps' folder fixed (assets/needs is split); pre-trip by prompt, no end screen, up to 10 game min behind getting
in (core WALK skipin); the flat tyre names its wheel.
Memory: flat-tyres-feature, engine-smoke-plan, inspection-book.
