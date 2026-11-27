# Trucker Life

A companion for American Truck Simulator: a driver's life around the truck - expenses and a ledger, hours of service
and a tachograph, needs (sleep, food, coffee), a CB radio full of voices, live weather and skies, traffic by the hour,
walking around the truck and the yard, refuelling on foot, a phone drawn in the cab, and more.

**Status: no longer developed.** The project is released as it is, free, under the GPL-3.0, so anyone can use it, learn
from it, fix it or carry it on. Issues and pull requests are welcome, but there is no maintainer schedule.
The last build was 0.83.0 (core 0.9.75), made for ATS 1.61 / 1.62. There is no guaranteed response to issues or pull requests.

## What is here

- `companion/` - the app (Python): the host, the settings, every addon (the formerly paid ones too: needs, mechanical,
  CB, law), the web pages, the data, the sounds and the pictures.
- `tools/spf-probe/` - the in-game core (C++, a plugin for the SPF framework; `TruckerLifeCore.dll`).
- `tools/look-plugin/` - the graphics plugin (`TruckerLifeLook.dll`).
- `tools/reshade-addon/` - the ReShade addon and its shaders.
- `tools/` - the build and packaging scripts; `docs/` - design notes, addon cards, protocols.

## Building

- App: Python 3.12+, `run.bat` runs it from source; the Windows builds use Nuitka (`tools/deploy/build_base_nuitka.bat`).
  This is a source release. The legacy Base build scripts produce the old Base edition; use the full source tree
  to run the complete application. A new full Windows installer is not included or verified by this source release.
- The generated `companion/data/cabin_catalog.json` is excluded: it contains definitions extracted from a local
  game and mod installation. Before running the application or the cabin-detection tests, generate a local copy:
  `python tools/scs-defs/extract_cabins.py --game "C:/path/to/American Truck Simulator"`.
  Do not commit the generated catalog. Optional `--mods` and `--workshop` arguments read your own installed mods.
- Tests: after generating the local catalog, run `python tools/run_tests.py`. This loads the tests as members of
  the `companion` namespace package, including tests that use relative imports.
- Core: Visual Studio 2022 (MSVC, x64) + CMake against the SPF framework headers
  (https://github.com/TrackAndTruckDevs/SPF-Framework, Apache-2.0); see `tools/spf-probe/CMakeLists.txt`.
- Game versions: the core reads the game's memory at addresses found per game build (per-build tables in the core);
  a new ATS version needs its rows added before those features work again.
- Signing: addons and updates are checked against a public Ed25519 key in the app. The private keys are not here:
  to ship your own builds, generate your own pair and replace the public key.
- The update and licence server is not part of this release; the app keeps working without it.

## Store and support

The paid-addon store is closed. All formerly paid addon source modules are included here and run from the full
source checkout without purchasing an addon. The original 0.83.0 code still contains legacy store, licence and
Patreon membership interfaces; these do not grant new benefits or constitute an offer to sell anything.
Patreon tiers are optional donations only, with no early access, LAB access, discounts or other promised benefits.

## Assets in this source distribution

Third-party assets retain their own licences. Original sound recordings used during development are excluded from
`tools/sfx/sources/`; the app's processed sounds remain where their notices identify them. The flat-tyre rolling
sound is replaced by the project's own procedural synthesis (`tools/sfx/make_tyre.py`) because the development
recording's provenance was incomplete. This replacement is a packaging change to the original 0.83.0 snapshot.

## Licence

GPL-3.0 (LICENSE). Files from other projects keep their own licence - their header and THIRD_PARTY_NOTICES.md /
docs/BASE_THIRD_PARTY_NOTICES.md (CityHash64 MIT, the RFC 8032 Ed25519 code BSD-3-Clause, SII_Decrypt's layout
MPL-2.0, the SPF headers Apache-2.0, the ReShade headers BSD-3-Clause; sounds and pictures as listed there).

Not affiliated with or endorsed by SCS Software. American Truck Simulator is a trademark of SCS Software.
