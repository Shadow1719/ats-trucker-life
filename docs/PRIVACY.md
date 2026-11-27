# Trucker Life - Privacy policy

**Historical draft retained with the 0.83.0 source.** The project is no longer actively developed, and the
update/licence server is not included in this source release. The text below records the former service design;
it does not promise that those services, support, or retention arrangements remain available. The source still
contains optional legacy account and diagnostics-upload functions that can contact those endpoints when invoked.

*Draft, 2026-11-03. The installer shows it before installing (SignPath Foundation's terms ask for this). Not yet
approved by the author.*

Trucker Life runs on your PC. It has **no account, no analytics and no telemetry**, and it sends nothing about you
to the Trucker Life authors. What leaves your PC goes to the public services below, and only while the feature that
needs it is on.

## What is sent, and where

| Feature (addon) | Service | What it receives | How to stop it |
|---|---|---|---|
| Live weather & map | MET Norway (api.met.no) | The real-world point your truck is at in the game (latitude / longitude, rounded), to get its weather | Switch the Live weather & map addon off |
| Live weather & map | US National Weather Service (api.weather.gov) | The same point, for weather alerts and measured wind (US only) | Same |
| Live weather & map | RainViewer, NASA GIBS, Iowa State Mesonet, EUMETSAT, PacIOOS (NOAA GFS wind) | Map tile numbers or a map area around that point, for radar, clouds and wind | Same |
| Live weather & map, Phone | OpenStreetMap tile servers | Map tile numbers around that point, for the base map | Same, or the Phone addon off |
| Live weather & map | OSRM (router.project-osrm.org) | The start and end points of a route the map draws | Same |
| Local radio | The radio stations' own stream servers | A normal audio stream request | Switch the Local radio addon off |
| Updates | GitHub (api.github.com, github.com) | A request for the newest Trucker Life release, its files and the in-game core | Settings > Startup: the update check off |
| Free game plugins (Tyre wear, Truck dirt, MotionCab) | GitHub (their authors' releases) | A download of the pinned release, once, when you install the addon | Do not install them |
| Promo links | Patreon, Discord, YouTube | Nothing until you click a link; then your browser opens it | Do not click |

Every service also sees your IP address, as with any internet request. Each service has its own privacy policy.

The point sent to the weather services is where your truck is **in the game**, turned into real-world coordinates.
It is not your own location.

## What stays on your PC

These stay in `%LOCALAPPDATA%\TruckerLifeBase`:
- the settings;
- the logs;
- the tachograph's record;
- the addons' data;
- the map's tile cache.

The app also reads and writes the game's own files, never anything else:
- your ATS profiles' config files (Realistic game settings, with a backup first);
- the game's plugin folder (the in-game core and the free plugins);
- the mod folder (the generated brakes mod).

Uninstalling asks whether to delete your settings and logs, and puts the game's plugin folder back as it was.

## Diagnostics

"Export diagnostics" writes a zip on your PC: settings, logs and the list of your mods, with passwords and tokens
hidden, and the Windows crash records of ATS and Trucker Life only from the last 48 hours (for each: the time, the
program and its version, the module and its version, the error code - no file paths, no other program). It is sent
only if you send it yourself.

When you click **Send to Trucker Life support** in Settings > General and confirm, Trucker Life uploads the same
diagnostic ZIP (about 1 MB) to our licence server; it is never sent automatically. The ZIP contains app and game logs,
settings without licence keys or tokens, the installed-mod list, Windows paths that include your Windows username,
and your truck's in-game positions. We store the upload privately on our server using Cloudflare R2 for 30 days, then
delete it. A copy is posted with a ticket code such as **TL-7F3K** to a private Discord channel accessible only to the
developer and authorized moderators. Discord processes that copy under its own terms and privacy policy; the 30-day
deletion period applies to our server copy, not to Discord's copy. To limit repeated uploads, the server counts
uploads per sender for up to a day using a one-way hash of the IP address, never the address itself. Post only the
ticket code and a description of the problem in the public support channel. To request earlier deletion of the
diagnostics, contact the developer through https://discord.gg/Cc33Dv2k99 with your ticket code.

## Changes

This policy changes only with a new release, and the release notes say so.
