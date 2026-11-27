# Local Windows probe build and deployment — 2026-10-15

User authorized compilation and probe-only installation after a backup, because the local Claude session had no quota. Source branch: `wip/0.55.12-handoff`, source commit `6d10d37` (includes `640e73a`). App 0.61.0; probe 0.6.0.

## Backup and scope

- ATS and the app were not running before deployment.
- Backup root: `C:\ade-backup\weather-0.61-20261015-101828`.
- `SPFProbe-before.dll`: previous installed binary, copied before the build.
- `ATSDriverExpenses/`: complete app-data backup; robocopy completed with 18,594 files, 0 failures.
- `protected-hashes-before.json`: pre-deployment SHA-256 of the framework DLL and both protected headers.
- Installer also created `%LOCALAPPDATA%\ATS-Trucker-Life\probe-backup\SPFProbe-20261015-102000.dll`.
- No writes to `C:\ade`; no framework update, no profile edits, no changes to active mods. App was subsequently started normally from the Git clone.

## Build

Windows toolchain: Visual Studio 2022 Build Tools, MSVC 19.44.35229.0, Windows SDK 10.0.26100.0; Release x64.

```powershell
cmake -S tools/spf-probe -B build/spf-probe -G 'Visual Studio 17 2022' -A x64 '-DSPF_GIT_REF=v1.2.3'
cmake --build build/spf-probe --config Release
```

The first configure attempt passed the unquoted `-DSPF_GIT_REF=v1.2.3` through PowerShell, which split it into `v1` and `.2.3`; cloning nonexistent tag `v1` failed. Quoting the complete argument corrected it. The successful build's SDK checkout reports tag `v1.2.3`. No framework project was built.

Result: `build/spf-probe/Release/SPFProbe.dll`, 326,656 bytes.

Warnings: two MSVC C4996 warnings for `fopen` at `probe_plugin.cpp:102` and `:1837`. No compilation/link errors. Existing file-I/O code was not changed merely to suppress warnings.

## Verification and installation

- `python -B -m unittest companion.test_game_weather companion.test_live_weather`: **38 tests passed**.
- `tools/spf-probe/test/test_weather_control.cpp`: compiled with the same MSVC x64 toolchain and SPF v1.2.3 headers through a temporary ignored CMake project under `build/spf-weather-test`; execution reported **all weather_control tests passed**. This uses a fake climate API, not ATS.
- Installed using only `tools/spf-probe/install_probe_only.ps1`, with explicit ATS root `D:\SteamLibrary\steamapps\common\American Truck Simulator`.
- Built and installed DLL SHA-256 match:
  `3A68D89A2757BFDA59E9B4565E0B3EF87A96B16DEC8E1FFF2814A0A1089B19CB`.
- Previous DLL SHA-256:
  `FDF9CFFD47AAC339` (prefix printed by the installer; complete previous binary retained in both backups).
- Framework SHA-256 remains:
  `287B2393C501E6B3A176BAB4E83FBDFAFB3F8A21C383495368F2805032EB1960`.
- `phone_anchor_draft.hpp` and `bump_detector.hpp` match their pre-deployment hashes.
- Existing settings did not enable `wx_apply` or `wx_apply_live`; both retain the false defaults. No weather control was enabled.
- Started app 0.61.0 from the Git clone: window title `ATS Trucker Life`, process responsive, startup stderr empty. This does not establish that the probe loads in ATS.

## Still requires ATS

App startup is separate from proof that the native probe loads in ATS. ATS was not launched or driven for this deployment. Verify probe 0.6.0 startup and `weather_api` capability reception on the next game launch, initially with Apply off. Actual writing, transition behaviour, rain intensity, readback confirmation, restoration, disconnect/lease expiry, world reload and multiplayer refusal remain untested in game. Follow `SPF_WEATHER_PROTOCOL.md`.

Rollback, with ATS closed: restore `SPFProbe-before.dll` from the backup root over `bin/win_x64/plugins/spfPlugins/SPFProbe/SPFProbe.dll`. The framework does not need changing.
