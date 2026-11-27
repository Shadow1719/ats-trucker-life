# In-game test findings — 2026-10-25 (the maintainer, app only, no the other plugin installed)

the maintainer is running the PDF checklist on a test PC **without the walking plugin** (game 1.60; the other plugin is 1.61-only, so RW is set
aside — app is complete standalone). Findings as they come in, newest context first.

## Radial menus
- **Radial Z (needs/handy):** works correctly. ✅
- **Radial X (actions):** works — you hold X, aim, and **release** to apply (same as Z). the maintainer initially thought it was
  dead because he expected a click. ✅
- **Request:** make the rings apply on a **left click** on a wedge, not only on key release (more intuitive).
  → DONE in source (0.73.81): `radial.hpp` queues the pick on `UI_IsMouseClicked(LEFT)` of an enabled hovered wedge and
  closes at once; `g_rad_click_closed` stops the release from re-queuing. `radial_ui.py` `_radial_tick` now polls while the
  ring is open so the click applies immediately. Release-to-pick still works as a fallback. **Needs a probe rebuild to test.**

## Inventory
- **"I" key:** pauses the game and brings the cursor, but **no GUI window appears.** (Open issue — investigating
  `inventory.hpp` draw + `inventory_ui.py` whether the INV spaces/kinds/items are sent.)

## Pre-trip inspection (walk-around / free cam)
- Takes you **out of the truck**, moves on **numpad 4/5/6/8**, but has **unlimited range on all axes** and you **can't tell
  where you are** (disorienting). This is the SCS dev free-camera; our clean-room walk-around is unfinished (HOLD bucket).
  → Needs bounding (keep the camera near the truck) + an orientation reference, or fall back to a simpler pre-trip until the
  walk-around is finished.

## In-cab phone
- Background is **blue in the day, white at night.** Likely the phone screen has no opaque background of its own and is
  picking up ambient/day-night tint (or an inverted tint). Minor/polish; to look at. (Earlier note: phone_cab once showed a
  black screen - different symptom, so this may already be partial progress.)

## Environment note
- Game 1.60.x + no the other plugin. the walking plugin Beta 5.1.1 is 1.61-only; staying on 1.60 for now, so all RW-coexistence test rows are
  deferred. The stable RW combo would be game 1.61 + the other plugin 5.1.1 (not a downgrade).
