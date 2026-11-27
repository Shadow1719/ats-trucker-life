# Addons in Trucker Life Base

the maintainer, 2026-11-02: "for dev, an addon we put in Base and test new features with; to test production we switch the
dev addon off in the app". One app on the PC (Base). The Dev addon is the first addon, and the first user of the
addon machinery that the paid addons will use too.

## Packages

A `.tladdon` file is a zip:

- `addon.json` is the manifest: `format` 1, `id`, `name`, `version`, `kind`, `description`, `run` (for an "app"
  addon) and `files`, which maps every file to its SHA-256;
- `addon.sig` is an Ed25519 signature over the bytes of `addon.json`, in hex. Our key:
  - the public half is in `companion/addon_keys.py`;
  - the private seed is in `C:\ade\keys\tl_addon_ed25519.seed`, backed up at
    `\\192.0.2.1\cloud\trucker-life-keys\` and never in git;
- `payload/<files>`.

`companion/ed25519.py` is RFC 8032's reference code (BSD) in plain Python, so no package is needed. It verifies a
signature in about 7 ms.

## Installing (`companion/addons.py`)

**Before anything is unpacked**, the installer checks:
- the signature;
- that every listed file stays inside the addon folder;
- that the package holds nothing the manifest does not list.

**Then:**
- every file is unpacked into `<data>/addons/.<id>.new` and checked against its SHA-256;
- only a complete, matching copy replaces `<data>/addons/<id>`.

`<data>/addons/state.json` holds which addons are on. At each start, Base lists only the addons whose manifest
signature still checks out.

## The Dev addon ("app" kind)

- `tools/deploy/build_dev_addon.py` builds it from a **published** test build:
  - its `app.zip`;
  - the app's own Python, `runtime/` from `tools/installer/build_installer.py`, tested with the app;
  - the build's full core as `app/companion/core/TruckerLifeCore.dll`.
  The output is `C:\ade\addons-out\TruckerLife_Dev_<version>.tladdon`, copied to `\\192.0.2.1\AI\trucker-life\installers\`.
- **Turning it on:** in the Base Addons tab, use "Install an addon from a file", switch the addon on, then "Restart
  now". From then on, `base_main` hands over at start: Base starts `runtime\TruckerLife.exe -m companion.ade desktop`
  from the addon folder and closes. The environment carries `TL_BASE_EXE` and `TL_BASE_DATA`.
- **Data:** the dev app keeps its own data, `%LOCALAPPDATA%\ATSDriverExpenses`. Base keeps its own,
  `TruckerLifeBase`. Turning the addon off gives the plain Base a player gets, with its own settings.
- **Updates:** the dev app updates itself from the test channel inside the addon folder, as before. The manifest's
  signature stays valid; the files it lists change with the updates.
- **The core:** each app puts its own core into the game, only with ATS closed (`core_swap.py`):
  - Base puts in its TL_BASE core;
  - the dev app takes back the core that was kept when Base took over. Only on a PC without a kept core does it use
    the one in its package. A dev core already in the game is never replaced.
- **Start with ATS:** in addon mode, `autostart.txt` names Base's EXE, which hands over while the addon is on.
- **Back to Base:** in the dev app, use Settings > General > Dev addon > "Switch to Base (production)". This switches
  the addon off and starts Base.

## The Addons tab: the whole catalog (the maintainer 2026-11-02: "every addon visible - install the free ones, buy the paid ones")

`companion/addon_catalog.py` lists every addon of docs/MODULAR_BASE.md "The addon catalog", in the tab's order:
- **Free, installable now** (`companion/free_addons.py`):
  - **Brakes & weight**: our brakes on the physics in use (`physics_ui.py`);
  - **Tyre wear**: Rhaiderr's ets2-tire-wear 0.3.2-beta (MIT);
  - **Truck dirt**: Rhaiderr's ets2-truck-dirt 0.1.0-beta (MIT).

  The two plugins come from their GitHub releases, pinned by SHA-256 and unmodified, into
  `<game>\bin\win_x64\plugins`, only with ATS closed. Their `.ini` is never overwritten once it is there. Switched
  off, their files leave the game. `trucker_life_free_addons.json` there records what we put in.

  Their source was reviewed before pinning: no network, no processes, no registry; system DLLs only (dinput8,
  d3dcompiler_47); MinHook hooks on D3D11/DXGI and one observe-only hook on the game's action dispatcher (dirt).
- **Free, coming**: Real Economy, Hours & Logbook, Light & visuals, Skies & tornadoes, Sleep anywhere, Game mods,
  Save editor & new profile. Shown greyed with "Coming soon".
- **Paid**: Driver's needs & Cab life, Mechanical problems, CB Radio, Law & Road. "Buy · soon" until the shop and
  the licences exist; the prices are not set yet.

## Updates (the maintainer 2026-11-02: "auto-updates for Base and the free addons - seamless for the player")

- **Base** updates itself from its GitHub releases (`updater.PUBLIC_REPO`), and only from a release **signed with our
  key**:
  - `release.json` holds the names and SHA-256 of `compiled.zip` and of the assets zip;
  - `release.sig` is Ed25519 over it (`companion/release_manifest.py`).

  The app checks the signature and then the hashes. It stages the new folder next to the running one, and the swap
  script (`compiled_update.py`) exchanges them after the app closes and starts the new one. Assets are downloaded
  only when their hash changed. An unsigned or wrongly signed release is never installed, so even someone holding
  the GitHub account cannot push code to the players.
- **Making a release:** `python tools/deploy/build_base_release.py --version <x>` stamps the version and the assets
  hash into the compiled folder, then writes the four files plus the installer into `C:\ade\base-release\<x>\`. It
  prints the `gh release create` command; that is run only with the maintainer's OK.
- **Tested end to end (2026-11-03, sandbox):** an installed 0.74.25 found the signed 0.74.26.1, staged 697 files and
  the assets, swapped its folder and started the new EXE (`tl_version.txt` = 0.74.26.1).
- **The free addons** follow Base. Their version is pinned in `free_addons.PLUGINS`, so a Base update with a new pin
  reinstalls them by itself, with ATS closed (`FreePlugins.todo` sees "old"). The brakes rebuild themselves when the
  physics in use changes.

## Still to come

- Addons that plug into Base's own process (the paid ones), compiled. The open problem is the parts of Python that
  Nuitka leaves out of Base.
- The shop, licences and automatic download (docs/PATREON_PLAN* and the server plan) replace "install from a file".
