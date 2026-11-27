# Modular Base + addons (plan, 2026-11-02)

the maintainer 2026-11-02:
- First public Base = **the tachograph** (warnings + voice, no fines - added later the same day), **live weather** (app + game), **live radio** (+ keys, the radial with ONLY the radio), **cabin
  walk** (MotionCab), **on-foot walk** (get out / [F] Get in only - no pre-trip, sleep, sit, laptop, shop, flats ...).
  No phone in the game.
- "I don't want them only switched off - Base must hold code ONLY for these 4 features, so a decompile shows nothing else."
- "Everything modular and working even when something is missing. Base holds the base; the rest are addons on it."

- "The tacho voices and ALL the sounds ship inside the app. Base gives everything at once. Premium = addons on a server
  with licence verification." (supersedes the no-server Patreon plan)

## Today (why it needs work)

- `desktop_ui.DesktopApp` = 37 mixins + ~4,400 lines; needs, tacho, CB, shop, ledger ... are written inline in its
  poll (`_update_tacho` calls 20 feature ticks). Importing it imports everything.
- The Nuitka build uses `--include-package=companion`: all ~400 modules go in, used or not.
- The core (`TruckerLifeCore.dll`) compiles every header into one DLL; its strings (commands, prompts) are readable.
- Settings come from one big `settings_schema.features` list.

## The target

```
 Base host (always)                         modules (each optional, each self-contained)
 ----------------------------------         ---------------------------------------------
 process, single instance, log              weather    live weather, radar, alerts, game weather   [Base]
 settings store + schema assembly           radio      local radio, keys, 3D speaker               [Base]
 the core / SPF link, MP kill-switch        cabwalk    MotionCab install + its cabin walk          [Base]
 SPF + core + components install            walk       get out / walk / [F] Get in                 [Base]
 updates, keys, i18n, toasts                radial     the radial ring (items come from modules)   [Base]
 the window (web UI) + its pages            needs, tacho, cb, shop, inspection, flats ...      [addons / dev]
 poll loop = registered hooks only         tacho      hours of service: warnings + voice (no fines)  [Base]
                                            promo      Patreon / Discord / YouTube: card + pop-ups [Base]
```

A module is a folder/file that **registers** itself; the host never names a module:

```python
MODULE = Module(
    id="radio", tier="base",
    features=(...settings_schema.Feature...),   # its Settings cards
    defaults={...},                             # its settings.json defaults
    strings={...},                              # its i18n
    mixin=RadioMixin,                           # its methods on the app
    init="_radio_init", polls=(("radio", "_radio_tick")), keys=(...),
    radial=(("radio", ...), ("radio_next", ...), ("radio_prev", ...)),  # what it adds to the ring
    core=("RADIO", "SND"),                      # core command families it needs
)
```

- The host imports the modules it **finds** (`modules/*.py` present in the build); a missing one = its cards, keys,
  ring items and polls are simply absent. Nothing else breaks (rule: no module imports another module directly - only
  through the host's services: settings, log, toast, core link, game data).
- Dev build = host + every module. Base build = host + the Base modules. An addon later = its modules dropped in.

## The promo module (the maintainer 2026-11-02: "Base must also have the 'ads' for Patreon, Discord, YouTube - pop-ups too")

- A card in the app (Home / About): the three links, always there.
- Pop-ups in the app window, never in the middle of driving: the first start (welcome), then now and then - after a
  drive ends (parked / game closed), at most one per N hours of play, the text rotating from a set (no fixed line
  repeated - variety rule). Each pop-up: the link button + "Later".
- The links live in one data file (`promo.json`) so they change without a code change. **Needed from the maintainer: the
  three URLs.**
- Addons later: the pop-up can name what the addon adds (only from the addon's own module, so Base never names it).

## The addon catalog (the maintainer 2026-11-02)

Everything outside Base ships as an addon, a separate signed file installed from the Addons tab. Free addons are
addons too, so Base stays lean. Rule: every paid addon works on its own on top of Base; where two touch (tacho fines
and Law & Road), each works without the other.

| | What it holds |
|---|---|
| **Base** (built in) | live weather + the map (wind / temperature), the radio, the tachograph (warnings and voices, no fines), MotionCab cab walk, on-foot walk, the radial (radio only), promo, the Addons tab; **the integrations with other mods, on by default** (the graphics plugin card, engine smoke): announced as "works with X and Y", with the limits their closed design puts on us said openly |
| **Free addons** | the phone in the cab (the platform the paid addons put their apps on); the save editor (+ new profile); sleep anywhere (only once the after-sleep crash is confirmed fixed in game); skies and tornadoes (1.1 GB, an optional download); the auto-generated game mods that need no paid addon (rain, parking, traffic, light); **Hours & Logbook**: duty status, dock waits, yard scenes, full parking lots, the v7 Logbook look; **Real Economy**: live expenses, the pump, insurance, loyalty, the ledger and driver record, the bank, the market, the economy mod (the maintainer: free like the weather and the radio); **Light & visuals**: volumetric light, daylight, seasons, the ReShade integration (live light; tired eyes when Driver's needs is there) |
| **Testers only** | the debug tools (reorganised), given to testers on Discord - never public |
| **Paid: Driver's needs & Cab life** | needs and the driver's lines about them, inventory, the truck-stop shop, the cab kitchen, supplies, the driver's condition, tired eyes |
| **Paid: Mechanical problems** | flat tyres and the spare, wear and the workshop, engine smoke, grip, the pre-trip walk-around inspection |
| **Paid: CB Radio** | the CB, its voices, road rage, weather reports |
| **Paid: Law & Road** | police stops and the knock at the window, roadside inspections, the scales, overweight, fines (the tacho's too) |

Later, paid: a graphics DLL of our own (like Snowymoon's) - the ReShade integration stays free.

Fleet is out for now: nothing of it exists yet, and a locked tab only raises hopes (the maintainer). It comes back when there
is something to ship.

Buying: one-time, owned for life (no subscription). Patreon's API cannot see Shop purchases, so a shop with licence
keys plus a small server of ours: the in-app Buy button carries the install id, and the shop's webhook turns it into a
licence. Then the app downloads, verifies, decrypts, installs and activates the addon by itself; updates come the same
way; "Restore purchases" by e-mail. Never a GitHub token inside the app.

## The Base build

1. **Entry point** `companion/base_main.py` -> the host with the Base modules.
2. **Nuitka** from that entry point **without** `--include-package=companion`: only the modules it reaches are compiled.
3. **Allowlist check** (`tools/deploy/base_manifest.py`): the build report (`report.xml`) lists every compiled module;
   anything not on the Base list fails the build (e.g. `companion.shop_ui`, `companion.knock`).
4. **Leak scan**: the built folder (.pyd/.dll/data) searched for words of features not in Base ("Shop", "knock",
   "pretrip", "flat tyre", "fridge", ...) - any hit is reported.
5. **Data**: every Base asset INSIDE the install (no content-pack download): radio logos, step / door / belt sounds,
   the tacho voices (~50 MB), the map pages. Nothing of the other modules (no driver / CB voices, shop doors, skies).

## Base next to dev on the same PC (the maintainer: "I can install it even when the dev version is installed, right?")

- Its own install folder and its own data folder (`TruckerLifeBase`): settings, logs, state never shared with dev.
- One app at a time: the same single-instance lock, so dev and Base never run together.
- The game holds one core: whichever app starts puts ITS core (Base or dev) and its components into the game's plugin
  folder - only while ATS is closed (as `spf_components` does today); the replaced one is kept as `.bak` and comes back
  when the other app starts. Our generated mods (dev) are left alone by Base: Base never builds or deletes them.
- Uninstalling one never touches the other.

## The core

Built 2026-11-02 (core 0.9.47 source): `cmake -DTL_BASE=ON` (`tools/deploy/build_base_core.bat`, its own build
folder `build-base`) - 1.0 MB against dev's 1.7 MB. The dev core preprocesses to the same code as before (only blank
lines differ - checked with `cl /EP`), so dev is not changed by it.

- Out of the Base core: the light passes (render pass, live light, live tone, live climate), the render inventory, the
  shop window + shop doors, Fleet, the sleep dial, police lights, the pump terminal, the scene dialogue, the laptop page,
  the phone's driver / CB / wallet pages. `base_stubs.hpp` holds their names doing nothing (their commands are read and
  dropped) - none of their code.
- In it: link + MP gate, walk (WALK, footsteps, door, Get in), the cab stand / cab points (kitchen.hpp: Get out / Get
  up need them), inspect.hpp (the door prompt lives there), the inventory window file (the radial's icons and the cab
  points' pop-up look come from it), HOLD, weather, radio 3D (SND), the radial, keys, the research reads (tyre / fuel /
  world / physics) and the phone: the drawn phone with home + map (the maintainer 2026-11-02: "the drawn phone can stay"), the
  vent phone's screen code (screen_stream.hpp, smoke texture with it) for when it works.
- Fake host: Base and dev load / activate / unload with the same output. Not run in the game yet.

## Phases

| # | What | Dev app changes? |
|---|------|------------------|
| 1 | Module contract + registry; schema / defaults / strings assembled from registered modules | no (dev registers all) |
| 2 | Base host extracted from `DesktopApp` (settings, log, toasts, core link, poll of hooks, window, updates, keys) | no |
| 3 | The 7 Base modules: weather, radio, cabwalk, walk (split out of duty / kitchen), radial (ring from modules), tacho, promo | small (walk moves) |
| 4 | `base_main.py`, Nuitka Base build, allowlist + leak scan | no |
| 5 | Core `TL_BASE` | no |
| 6 | A Base test run in game (the maintainer), then the release | - |
| later | The dev app rebuilt as host + all modules, one mixin at a time (each becomes an addon module) | yes, gradual |

### Done (2026-11-02, branch `dev`, every step with the full suite green)

- Settings buttons, helpers, stores, cards and apply hooks split per addon (`actions_<group>.py`, loaded by name).
- The snapshot's needs / money / duty sections registered by their addons; the calendar's market and the price panels
  load Real Economy by name; the Core session reads the game, its expense side is `expense_pipeline.py` (by name).
- Reading the game (`game_files.py`), the version (`ade.py`, commands in `cli.py`) and small helpers (`ui_util.py`)
  out of the feature modules.
- `host.py` = `AppHost` (the app + Base's mixins, no addon import); `desktop_ui.DesktopApp` = AppHost + every addon
  (851 methods checked: same resolution as before); `base_app.BaseApp` + `base_main.py` (data in `TruckerLifeBase`).
- `tools/deploy/base_build.py`: a folder with only what `base_main` reaches - 79 modules, 5.8 MB (the interim build
  was 515 MB with everything hidden) - and it stops on any addon module (`NEVER`) or stray file. Ran 40 s with a fake
  game: every page clean.

- Step 2q: both tacho voices inside the Base build (assets/tacho_voices, unpacked from the data pack); the v6 page
  without Fleet's files; `base_launcher.py` + `tools/deploy/build_base_nuitka.bat` compile the stripped folder:
  `TruckerLifeBase.exe`, 156 MB (dev compiled: 647 MB), no .py inside; started on a source checkout, pages clean.
- Step 2r: the phone in Base (the maintainer 2026-11-02): `actions_phone` reaches no addon (needs / duty / ledger / loyalty /
  the phone in your hand by name); Base module "phone" = cards phone, phone_cab (screen / cab - the vent phone once it
  works), phone_notes (tacho, region, weather, texts); the banners no longer held off. HOLD now reaches the core in
  Base too (it is sent with the phone's config).
- The core `TL_BASE` (above).

- Base next to dev: `core_swap.py` - the app that starts puts its own core into the game (ATS closed; `BaseApp` ships
  its TL_BASE core in `companion/core`, `DesktopApp` takes its kept one back); the replaced core waits in
  plugin-backup as `TruckerLifeCore.<owner>.dll`, `core_owner.json` says whose core is in (none = dev's). Tried on
  a source checkout's game folder: Base in, dev back, byte-identical.
- The Base installer: `tools/installer/TruckerLifeBase.iss` + `build_base_installer.py` - the compiled folder only
  (refused if a .py is inside), `%LOCALAPPDATA%\Programs\Trucker Life Base`, its own AppId and data; the credits
  page before installing; uninstall runs `TruckerLifeBase.exe --release-core`.

- Full cycle on a source checkout with the real installer (2026-11-02): silent install -> TruckerLifeBase.exe starts, its core
  in the game, autostart.txt on the Base EXE -> silent uninstall -> the dev core back (same SHA-256), the dev
  autostart back, Base's data kept. Installer on the NAS: `\\192.0.2.1\AI\trucker-life\installers\`.

Still open: the integrations (the graphics plugin card - clean on its own, but its card sits in `actions_mods` next to the
engine smoke, which needs the mod generator); the dev app on the maintainer's PC learns the swap with its next update (until
then uninstalling Base gives its core back); the maintainer's in-game test of the installed Base; then the GitHub release with
his OK.
