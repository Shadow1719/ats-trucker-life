# Addon: Local radio

<!-- GENERATED:BEGIN (tools/audit/addon_cards.py - do not edit by hand) -->
**Local radio** - id `radio`, tier `base`, removable

- card: `radio` - LOCAL RADIO
- switch: `s.radio_on` - turns 'radio' on/off
- card: `radial_x` - Actions menu
- switch: `s.radial_x_on` - turns 'radial_x' on/off
- file: `radio_ui`
- file: `radio_player`
- file: `radio_tuner`
- file: `radio_logo`
- file: `radio_ring`
- file: `radial_ui`
- file: `radial_plan`
- mixin: `radio_ui.RadioMixin`
- mixin: `radial_ui.RadialMixin`
- ring: `radio`
- ring: `radio_next`
- ring: `radio_prev`
- core: `SND`
- core: `RADIAL`
<!-- GENERATED:END -->

## What it does
Local radio stations near the truck (geo-blocked ones skipped), 3D dash source; the radial ring X (in Base the ring holds the radio only). Public channel addon.

## Confirmed in game (the maintainer)
- none recorded yet (fill from his reports; old ones: grep CHANGELOG.md for 'confirmed')

## Open bugs
- none recorded

## Decisions
- 2026-11-02 Base release 1: radial = radio only
(full list: docs/DECISIONS.md)

## Removed (why)
(the refresh adds every item that leaves this addon; replace the placeholder with the real reason)

## Notes
Memory: base-release-1.
