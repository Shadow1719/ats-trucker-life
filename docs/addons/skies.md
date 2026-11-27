# Addon: Skies & tornadoes

<!-- GENERATED:BEGIN (tools/audit/addon_cards.py - do not edit by hand) -->
**Skies & tornadoes** - id `skies`, tier `base`, removable

- card: `skies` - STORM AND TORNADO SKIES
- switch: `s.sky_on` - turns 'skies' on/off
- requires: `weather`
- file: `sky_ui`
- file: `sky_mod`
- mixin: `sky_ui.SkiesMixin`
<!-- GENERATED:END -->

## What it does
Skies & tornadoes: storm skies (4k pairs data pack, 16K optional), tornado skies.

## Confirmed in game (the maintainer)
- storm / tornado skies work in game (memory storm-tornado-skies)

## Open bugs
- s.sky_on was held off by the split; put back on in 0.80.0 - NOT confirmed
- 2026-11-10 sky "jumps" in nice weather ("verifica si vremea. inca mai are jump-uri"): his log had 255 "(the game
  again)" corrections - the game picks nice skies 10-29 itself (a weather mod with ~30 nice variations; vanilla too:
  13 nice vs 10 bad, so 10-12) and the app took every index in our range for our storm sky. Fixed on a branch, NOT
  confirmed in game: an index in our range is corrected in nice weather only when WE sent a storm sky (held), or after
  an app restart when no nice profile has it (>= the most nice variations; unknown count = left to the game); in rain
  any index of ours is still given back (the game never picks one there, a nice index carried into the rain shows our
  picture). One SKY fade per game variation (readback dedupe, no more re-send every ~46 s). Core: SKY fade sets the
  global transition duration only when it really starts a weather transition; the weather hold sets its own
  (wx_transition_min) once when it starts; after the last step of a sleep / time skip the game's next variation is
  committed under the black screen. Tests: companion/test_sky_ui.py.
- SKY fade (core) still switches to nice weather whenever the next weather is bad (its 0.7.7 fade-test design): the
  give-back in rain and a storm sky's arrival with "gradual" off start a nice transition that the weather hold turns
  back the next frame. Found 2026-11-10, not changed (needs his decision / an in-game look).

## Decisions
(none recorded)
(full list: docs/DECISIONS.md)

## Removed (why)
(the refresh adds every item that leaves this addon; replace the placeholder with the real reason)

## Notes
Every Base release carries the sky_pairs data pack until a pack channel exists.
Climates (checked 2026-11-10 on a source checkout's 1.62 def.scs): hot, arid, arid_hot and desert are `copy: default` with
only their own `weights` (23 = 13 nice + 10 bad) - they draw def/climate/default/{nice,bad}.sii, so our skies exist
there. The other folders (albedo, black, grayscale, integrity, reference, underground) are debug / tunnel climates with
1 variation; the core's sky_cap refuses an index a drawn profile does not have. A weather mod that adds a climate with
its own folder would have no storm skies there (not checkable here - his mods are on a test PC).
