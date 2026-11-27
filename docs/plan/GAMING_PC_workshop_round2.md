# Gaming PC, round 2 for a Code - California Stop + Actual Day-/Night times (self-contained)

Repository: https://github.com/Shadow1719/ats-trucker-life (private), branch **`wip/0.55.12-handoff`**.
Working copy: `C:\ade-git\ats-trucker-life` (made in round 1). Game: `D:\SteamLibrary\steamapps\common\American Truck
Simulator` (ATS 1.60). Workshop folder: `D:\SteamLibrary\steamapps\workshop\content\270880\`.

Why: the app is to do right on red and real daylight itself. How these two Workshop mods do it is not known, so their
text definitions are read - for research only; nothing of them goes into the app's mods.

| Workshop id | Mod | Known state |
|---|---|---|
| 3032249211 | California Stop | installed, active, **unpacked** (loose files in folders, no .scs / .zip) |
| 1247532088 | Actual Day-/Night times | installed, active, packed or unpacked - not known yet |

## Hard rules (same as round 1)
- Read-only towards the game, the Steam Workshop folder, `Documents\American Truck Simulator` (profiles, mods,
  config), `%LOCALAPPDATA%` and `C:\ade`: never write, move, rename or delete anything there. Only copy FROM the two
  Workshop folders above, and only through the script.
- No GDC / encrypted content: nothing is opened, decrypted or decoded. A file that is not plain-text SII (binary
  `BSII`, encrypted `ScsC`, anything else) is skipped by the script and reported - do not try another tool on it.
- No full extraction and no copying by hand (no Explorer copy, no `xcopy` / `robocopy` of the Workshop folders):
  only the script, which copies only the files below.
- Do not compile the SPF probe; do not edit `tools/spf-probe/phone_anchor_draft.hpp` or `bump_detector.hpp`.
- Do not change the Mod Manager / which mods are active.

## What the script reads and copies (`--workshop-only`)
Only the Workshop ids given with `--workshop`; the game's def.scs / DLC / map mods are NOT read again.
- **Packed** content (.scs / .zip anywhere in the item's folder): read with the repo's read-only reader.
- **Unpacked** content (loose files in the item's folder and its subfolders): read directly from the folders. A
  file's game path starts at its first `def\` folder, whatever version folder it is in (e.g.
  `universal\def\world\x.sii` -> `def/world/x.sii`).
- **Inventory:** every loose file of the two items is listed in `REPORT.md` by relative path and size only (never
  its content) - so the next step can see where the mod keeps what (map, prefab, model files are listed, not copied).
- **Copied** (plain-text SII only, max 2 MB per file, 20 MB in total):

| Topic | Paths (game path) |
|---|---|
| package | `manifest.sii`, `versions.sii` (mod name / version, which folder serves which game version) |
| world | `def/world/*.sii` (one level: traffic rules, semaphore profiles, any other world definition) |
| daylight | `def/env_data*.sii`, `def/climate/*.sii`, `def/climate/**/*.sii` |

Output: `docs\research\game_files_1.60\workshop_round2\` -> `ws_<id>\files\<relative path>` for loose files,
`ws_<id>\<archive>\<path>` for packed ones, plus `REPORT.md` / `REPORT.json` (round 1's REPORT is not touched).

## 0. Update the working copy
```bat
cd /d C:\ade-git\ats-trucker-life
git status
git pull origin wip/0.55.12-handoff
git log -1 --oneline
```
`git status` must be clean before the pull (stop and report if not). Report the commit shown.

## 1. Dry run first (writes nothing)
```bat
cd /d C:\ade-git\ats-trucker-life
python tools\extract\extract_game_files.py --ats "D:\SteamLibrary\steamapps\common\American Truck Simulator" --workshop 3032249211 1247532088 --workshop-only --list
```
It prints the files it would copy, `!!` lines for unreadable archives, notes (e.g. an item folder not found), and
how many loose files each item has. **Stop and report instead of copying** if: it lists more than ~300 files, an
item folder is not found, or anything outside the two Workshop folders appears.

## 2. The copy
```bat
python tools\extract\extract_game_files.py --ats "D:\SteamLibrary\steamapps\common\American Truck Simulator" --workshop 3032249211 1247532088 --workshop-only
git status
```
`git status` may show new files ONLY under `docs\research\game_files_1.60\workshop_round2\`. Then:
```bat
git add docs\research\game_files_1.60\workshop_round2
git commit -m "Workshop round 2: California Stop + Actual Day-/Night times text defs (read-only)"
git push origin wip/0.55.12-handoff
```

## 3. Report back
- The commit hash pushed.
- From `REPORT.md`: every archive / `files` source and its status; the files copied per topic; skipped files and
  why (not plain text, too large); "Nothing found for"; the notes.
- For each item: the number of loose files and the top-level folders of the inventory (e.g. `universal\`, `map\`).
- Missing files, unreadable archives or skipped binary files are a result, not an error to work around.

## Not part of this round
- Steps 3 / 4 of `GAMING_PC_extract_2026-10-15.md` (the in-game test, copying logs) - only when the player says so.
- Any other Workshop item, map / prefab / model files (they are only listed), and any change to the game or mods.
