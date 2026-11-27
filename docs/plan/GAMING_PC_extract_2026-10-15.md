# Gaming PC tasks for a Code - 2026-10-15 (self-contained)

Repository: https://github.com/Shadow1719/ats-trucker-life (private), branch **`wip/0.55.12-handoff`**.
Game: `D:\SteamLibrary\steamapps\common\American Truck Simulator` (ATS 1.60.1.8).

## Hard rules
- Read-only towards the game: never write inside the game folder, the Steam Workshop folder, `Documents\American
  Truck Simulator` (profiles, mods, config) or `%LOCALAPPDATA%\ATSDriverExpenses`. Only copy FROM them.
- No GDC content: do not open, extract or decrypt anything encrypted (password-protected entries are skipped and
  reported by the script). No full archive extraction - only the files listed below.
- Do not compile the SPF probe and do not edit `tools/spf-probe/phone_anchor_draft.hpp` or `bump_detector.hpp`.
- `C:\ade` is NOT a git repository and holds the player's sources and data: do not overwrite or move anything in it.

## 0. Clone the repository next to C:\ade (not into it)
```bat
mkdir C:\ade-git
cd /d C:\ade-git
git clone -b wip/0.55.12-handoff https://github.com/Shadow1719/ats-trucker-life.git
cd ats-trucker-life
git log -1 --oneline
```
Report the commit shown. If the clone asks for credentials, stop and tell the player (the repo is private).

## 1. Extract the game's def text files (read-only)
The script `tools/extract/extract_game_files.py` copies ONLY these archive paths (anything else is ignored):

| Topic | Paths (archive-relative) | Status of the path |
|---|---|---|
| lights | `def/world/semaphore_profile*.sii` | known |
| right_on_red | `def/world/traffic_rules*.sii` | known |
| seat_check | `def/vehicle/physics_interior_camera.sii` | known |
| weigh_check | `def/world/trigger_action.sii` | known |
| daylight | `def/env_data*.sii`, `def/climate/*.sii`, `def/climate/**/*.sii` | search patterns - the listing decides |

Archives it reads: `def.scs`, every `dlc_*.scs` in the game folder, the map mods that were active in the last game
session (read from `Documents\American Truck Simulator\game.log.txt`, lines `[mods] Active local|workshop mod <name>`;
only mod-folder archives whose name contains coast_to_coast / eastern_canada_expansion / western_canada_expansion /
more_american_cities / canamania / reforma / promods), and the Steam Workshop items 2164516577 (Extended Traffic
Light Timing) and 3032249211 (California Stop) under `D:\SteamLibrary\steamapps\workshop\content\270880\<id>\`.
It uses the repository's own read-only reader (`tools/scs-defs/hashfs.py`, the one the app uses on 1.60) - no
external extractor is needed.

First a dry run (writes nothing), then the copy:
```bat
cd /d C:\ade-git\ats-trucker-life
python tools\extract\extract_game_files.py --ats "D:\SteamLibrary\steamapps\common\American Truck Simulator" --list
python tools\extract\extract_game_files.py --ats "D:\SteamLibrary\steamapps\common\American Truck Simulator"
```
Output: `docs\research\game_files_1.60\<archive>\<path>` plus `REPORT.md` / `REPORT.json`
(archive labels: `def.scs`, `dlc_<name>.scs`, `mod_<file>`, `ws_<id>\<file>`).
If the dry run lists more than ~300 files or the copy reports > 20 MB, stop and report instead of copying.

**Report back** (from `REPORT.md`): every archive and its status (`ok` / `unreadable: ...`), files copied per topic,
skipped entries with the reason (encrypted, too large), topics with nothing found, the "active mods in the log" line,
and Workshop items not found. Missing files or unreadable archives are a result, not an error to work around.

**Not covered - needs the player:** the Workshop daylight mod the player uses (its ID is not known here). If the player
gives the ID, add `--workshop 2164516577 3032249211 <id>`.

Then:
```bat
git add docs\research\game_files_1.60
git commit -m "Game def files for lights / right on red / daylight / checks (read-only extract)"
git push origin wip/0.55.12-handoff
```

## 2.  (city -> climate zone)
Do `docs\gpt\requests\_city_climate_zones.md` exactly (inputs in the same folder). Outputs:
`companion\data\city_zones.json` and `docs\gpt\responses\_city_zones_check.csv`; commit + push on the same
branch.

## 3. Version 0.56 for the in-game test (the player tests; a Code only prepares and later copies logs)
0.56 exists ONLY in the clone above (`C:\ade-git\ats-trucker-life`, branch `wip/0.55.12-handoff`); `C:\ade` is an
older copy and must not be assumed to be 0.56. Check: `findstr /c:"VERSION =" companion\ade.py` must show
`VERSION = "0.56.0"`, and the app's title bar / header shows v0.56.0.
Before the test:
1. Close the running Trucker Life app (tray icon -> exit). Two copies must never run at the same time.
2. Back up the app data: `robocopy "%LOCALAPPDATA%\ATSDriverExpenses" "C:\ade-backup\ATSDriverExpenses-2026-10-15" /E`
   (the clone uses the same data folder as the installed app).
3. Start the clone: `cd /d C:\ade-git\ats-trucker-life` then `run.bat` (Python + the app's packages are already on
   this PC; if `run.bat` reports a missing module: `python -m pip install -r companion\requirements.txt`).
4. If the app offers an update, decline it.
The SPF probe is unchanged (no probe build in 0.56).

## 4. After the player's test: copy the logs (read-only copy, then commit)
```bat
mkdir C:\ade-git\ats-trucker-life\docs\research\logs\2026-10-15
copy "%LOCALAPPDATA%\ATSDriverExpenses\activity.log" C:\ade-git\ats-trucker-life\docs\research\logs\2026-10-15\
copy "D:\SteamLibrary\steamapps\common\American Truck Simulator\bin\win_x64\plugins\spfPlugins\SPFProbe\SPFProbe.log" C:\ade-git\ats-trucker-life\docs\research\logs\2026-10-15\
cd /d C:\ade-git\ats-trucker-life
git add docs\research\logs\2026-10-15
git commit -m "Logs from the 0.56 in-game test 2026-10-15"
git push origin wip/0.55.12-handoff
```
If a log file does not exist at that path, report it (and search only inside those two folders) - do not guess.
Logs may contain the profile name; nothing else private is expected. Do not copy save files or profiles.

## What the test should show (for the player)
- Seat: Settings > Economy mod > Seat > Air seat > Apply (ATS closed); `zz_trucker_life_seat` above other seat mods.
- Scale key (=) with a heavy load at a truck stop: the log line `Scale key: <why>, nearest truck stop N m ...`.
- Bank: after a toll / fine, `bank: event delta=` in SPFProbe.log.
- One night's sleep: one meal, thirst not at 100 %, "Packed for the road from the stock: ..." in the log.
