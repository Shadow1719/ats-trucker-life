# Third-party notices - Trucker Life Framework

Trucker Life is a free companion app for American Truck Simulator. It is not affiliated with or endorsed by
SCS Software or by any of the providers below. This file lists what the app uses that is not its own, and under
which terms. Where the repository does not record where a file came from, this file says so rather than guessing.

**Licence.** Trucker Life's source code, including the Framework, all addons and the in-game core
(TruckerLifeCore.dll), is released under GPL-3.0; see the root LICENSE file. The components, data and assets
listed below retain their own licences. The project's GPL-3.0 release does not relicense third-party material.

## The game's own files

The app reads the installed game's files on the player's own PC (for example the city definitions, which it turns into
a city -> state table kept in the player's data folder, and the physics definitions the physics addon builds on). It
ships none of them. American Truck Simulator and its data are © SCS Software.

## Code

- **CityHash64** v1.0.3 (`tools/scs-defs/hashfs.py`): a Python port, Copyright (c) 2011 Google, Inc., MIT License
  (the full notice is in the file's header). It is used only to find files inside the installed game's archives.
- **Ed25519** (`companion/ed25519.py`): based on the reference code in RFC 8032, section 6 (a Code Component of the
  RFC). Copyright (c) 2017 IETF Trust and the persons identified as the document authors (S. Josefsson,
  I. Liusvaara). The licence the IETF calls the Simplified BSD License (its text has three clauses, SPDX
  BSD-3-Clause), as set out in section 4.e of the IETF Trust's Legal Provisions
  Relating to IETF Documents. It checks the signature of the app's addons and updates.
- **SII_Decrypt** by TheLazyTomcat (https://github.com/TheLazyTomcat/SII_Decrypt), Mozilla Public License 2.0:
  `companion/scs_container.py` follows its description of the game's ScsC save container (the layout and the publicly
  known AES key, from `Source/SII_Decrypt_Decryptor.pas`), and credits it in its header. The file's pure-Python AES
  is a standard AES-256-CBC; the repository does not record any SII_Decrypt source being translated into it.

## Bundled with the compiled app

The compiled Framework (Nuitka, standalone) carries its own Python and the packages it imports. Each stays under its
own licence:
- **Python** (CPython), Python Software Foundation License Version 2; **Tcl/Tk** (through tkinter), the Tcl/Tk
  licence (BSD-style).
- **Pillow**, MIT-CMU (HPND) licence: the map's tiles, the radio logos.
- **truststore**, MIT: the system's certificate store for HTTPS.
- **pyminiaudio**, MIT, with the **miniaudio** library by David Reid (public domain / MIT No Attribution) and **cffi**
  (MIT): sound playback.
- **pythonnet** and **clr_loader**, MIT; **pywebview**, BSD-3-Clause: the app window (where the build includes them).
- **cryptography**, Apache-2.0 or BSD-3-Clause (it bundles OpenSSL, Apache-2.0): optional, only when installed on
  the build PC; without it the app uses its own AES code.

## Weather

- **Forecast and current weather:** MET Norway Locationforecast 2.0 (api.met.no).
  - Licence: Norwegian Licence for Open Government Data (NLOD) 2.0 / Creative Commons Attribution 4.0
    (https://api.met.no/doc/License).
  - "Based on data from MET Norway." Trucker Life turns the forecast into simulated game weather: rain, clouds and
    temperature on the game's clock, with gusts estimated where none are given.
- **Measured wind and weather alerts (US):** NOAA / National Weather Service, api.weather.gov. US government work,
  free to use; no endorsement implied.
- **Wind and temperature map layer:** NOAA GFS model output (public domain), read through the PacIOOS ERDDAP server
  (University of Hawai'i).
  - The wind is shown on the map only; it is not applied in the game yet.
- **Climate tables** (`companion/data/climate.json`, and the hourly timing model built on them,
  `companion/data/weather_hourly.json`): station climate normals 1991-2020, with values marked as estimates where
  the model adds its own.
  - US: NOAA National Centers for Environmental Information (NCEI), U.S. Climate Normals 1991-2020. US government
    work, public domain.
  - Canada: Environment and Climate Change Canada (ECCC), Canadian Climate Normals 1991-2020. Contains information
    licensed under the Open Government Licence - Canada.
  - The zones, the estimated parameters and the hourly timing model are Trucker Life's own; neither NOAA nor ECCC
    endorses them.

## Map

- **Base map:** OpenFreeMap © OpenMapTiles Data from OpenStreetMap. The map data is © OpenStreetMap contributors,
  under the Open Database Licence (https://www.openstreetmap.org/copyright); the tile schema is OpenMapTiles
  (https://openmaptiles.org). Vector tiles from tiles.openfreemap.org (https://openfreemap.org), drawn into pictures
  by the app on the player's PC and kept in a local cache.
- **Satellite base, borders and place names:** NASA GIBS (Blue Marble, Reference Features / Labels), with reference
  data from Esri, TomTom, Garmin, FAO, NOAA, USGS, © OpenStreetMap contributors and the GIS User Community.
- **Clouds:** NOAA GOES-East / GOES-West and JMA Himawari infrared imagery through NASA GIBS.
  - Europe and Africa: EUMETSAT Meteosat imagery through EUMETView. "Contains modified EUMETSAT Meteosat data."
- **Radar:**
  - NOAA NEXRAD composite through the Iowa Environmental Mesonet (Iowa State University);
  - the global radar from RainViewer (https://www.rainviewer.com), "Weather data by RainViewer".
- **Routes:** OSRM demo server (project-osrm.org) on OpenStreetMap data.
- **City positions** (`companion/data/city_coords.json`): the real-world coordinates of the cities, from GeoNames
  (https://www.geonames.org), Creative Commons Attribution 4.0. The climate zone of each city
  (`companion/data/city_zones.json`) is Trucker Life's own assignment.
- **Lake and river names** (`companion/web/common/water_names.json`): anchors derived from Natural Earth
  (naturalearthdata.com, public domain).
- All map credits are shown at the bottom of the map.

## Radio

- **Local stations list** (`companion/data/radio_stations.json`), compiled from:
  - US FCC CDBS engineering data, FCC Contours API and FCC Public Inspection File API. US government works, public
    domain.
  - Innovation, Science and Economic Development Canada broadcasting database. Contains information licensed under the
    Open Government Licence - Canada.
  - The Radio Browser community directory (radio-browser.info), for public stream addresses and genre tags.
- **The streams:** each station's own free public stream. The app plays them for the player only; it does not
  rebroadcast or store their audio.

## Sounds, voices and pictures

- **Footsteps and the cab:**
  - Recordings from Pixabay under the Pixabay Content License:
    - "Walking on concrete ver 2" by freeeverythingxx (268513);
    - "steps in frosten grass" (19864), "steps on snow" (30305), "walk wet" (86710), "walking1 gravel" (6133),
      "opening closing car truck vehicle door" (101969) and "seat belt unbuckle & buckling" (80281), all by
      freesound_community.
  - The other surfaces (gravel, grass, the metal step) are our own, synthesised.
- **The radio's click and end-of-scale beep** (`assets/needs/act_radio_click.wav`, `act_radio_beep.wav`): our own,
  synthesised by `tools/sounds/make_radio_sounds.py`, no samples.
- **The chime** (`assets/chime.wav`): where it came from is not recorded in the repository.
- **Voices made in-house** (Tachograph, CB, knock and the Base driver lines): text-to-speech renders made for
  Trucker Life with Vocalis, our own tool, on Qwen3-TTS 1.7B VoiceDesign (Apache License 2.0, no terms on its output).
  Every voice was designed from a written description of an invented character; none is cloned from a real person.
  The characters, the descriptions and the lines are Trucker Life's own. The set of tachograph announcements follows
  the events of Simple Tachograph by Knox_xss.
- **Driver voices (premium):** made with ElevenLabs on a paid creator plan, which grants commercial use of the output.
- The voices and their lines are Trucker Life's own assets (all rights reserved).
- **Inventory icons** (`assets/inventory/`): CC0 1.0, see `assets/inventory/LICENSE-CC0.md` (original artwork drawn
  with Python and Pillow; some icon sets are AI-generated, as that file says). The radial's radio icon
  (`assets/inventory/{flat,gamey,photo}/act_radio.png`) is not listed in that file: where it came from is not recorded.
- **Cards** (`assets/cards/`, not in the Framework build): CC0 1.0, see `assets/cards/LICENSE-CC0.txt` (images
  generated with OpenAI's image generation, as that file says).
- **The app's icon and logo:** Trucker Life's own; where the artwork came from is not recorded in the repository.

## Game plugins the app installs

The app downloads these from their authors' own GitHub releases, unmodified, and checks each file's SHA-256 before
installing it. Each stays under its own licence.

- **SCS Plugin Framework (SPF)** 1.2.7: https://github.com/TrackAndTruckDevs/SPF-Framework - under its own licence,
  see that repository (not checked from here).
- **MotionCab** 1.2.0 (GPL-3.0), the driver's head movement in the cab: https://github.com/aefly/motioncab
  - Its source code is available from that repository.
  - Trucker Life does not modify or include MotionCab's code; it installs the author's release as published.

Free addons. These are installed only when you switch them on in the Addons tab, and removed when you switch them off:

- **ets2-tire-wear** 0.3.2-beta by Rhaiderr (MIT): tyre wear, blowouts, a pull on the wheel.
  https://github.com/Rhaiderr/ets2-tire-wear
- **ets2-truck-dirt** 0.1.0-beta by Rhaiderr (MIT): dirt on the truck, the trailers and the cargo.
  https://github.com/Rhaiderr/ets2-truck-dirt
  - Both are Copyright (c) 2026 Rhaiderr under the MIT License. Their own notices name what is built into their
    DLLs: MinHook 1.3.4 (BSD-2-Clause, Tsuda Kageyu), the Hacker Disassembler Engine (BSD-2-Clause, Vyacheslav
    Patkov) and Dear ImGui (MIT, Omar Cornut).
  - The app keeps each project's LICENSE.txt and THIRD_PARTY_LICENSES.txt in its data folder (components/), next to
    the downloaded release.
