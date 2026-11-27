# Addon: CB Radio

<!-- GENERATED:BEGIN (tools/audit/addon_cards.py - do not edit by hand) -->
**CB Radio** - id `cb`, tier `paid`, removable

- card: `cb` - CB RADIO (CHANNEL 19)
- switch: `s.cb_enabled` - turns 'cb' on/off
- card: `cb_rage` - ROAD RAGE ON THE CB
- card: `cb_lib` - CB LIBRARY
- card: `cb_wx` - WEATHER ON THE CB
- switch: `s.cb_wx` - turns 'cb_wx' on/off
- mixin: `actions_cb.CbActionsMixin`
- ring: `cb_police`
- ring: `cb_accident`
- ring: `cb_roadwork`
- ring: `cb_traffic`
- ring: `cb_debris`
- ring: `cb_weather`
<!-- GENERATED:END -->

## What it does
CB radio (PAID): CB chatter, road rage, the line library, weather talk.

## Confirmed in game (the maintainer)
- none recorded yet (fill from his reports; old ones: grep CHANGELOG.md for 'confirmed')

## Open bugs
- 2026-11-07: cannot reply to what you see around - needs a log where he tries it
- 2026-11-10 (his words: "am auzit de foarte multe ori numere random / am fost certat chiar daca nu am gresit cu
  nimic"): BUILT + unit-tested, NOT confirmed in game:
  - random numbers = the in-cab device voices of the NAS cast (CHAR_252 Dispatch, CHAR_253 Tachograph, CHAR_254
    Navigator, handle "Switch"; archetype device / professional) imported as ordinary CB openers (~27 % of the talks
    in the Rockies). cb_nas leaves archetypes device / professional / driver (and `"cb": false`) out, writes the
    archetype column, SYNC_VERSION 3 (every PC re-syncs once); cb_library.load drops them from an already-synced
    library too (old CSV: by the names Dispatch / Tachograph / Navigator); a number read out ("seven hours, fifty
    minutes.", "Remaining this week:") never opens a talk (number_only).
  - false cut-off scolding: the app counted every keyboard steering tap as a lane change and the core counted any
    AI car within 30 % of our speed losing 4 m/s. Now (cutoff.py): a real lane change from our own track (2.5-4 m
    sideways in 3-8 s, heading out and back - an S, not a curve), their brake 0.5-4 s after it ends, no blame when we
    slowed ourselves (pedal, cruise lowered, > 1.5 m/s2) or in a jam; core: only vehicles seen >= 3 samples, going
    at least our speed - 1 m/s, Veh_GetAcceleration <= -3 m/s2 when SPF gives it (core needs a rebuild).
  - ranges: pause between two angry drivers 6-20 min drawn per event; reaction chance drawn between a third of
    s.cb_cutoff_chance and it (presets 15 / 30 / 45, old 50 / 70 / 85 migrated once); high beams only night /
    late_night, >= 10 vehicles, 60-180 s on.
  - the CB stays busy until the playback ends (no rage line over a talk).
  - audit trail in the app log: every turn ("CB turn [topic]: handle asset_id "text""), every rage fire / skip with
    its evidence (offset, lane time, brake delay, our speed, their speeds + acceleration from the core, blinker), and
    every S-shape seen ("lane change counted / not one lane: X m") - check the lane band (ATS lane width) on his log.

## Decisions
- CB on/off in game (F at the CB); the frequency stays in the app
(full list: docs/DECISIONS.md)

## Removed (why)
(the refresh adds every item that leaves this addon; replace the placeholder with the real reason)

## Notes
Voices: Vocalis (memory driver-voice-elevenlabs).
