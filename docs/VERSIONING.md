# Versions - SemVer from 0.75.0 (2026-11-06)

the maintainer: "let's use a versioning system - https://semver.org/ - this is a mess". Before 0.75.0 the numbers were
0.<series>.<sub-series>.<build> (0.74.25.1 .. 0.74.25.101: every build of the series started on 2026-10-30).

## The rule
`MAJOR.MINOR.PATCH`, digits only (Nuitka, the installer and the updater compare plain numbers - no `-beta` suffix).

| What changed in the build | Next version |
|---|---|
| new functions (an addon, a feature, a new setting) - with or without fixes | MINOR + 1, PATCH 0 (0.75.3 -> 0.76.0) |
| only fixes | PATCH + 1 (0.76.0 -> 0.76.1) |
| the maintainer declares the app finished / stable | 1.0.0 |

MAJOR stays 0 until then: in SemVer, 0.y.z = still being developed, anything may change.

## Channels
- One number per build, the same code on both channels.
- **test** (the Patreon dev tier): every version, with every addon.
- **public**: only the versions the maintainer promotes, with the public addons only (today: weather + radio,
  `build_base_nuitka.bat --addons weather,radio`). A public build is never uploaded to the test channel.
- The app's What's new shows every version; a line about an addon the app does not have says Coming soon.

## Not covered by this number
- The core (TruckerLifeCore, 0.9.x) keeps its own number - the app downloads the one it needs.
- Paid / free addon packages are signed with the app version they were built with.
- 0.79.0 (the maintainer: "many addon updates are coming, sold or not"): an addon updated WITHOUT an app update is
  `<app version>.<n>` (0.79.0.1, 0.79.0.2 ...): newer than what the players have, older than the next app release
  (`tools/deploy/ship_addons.py`; its catalog entry says `min_app` = the app it runs on). A change to the Framework, the
  core or another addon is refused there: that is an app update.
