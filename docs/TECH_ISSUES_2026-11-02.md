# Open technical / mechanical problems - for the talk with the maintainer (2026-11-02)

Prepared overnight, NOT implemented (the maintainer: "prepare the rest of the technical / mechanical problems, do not implement
them, we discuss them tomorrow"). Each item: what we know, what it could be, the options. My pick is marked.

## 1. The crash after every sleep (priority 1)
- **Seen:** spf-framework.dll 1.2.7 c0000409 at the same offset, 4-6 s after the app ends the sleep. Heap corruption
  (ntdll c0000374) 9x since 10-27. No game.crash.txt (a fail-fast). It happened with skips and without; with the player
  scan and without (0.74.25.56).
- **0.74.25.57 suspect:** the phone mirror's hooks (they copy SPF's ImGui draw data / textures). It is OFF now, untested.
  The sleep's Zs have a fixed font size now too.
- **If it still crashes, split it:**
  1. Sleep with the app CLOSED (core only).
  2. Without MotionCab.
  3. Without our core.

  Also turn on a full dump: WER LocalDumps for amtrucks.exe (registry, the maintainer's OK; it gives the real stack).
- **My pick:** the 3 split tests in this order, plus the dump. Then we know the module and the call, not just the DLL.

## 2. The vent phone (tl_phone accessory)
- **Seen:** our live texture write works, but in a texture the game no longer draws ("held by 1"). The game draws a
  564x1164 format-78 texture that is "never filled". SCREENTEST: the screen does not change at all.
- **Options:**
  - (a) Find which SRV the vent's material samples. Hook at draw time per material, not per texture shape.
  - (b) Let the game's own UI draw it. accessory_addon_int_ui_data runs our UI script, so text and pictures could come
    from a .sii UI we rewrite (static pages, refreshed by a mod reload? limited).
  - (c) Drop the vent phone and keep the drawn one (in the cab, anchored).
  - (d) Look at Prism (it works there) before more diagnostics (memory: "look at others first").
- **My pick:** (d), then (a). The mirror stays off until it is safe (it may be crash item 1).

## 3. The game's own rest timer after our sleep
- **Seen:** "game rest timer NOT reset (player not confirmed by the bank)". With the player scan off it is never reset.
  The game may still think you have not slept: its fatigue icon, sleep warnings.
- **Options:**
  - (a) A save edit at the next save (last_sleep_time).
  - (b) SPF's economy / player API, if SPF 1.2.7 exposes it (no harvest).
  - (c) Let the game's own sleep run (the map's sleep trigger) and skip ours.
- **My pick:** (b) if it exists, else (a).

## 4. Steering pulls in the rain
- **Seen:** not ours. No steering axis was registered (no_steering_axis.txt) and no [fx] steer line. Zeemods / Uneven
  Simulation were removed; ZeemodsAudioFramework_retail_x64.dll is still in bin\win_x64\plugins.
- **Options:**
  - (a) A run with every plugin out (only the game).
  - (b) The game's own wind / road camber (ATS has no crosswind physics as far as known).
  - (c) The audio DLL out too.
- **My pick:** (a), to know whether vanilla does it.

## 5. Shop doors on map mods
- **Seen:** vanilla + DLC: 3,714 of 4,229 stations have their door (88%). Map mods (CanaMania, Open Spaces, MAC, C2C,
  Alaska) are not in the map export, so they have none.
- **Options:**
  - (a) Live from the game's memory (core WORLD, Ghidra 0.9.39-0.9.40 found the loaded items and their model paths)
    plus our per-model door table (door_panels.json). That works on any map, because mod maps reuse vanilla models.
  - (b) Run the truckermudgeon parser on the mod files (heavy, per mod).
- **My pick:** (a). The rotation of a live item is the missing field.

## 6. Climbing in and the cab poses (new, untested)
- The turn's direction is from our yaw convention: if he turns right instead of left, one sign flips.
- The poses' spots are first guesses from the measured points. Only the VNL 860 has a top bunk measured (locator
  back_s860t). Other cabs need their own once seen in game.
- MotionCab writes the camera too. A pose sits MotionCab down first (its key), then moves.

## 7. The shop menu (new, untested)
- Prices are fixed 2026 US gas station prices (no dice); the truck stop / supermarket price difference is not in.
- Pay = one Ledger expense; no cash / card choice yet (the card terminal exists for the pump: reuse?).
- To decide:
  - truck items (washer fluid, bulbs - the pre-trip's defects);
  - the shop's own opening hours;
  - a till sound.

## 8. Knock / Vocalis
- The Base driver voices are being regenerated (BASE_DRV_101 / 102).
- The knock visit uses the KNOCK_* cast. To decide: more "answered" lines (a friendlier talk when you come to the window
  yourself).

## 9. Updates on a test PC
- The a test PC runs the app from a git checkout (C:\ade-git) that the NAS updater overwrites. One old guard refused it
  (fixed in 0.74.25.54).
- **Option:** move it to a proper installed copy (the installer), so it never meets dev files again.

## 10. Still waiting for an in-game check
- Teleport landing / heading.
- g_developer 0.
- WORLD piece names.
- The flat's drag.
- ReShade.
- Volumetric light.
- Engine smoke.
- Clipboard / floater FOV.
- The compiled installer.
