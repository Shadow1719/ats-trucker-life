# Trucker Life Framework - architecture

Trucker Life is a companion app for American Truck Simulator. The **Framework** is the app itself; every feature is an
**addon** on top of it. This repository holds the Framework and the free addons. The in-game part (the Trucker Life
Core, a game plugin) is a separate binary and is not in this repository.

## The Framework

`companion/host.py` - `AppHost` (`base_app.BaseApp` in the compiled build) - is:
- the window and its web pages (`companion/web`);
- the 1 s poll of the game's state;
- the tachograph's clock (`tachograph.py`), which other addons count on;
- the settings (`settings_schema.py`, `settings_store.py`);
- the link to the in-game core and its install / swap;
- the keys;
- the updates;
- the Addons tab;
- the radial menu;
- the promo links.

`AppHost` holds no feature's code. Every call into a feature goes through `hasattr`, so the host runs with any addon
missing.

## The free addons

Each is a `Module` in `companion/modules.py` with `removable=True`:

| id | name | mixins |
|---|---|---|
| weather | Live weather & map | LiveMixin, GameWeatherMixin, WindMixin |
| radio | Local radio | RadioMixin |
| walk | Walking on foot | CabDoorMixin |
| phone | Phone | PhoneActionsMixin |
| physics | Brakes & weight | PhysicsMixin |
| gamesettings | Realistic game settings | GameSettingsMixin |
| tacho | Tachograph | TachoMixin |

In this repository each addon's own modules sit under `addons/<id>/companion/`; the Framework's under `companion/`.

Game plugins the Framework installs from their authors' own releases (`free_addons.py`, `spf_components.py`) are shown
as free addons too: see `THIRD_PARTY_NOTICES.md`.

## How an addon runs (`companion/feature_addons.py`)

At start, `base_main.app_class`:
1. `prepare(data)` collects the addon folders that check out - the user's own in `<data>/addons/<id>` and the bundled
   ones in `<app>/addons/<id>`. A folder checks out when the Ed25519 signature of its `addon.json` verifies against
   the key in `addon_keys.py` **and** every listed file matches its SHA-256. Each such folder's `companion/` is added
   to a finder at the end of `sys.meta_path`, so its modules import as `companion.<name>`; a module already in the app
   wins.
2. The addons that are present, switched on (`state.json` "features"; missing = on) and have what they `require`
   become `modules.ACTIVE`. The Settings, the radial and the build tiers follow it.
3. `compose(BaseApp, ACTIVE)` builds the app class from the host and the active addons' mixins. An addon whose mixins
   do not import is left out whole, and the activity log says why.

Switching an addon off or on (the Addons tab) applies at the next start. A switched-off addon is absent, not locked:
its settings keep their values. The core is told at each game connection what is off (`Module.core_off`).

## Strings

`companion/i18n.py` here is the English table of the keys this tree uses, generated from the full table by
`tools/deploy/i18n_cut.py`. A module that brings its own texts adds them with `i18n.register({...})`; a key with no
text shows as the key itself.

## The game's files

`companion/game_files.py` reads the installed game's archives (HashFS through `tools/scs-defs/hashfs.py`, or ZIP)
on the player's PC. Nothing taken from the game is shipped: for example the city -> state table
(`companion/city_table.py`) is built from the player's own game files at the first start and kept in the data folder.

## Building

1. `tools/deploy/base_build.py` writes the Framework's sources (only the modules `base_main` reaches), each addon's
   own sources (its mixins' import closure minus the Framework's) and `externals.txt` (every outside module they
   import). It stops when a module of a closed addon is reached, or when two addons would ship the same module (that
   module then belongs in the Framework).
2. Nuitka compiles the Framework as a standalone program, with every external included.
3. Each addon module is compiled as an extension module named `companion.<name>`; its manifest is signed and the
   folder goes to `<dist>/addons/<id>/`.

## Licence

The Framework and the free addons: Mozilla Public License 2.0 (`LICENSE`). Files that came from other projects keep
their own licence, named in their header (`SPDX-License-Identifier`) and in `THIRD_PARTY_NOTICES.md`.
