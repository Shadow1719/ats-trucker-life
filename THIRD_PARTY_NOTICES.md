# Third-party notices

This file tracks third-party code, and candidate third-party code, referenced
by this repository. Everything under `tools/scs-save-inspector/` is a
clean-room reimplementation (see that package's `README.md`, "Important
licensing boundary"). The code that does come from, or follows, another
project is listed below: CityHash64 (MIT), the RFC 8032 Ed25519 reference
code (BSD-3-Clause) and SII_Decrypt's ScsC layout and key (MPL-2.0). The
credits the Framework ships are `docs/BASE_THIRD_PARTY_NOTICES.md`.

## Candidate upstream references for BSII/ScsC save decoding (not yet integrated)

Issue #17 ("SAVE-001") asks for a real `BSII` (binary/tokenized SII) and
`ScsC` (compressed/encrypted SII) decoder/encoder so the money actuator can
read and write `money_account` on a real save regardless of which container
ATS wrote it in. The following permissively-licensed projects were
identified as candidate bases, in a comment on that issue, for a future
integration/port:

| Project | License (as reported in the issue) | Notes |
|---|---|---|
| `Wilps93/scs_tools` | MIT | SCS/SII reader+writer, HashFS v1/v2, `SiiN`/`3nK`/`ScsC`/`BSII`; named as the best permissive base for BSII parser/writer and ScsC AES-256-CBC+zlib. |
| `TheLazyTomcat/SII_Decrypt` | MPL-2.0 | Mature ATS/ETS2 SII decryptor/decoder, tested on real saves, BSII + ScsC. If used, MPL notices/attribution must be kept and the component isolated. |
| `liam-dong/SII-Decrypt-cpp` | MIT | MIT C++ port of SII_Decrypt: format detection + AES + inflate + BSII decoder. Possible base for a native/C++ integration. |
| `FelipeRDEV/ets2-save-editor-2026` | Not clearly stated | Supports SiiN/BSII/ScsC, `money_account`, XP, backup — **do not copy verbatim** until a clear license is confirmed. |
| `motionarium/TSSaveEditor` | MIT, but depends on `TruckLib` (GPL-2.0) | Reference only; do not pull in the GPL-2.0 dependency without an explicit decision, since this repository already treats GPL Truck Tools code as off-limits for direct reuse (see `tools/scs-save-inspector/README.md`). |

## Why nothing was ported this round

Actually implementing `BSII`/`ScsC` decoding requires either (a) fetching and
reading one of the above repositories to port a verified implementation with
correct attribution, or (b) an independently-supplied real `BSII`/`ScsC`
fixture to validate an implementation against. Neither was available in this
session: outbound network access (to fetch source, confirm the exact license
text/version/commit, or search for corroborating format documentation) was
not available to the agent working on this change, and no real encrypted/
binary ATS save fixture exists in this repository.

Given `tools/scs-save-inspector/`'s own stated principle — "getting either
[format] subtly wrong would silently produce garbage output rather than a
clear error" — writing an AES-256-CBC/zlib/binary-token decoder from
uncertain memory, with no fixture to validate against and no way to
double-check the exact key/IV/layout against a reference, was rejected as
unsafe. `save_format.py` and `debug/money_actuator.py` already fail closed
for these formats (`UnsupportedSaveFormatError`) rather than guessing, and
that behavior is intentionally left in place.

## What unblocks this

Either of the following, in a follow-up session:

1. Network access to fetch one of the MIT-licensed candidates above, read
   its actual source, confirm its license file verbatim, and port (not
   copy) the BSII/ScsC codec with a proper `NOTICE`/attribution entry added
   to this file (upstream project, exact commit/version, license, and a
   description of what was changed) — per the issue's own instructions; or
2. A real ATS/ETS2 `BSII` and/or `ScsC` save fixture (or a small,
   independently-authored test vector with a known-correct decoded value)
   supplied into `tools/scs-save-inspector/` so a from-scratch implementation
   can be validated before being trusted.

Until one of those happens, `BSII`/`ScsC` support stays scoped to detection
and explicit refusal, and this file has nothing to attribute.

## CityHash (tools/scs-defs/hashfs.py)

`tools/scs-defs/hashfs.py` contains a Python port of CityHash64 v1.0.3 (Copyright (c) 2011 Google, Inc., MIT License), used only to compute SCS HashFS path hashes when reading the installed game archives. The file's header carries the copyright line and the MIT permission notice.

## Ed25519 (companion/ed25519.py)

Based on the reference code of RFC 8032, section 6 - a Code Component of the RFC, Copyright (c) 2017 IETF Trust and the persons identified as the document authors (S. Josefsson, I. Liusvaara), under the licence the IETF Trust's Legal Provisions (section 4.e) call the Simplified BSD License; its text has three clauses (SPDX: BSD-3-Clause). Used to check the signatures of addons and updates.

## SII_Decrypt (companion/scs_container.py)

`companion/scs_container.py` follows SII_Decrypt by TheLazyTomcat (https://github.com/TheLazyTomcat/SII_Decrypt, Mozilla Public License 2.0) for the ScsC container's layout and the publicly known SII AES key (`Source/SII_Decrypt_Decryptor.pas`); its header credits it. That component retains its MPL-2.0 notice alongside the GPL-3.0 project. A copy of MPL-2.0 is included in `docs/oss/LICENSE-MPL-2.0.txt`.

## Local radio stations (companion/data/radio_stations.json, 0.70.3)

Compiled by GPT (-10-19) from:
- US FCC CDBS engineering export (2024-01-09), FCC Contours API and FCC Public Inspection File API - US government
  works, public domain.
- Innovation, Science and Economic Development Canada broadcasting database (generated 2026-10-13). Contains
  information licensed under the Open Government Licence - Canada.
- Radio Browser community directory (radio-browser.info) for public stream URLs and genre tags.

Stream URLs point to the stations' own free public streams; the app plays them for the player only and does not
rebroadcast or store their audio.

## Footsteps on concrete (0.74.25.17)

- "Walking on concrete ver 2" by freeeverythingxx (Pixabay, sound 268513), under the Pixabay Content License.
  - the maintainer supplied the recording.
  - tools/sfx/slice_footsteps.py cuts it into single footfalls: companion/assets/sounds/steps/asphalt_*.wav.
  - The source is kept in tools/sfx/sources/.
- The other surfaces (gravel, grass, the metal step) are our own, synthesised by tools/sfx/make_footsteps.py.
- More recordings from the maintainer (0.74.25.19). All are from Pixabay ("freesound_community" uploads), under the Pixabay
  Content License, and the sources are kept in tools/sfx/sources/.
  - Footsteps, cut by slice_footsteps.py: "steps in frosten grass" (19864), "steps on snow" (30305), "walk wet"
    (86710) and "walking1 gravel" (6133).
  - The cab, cut by tools/sfx/cut_clips.py into companion/assets/sounds/cab: "opening closing car truck vehicle door"
    (101969) and "seat belt unbuckle & buckling" (80281).
- The flat tyre: blowout.wav is our own (0.74.25.23), synthesised by tools/sfx/make_tyre.py (numpy, no recording).
  flat_loop.wav in this source distribution is synthesised by tools/sfx/make_tyre.py.
  The development recording and its source MP3 are not included because its provenance
  was incomplete. Original third-party source recordings under tools/sfx/sources/
  are excluded from this distribution; processed game sounds retain the notices above.

## The cab kitchen's sounds (0.74.25.25)

- The fridge's hum (`companion/assets/sounds/cab/kitchen/fridge_hum.wav`) and the microwave (`microwave_start`, `_run`,
  `_end`), cut by tools/sfx/cut_clips.py from Pixabay recordings ("refrigerator hum", sound 28604; "microwave sound",
  sound 63730; freesound_community), under the Pixabay Content License.
- The fridge door (`fridge_open`, `fridge_close`) is our own, synthesised by tools/sfx/make_kitchen.py.

## The knock at the window (0.74.25.56)

- `companion/assets/sounds/cab/knock/*.wav`, cut by tools/sfx/cut_clips.py from Pixabay recordings chosen by the maintainer:
  "knocking on glass pane" (98196) and "knocking on a window or glass" (32771) by freesound_community, "door knock"
  (291150) and "fast knocking on door" (352704) by universfield - under the Pixabay Content License.

## Live weather data (0.74.25.26)

- Forecast and current weather: MET Norway Locationforecast 2.0 (api.met.no), under the Norwegian Licence for Open
  Government Data (NLOD) 2.0 / Creative Commons Attribution 4.0. "Based on data from MET Norway"; Trucker Life turns
  the forecast into simulated game weather (rain, clouds, temperature on the game's clock, estimated gusts where none
  are given). Licence: https://api.met.no/doc/License - shown on the map.
- Measured wind (US): the US National Weather Service, api.weather.gov - free to use for any purpose; no endorsement
  implied. Weather alerts: NOAA / National Weather Service.
- Until 0.74.25.26 the live weather came from Open-Meteo (free API, non-commercial only); it is no longer used.
