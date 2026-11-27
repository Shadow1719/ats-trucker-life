# Addon: Sleep anywhere

<!-- GENERATED:BEGIN (tools/audit/addon_cards.py - do not edit by hand) -->
**Sleep anywhere** - id `sleep`, tier `base`, removable

- card: `sleep` - SLEEP
- switch: `duty.sleep_enabled` - turns 'sleep' on/off
- requires: `hours`
- file: `actions_sleep`
- mixin: `actions_sleep.SleepActionsMixin`
- ring: `sleep`
<!-- GENERATED:END -->

## What it does
Sleep anywhere (the core's sleep dial). The bunk camera went with the old cab camera (2026-11-10).

## Confirmed in game (the maintainer)
- none recorded yet (fill from his reports; old ones: grep CHANGELOG.md for 'confirmed')

## Open bugs
- crash after a sleep: fixed core 0.9.60 (0.78.1) - NOT confirmed
- sleep variants (day cab / hotel / big cab): asked 2026-11-06, open

## Decisions
(none recorded)
(full list: docs/DECISIONS.md)

## Removed (why)
- card `bunk` left this addon 2026-11-10: removed with our old cab camera (the maintainer 2026-11-10: "camera veche din cabina - renuntam complet"); the bunk slide lived inside that camera and never ran while MotionCab is loaded (MotionCab is the cab camera)
- switch `s.cam_bunk` left this addon 2026-11-10: removed with our old cab camera (the maintainer 2026-11-10: "camera veche din cabina - renuntam complet"); the bunk slide lived inside that camera and never ran while MotionCab is loaded (MotionCab is the cab camera)

## Notes
Requires Hours. Memory: sleep-crash-spf.
