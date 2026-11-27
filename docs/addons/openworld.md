# Addon: Open world

<!-- GENERATED:BEGIN (tools/audit/addon_cards.py - do not edit by hand) -->
**Open world** - id `openworld`, tier `base`, removable

- card: `open_world` - Open world
- card: `adr_course` - ADR course
- switch: `s.adr_course` - turns 'adr_course' on/off
- file: `open_world`
- file: `save_unlocks`
- file: `save_io`
- file: `adr_course`
- file: `adr_course_ui`
- mixin: `open_world.OpenWorldMixin`
- mixin: `adr_course_ui.AdrCourseMixin`
- data: `agencies.json`
- data: `adr_questions.json`
<!-- GENERATED:END -->

## What it does
Unlocks cities and dealers from the start (save edit).

LAB (dev 2026-11-07, not built, not run in game): the ADR course. The game's ADR classes locked (core 0.9.68 swaps
the ADR skill's own "can pick" check = the vanilla no-points state; found at run time, same bytes 1.61 + 1.62). At a
recruitment agency (data/agencies.json, 78 map points; the truck parked within 150 m = the yard), on foot: [F] ADR
courses -> the game's skills screen (core ADR open); a pick (only when the game allows it: a free point) = the course:
fee (default $350), waiting screen wait_class + clock skip (6 h), then the test (core QUIZ: 2 class + 1 general,
shuffled; all right = passed -> the game's own set_rank gives the class). Hint checkbox = marker on the right answer.
Open: the yard by the truck's place (the walker's own place is not streamed yet); his in-game test.

## Confirmed in game (the maintainer)
- none recorded yet (fill from his reports; old ones: grep CHANGELOG.md for 'confirmed')

## Open bugs
- none recorded

## Decisions
- roads / viewpoints are never unlocked; skills come from real schools
- 2026-11-07: "Clasele adr - examen = loading screen si 1-2-3 intrebari reale cu variante de raspuns. Nu nimeresti, nu iei examenul. Cu time skip si bani cheltuiti" -> ADR class = waiting screen + time skip + money; exam = 1-3 real questions with choices; a wrong answer fails it
- 2026-11-07: courses only on foot at the agency; our prompt opens the vanilla classes; a click starts the test
- 2026-11-07: "il fortezi mereu cand e fara curs/test" -> without the course the vanilla no-points state
- 2026-11-07: courses Mon-Fri, start 09:00-13:00; outside the hours: wait (skip) or not now
- 2026-11-07: "Fara easy. Poti pune o bifa undeva de hint" -> one Hint checkbox, off by default
(full list: docs/DECISIONS.md)

## Removed (why)
(the refresh adds every item that leaves this addon; replace the placeholder with the real reason)

## Notes
Memory: open-world-and-skills.
