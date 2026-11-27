# Addon: Hours & Logbook

<!-- GENERATED:BEGIN (tools/audit/addon_cards.py - do not edit by hand) -->
**Hours & Logbook** - id `hours`, tier `base`, removable

- card: `parking` - FULL TRUCK STOPS
- switch: `park.enabled` - turns 'parking' on/off
- card: `duty` - DUTY STATUS (OFF / SLEEPER / ON DUTY / YARD / PC / PRE-TRIP)
- switch: `duty.enabled` - turns 'duty' on/off
- card: `cal_log` - CALENDAR · DAY LOG
- switch: `s.cal_log_on` - turns 'cal_log' on/off
- card: `waits` - WAITING AT THE DOCK
- switch: `s.waits_on` - turns 'waits' on/off
- card: `long_stop` - TRUCK STOPS
- switch: `s.long_stop` - turns 'long_stop' on/off
- file: `actions_hours`
- file: `duty_ui`
- file: `duty`
- file: `waits_ui`
- file: `sleep_menu`
- mixin: `actions_hours.HoursActionsMixin`
- mixin: `duty_ui.DutyMixin`
- mixin: `waits_ui.WaitsMixin`
- ring: `pretrip`
- ring: `noloads`
- data: `parking_texts.csv`
<!-- GENERATED:END -->

## What it does
Hours & Logbook: hours of service / duty, parking, the calendar day log, dock waits (loading / unloading time skips with the waiting screen), long stops.

## Confirmed in game (the maintainer)
- none recorded yet (fill from his reports; old ones: grep CHANGELOG.md for 'confirmed')

## Open bugs
- time skip on the highway with the trailer loaded / Portland = port: fixed 0.79.1 (whole words) + 0.80.0 (LOAD only when the game loads the cargo) - NOT confirmed
- dock appointments (early / late + fee): not built

## Decisions
- 2026-11-06: dock waits ONLY on load / unload
- every time skip: waiting screen with animated icon + why + clock ("ca la somn")
- late = rebook + a fee ("clar si o taxa"); early = wait or leave and come back
(full list: docs/DECISIONS.md)

## Removed (why)
(the refresh adds every item that leaves this addon; replace the placeholder with the real reason)
- the quick pre-trip (timed 20 s walk-through, v5 window, step notes, duty.STEPS, pretrip_state) - removed
  2026-11-07, the maintainer: "Scoatem pretripul vechi. Ala e dinozaur de dinainte sa avem picioarele noastre". Without
  the Mechanical addon there is NO pre-trip ("Nu face pretrip si gata. Daca dam alternativa la tot, paid addons nu
  vor mai fi cumparate niciodata"): the key only walks you out / back in; _pretrip_start says duty_pretrip_mech.

## Notes
Waiting screen = core SKIPFX (0.9.64). Memory: time-skip-screen-plan, time-skip-ideas.
LAB (dev 2026-11-07, not built): his pictures behind it (core 0.9.67 SKIPBG, assets/wait_screens 1080p; 2k / 4k when
he upscales; the size by the game's height). The spare tyre = wait_tyre. Lines unchanged without the LAB.
