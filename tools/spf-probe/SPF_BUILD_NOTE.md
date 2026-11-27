# Real SPF Probe build

> **0.6.0 (weather):** `weather_control.hpp` + WEATHER / WEATHER_RELEASE in `probe_plugin.cpp`. Build against SPF
> v1.2.3; protocol, SPF calls, limits and the in-game test list: `docs/weather/SPF_WEATHER_PROTOCOL.md`. Host test:
> `test/test_weather_control.cpp` (fake SPF, no game).

This branch is reserved for the native SPF Framework probe. The implementation must use TrackAndTruckDevs/SPF-Framework C API and emit read-only telemetry to localhost TCP 127.0.0.1:37651.

## Plugin-disabled-by-default fix (2026-09-24)

**Reported symptom:** after installing `spf-framework.dll` + `spfAssets` + `spfPlugins\SPFProbe\SPFProbe.dll`, SPF discovers the plugin but never calls `OnActivated` on it, so no TCP connection ever reaches the dashboard, until a user manually enables it in SPF's Plugin Manager.

**Reported root cause** (relayed from a source read of SPF Framework v1.2.3 — see caveat below): `ConfigService::ReconcilePluginStates()` initializes a newly-discovered plugin's entry in `spfAssets\config\framework_settings.json` as `settings.plugin_states.<name>.enabled = false`, and `PluginManager::InitializePlugins()` only calls `LoadPlugin(name)` (and therefore only ever reaches `OnActivated`) when that flag is `true`.

**Fix implemented:** `install_spf_probe.ps1` now patches `framework_settings.json` immediately after installing `spfAssets`, idempotently setting `settings.plugin_states.SPFProbe.enabled = true` while merging into (not overwriting) the rest of the file, and keeps a one-time `.bak` backup of the original. No manual Plugin Manager step should be needed after running the installer.

**Honest caveat — read before trusting this blindly:** this sandbox still has no network access to the real `TrackAndTruckDevs/SPF-Framework` repository or its released `spfAssets` package, so the exact JSON path/shape above has not been independently verified here, only implemented defensively: if `framework_settings.json` doesn't exist yet, or doesn't parse as JSON, or doesn't have the expected shape, the installer **warns and leaves the file untouched** rather than guessing further or corrupting it (see `Enable-SpfProbePlugin` in `install_spf_probe.ps1`).

**One structural possibility this can't rule out from here:** if `framework_settings.json` is only *generated* the first time ATS actually launches SPF (rather than shipped inside the `spfAssets` package itself), the installer's pre-seed will find no file to patch on a first-ever install, and the plugin will still start disabled after that first launch. If that happens: close ATS, re-run `install_spf_probe.ps1` (it will now find the freshly-generated file and patch it), then relaunch ATS. `SPFProbe.log` (see below) will make it clear which case actually happened.

**Also added — SPFProbe.log**, written by the plugin itself next to `SPFProbe.dll` using plain C file I/O (no dependency on any SPF logging API, since that surface is equally unverified here): records `OnLoad`, `OnActivated` (including *why* it stopped early if `core_api`/`core_api->telemetry`/`Tel_GetContext` come back null), telemetry callback registration, TCP connect/reconnect/send-failure, and `OnUnload`. If the log file never appears at all, SPF never loaded the DLL (a discovery problem, not an activation problem) — that distinction is exactly what was previously invisible from the dashboard's `DISCONNECTED` state alone.

**Not done in this round (and why):** this sandbox has no Windows toolchain, no real SPF-Framework headers, and no verified access to trigger/inspect this repository's own GitHub Actions runs (`gh run`/`gh workflow run` against `Shadow1719/ats-driver-expenses` both require interactive approval unavailable here) — same restriction reported throughout this issue's history. The existing `build-spf-probe.yml` workflow (`windows-latest`, clones the real SPF-Framework repo at CMake-configure time, has real network access) is what actually builds and packages this fix; it needs to be run — via merge to `dev`/`codex/spf-probe-real-20260924`, or manually via **Actions → Build SPF Probe → Run workflow**, selecting this branch — before the resulting `SPFProbe-TestPackage-windows-x64` artifact can be downloaded and tested. No artifact was built or inspected by Claude in this round.


## Release-candidate test build

Built from dev after the SPFProbe auto-enable and diagnostics fix (2026-09-24). The next artifact must be the package used for the functional ATS runtime test.
