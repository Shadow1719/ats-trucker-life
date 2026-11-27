# Game weather through SPF: protocol, SPF calls, limits, tests

App 0.61.0, probe 0.6.0, SPF Framework **v1.2.3** headers. This matches the SPF installed on the PC (`framework.log`
reports 1.2.3). The public 1.2.5 release was not used.

## Status

| Part | State |
|---|---|
| App controller, protocol, validation, CB schedule (`companion/game_weather.py`) | implemented, tested automatically (26 tests in `companion/test_game_weather.py`) |
| App wiring, settings, Restore defaults (`companion/game_weather_ui.py`, `live_ui.py`, web settings) | implemented, tested automatically (wiring tests with a fake probe state) |
| Probe weather control (`tools/spf-probe/weather_control.hpp`) | implemented, tested automatically on the host: `tools/spf-probe/test/test_weather_control.cpp` with a fake `SPF_Climate_API`, built with g++ on Linux. This is a test binary only, not the probe. |
| Probe wiring (`probe_plugin.cpp`: WEATHER / WEATHER_RELEASE, `weather_api`, lease, disconnect, world reload) | Built and installed on a test PC on 2026-10-15: MSVC Release x64, SPF v1.2.3 headers. 38 weather Python tests and the C++ fake-SPF test pass on Windows. See [local build record](LOCAL_BUILD_2026-10-15.md). Native loading and behaviour in ATS remain untested. |
| Behaviour in ATS (transitions, readback, restore, natural cycle) | **needs the ATS test** (list below). Nothing here is validated in game. |

LIVE: the provider interface (`LiveProvider`) and an adapter for the free Open-Meteo reading the map already uses
(`OpenMeteoProvider`) are wired. LIVE writes only with **Apply to the game** + **Also in LIVE mode** (both off by
default). No Azure / MSN integration: it would need credentials and a check of the service terms.

Since app 0.62.0, radar-driven LIVE is available and selected by default: see
[latest-only radar and game-hour shading](RADAR_LIVE_2026-10-15.md). Disable `live_radar` for the
original Open-Meteo provider. The wire protocol and probe 0.6.0 remain unchanged.

## Architecture

```
LOCAL: WeatherModel.at(zone, date, hour) ─┐
       WeatherSchedule (events the CB      ├─ local_target ─┐
       announced, reserved first) ─────────┘                │
LIVE:  LiveProvider.current(place) ─ from_live ─────────────┼─► WeatherController ─► WEATHER line ─► probe ─► SPF
OFF:   WEATHER_RELEASE, then nothing ───────────────────────┘     (one source at a time)
                         ▲                                   ▲
       readback: world.weather_bad / world.rain   ack: weather_result {id, ok, reason}
```

The controller keeps four things apart:

- **desired**: what the source wants now.
- **sent**: the request id and the time it went out.
- **ack**: the probe's `weather_result` for that id.
- **observed**: the telemetry read back after it.

The SPF setters are `void`, so an ack only means the calls were made on the game thread. The state becomes
**confirmed** only when the readback matches (mode, and rain within ±0.1). If it does not match within 180 s, the
state becomes **not_confirmed**.

Never every frame:
- at most one change every 20 s;
- a rain change below 0.1 is not sent;
- the same weather is not sent again, except to renew the lease (every lease/3).

A jump of ≥ 60 game minutes (sleep, SKIP) re-evaluates at once, past the rate limit.

## Protocol (proto 1)

TCP 127.0.0.1:37651, one command per line, like TRAFFIC and SKIP. The verb, one space, then a flat JSON object.
Lines are at most 512 bytes.

```
WEATHER {"v":1,"id":"w123-4","src":"local","mode":"bad","rain":0.8,"thunder":1,"instant":false,"lease_s":120}
WEATHER_RELEASE {"v":1,"id":"w123-5","reason":"source_off"}
```

**WEATHER fields:**

| field | type | rules |
|---|---|---|
| `v` | int | must be 1 |
| `id` | string | `[A-Za-z0-9_.:-]{1,64}`, echoed back in the answer |
| `src` | string | `local` / `live`; a lease held by the other source is refused (`owner_busy`) |
| `mode` | string | `nice` / `bad` (SPF WeatherMode 0 / 1) |
| `rain` | number / null / absent | 0–1, the game's `rain_intensity`; null or absent = leave the game's value (restores ours) |
| `thunder` | number / null / absent | 0–1, the thunderstorm probability; null or absent = leave the game's value |
| `instant` | bool | true = switch at once; false = the game's own transition |
| `lease_s` | int | 10–600 **real seconds**; without a renewal the probe lets go and restores |
| `transition_game_min` | int 1-70 / absent | probe 0.8.69+ (cap `transition`): CL_SetTransitionDuration before a non-instant mode switch (game minutes; 70 max - SPF overflows above 71) |

**Validation:**
- Strict: unknown fields, duplicate keys, nesting, escapes, non-ASCII, numbers that are not finite or out of range,
  and trailing garbage are all refused.
- The command is refused **as a whole**, never applied in part.
- The reasons are the same strings in Python (`validate`) and C++ (`parse_weather`): `json`, `number`, `duplicate`,
  `too_long`, `unknown_field`, `proto`, `id`, `src`, `mode`, `rain`, `thunder`, `instant`, `lease_s`,
  `transition_unsupported`.

**Answer**, the event `weather_result`:

```
{"event":"weather_result","event_data":{"id":"w123-4","ok":true,"reason":"applied","proto":1}, ...}
```

| reason | meaning |
|---|---|
| ok: `applied`, `released`, `not_holding` | the request was carried out |
| refusals (`ok:false`) | `multiplayer`, `mp_unknown`, `no_api`, `spf_not_ready`, `owner_busy`, `cap_rain`, `cap_thunder`, or a parse reason (its `id` is `""`) |
| notices (`ok:false`, the id of the lease) | the probe let go on its own: `lease_expired`, `disconnect`, `world_reload`, `multiplayer` |

**Capabilities.** Every state message of probe 0.6.0+ carries:

```
"weather_api":{"proto":1,"caps":["mode","rain","thunder"],"ready":true,"owner":"local","id":"w123-4",
               "lease_left":95,"reasserts":2,"restore_pending":20,"skipped_restores":0}
```

`caps` lists only what the SPF function pointers offer.

A probe that sends no `weather_api` in 5 state messages is an old probe. The app shows "the probe needs the update
(0.6.0)" once and sends nothing more until the probe reconnects: no retry loop. The old probe would only log the
unknown verb anyway.

**Multiplayer.** `WEATHER` and `WEATHER_RELEASE` are in the app's `WRITE_VERBS`, so they are not sent unless the
probe reported single player. The probe refuses them again on the game thread with the existing kill-switch: unknown
counts as multiplayer.

## SPF functions used (read in the v1.2.3 source, `src/Data/GameData/ClimateService.cpp`)

| call | used for | note |
|---|---|---|
| `CL_IsReady` | before any read or write | false while the world loads; a true → false edge = the saved values are dropped |
| `CL_GetWeatherMode`, `CL_GetNextWeatherMode` | readback and re-assert | |
| `CL_SetWeatherMode(mode, instant)` | nice / bad | calls the game's own switch; only when the next mode differs (or `instant` and the current mode differs) |
| `CL_GetCurrentClimateName` | the key of the saved values | |
| `CL_GetActiveSunProfileIndex`, `CL_GetNextSunProfileIndex`, `CL_GetSunProfileCount(true)` | which bad-container profiles to write | |
| `GetRainIntensityCount / GetRainIntensityByIndex / SetRainIntensityByIndex` | rain | profile = `{index, isBad=true}`, every variation (cap 32); macro names without the `CL_` prefix |
| `CL_GetThunderstormProbability / CL_SetThunderstormProbability` | storms | environment profile, has a getter → restorable; SPF clamps it to 0–1 and calls UpdateEnvironment |
| `GetBlendedRainIntensity` | already read by the probe (world.rain) | the readback |

**Not used, and why:**

- **`CL_SetBadWeatherFactor`.**
  - It writes a global factor and then calls the weather switch with `instant = 1`.
  - For any value strictly between 0 and 1 it **flips** the current mode (`curMode == 0 ? 1 : 0`).
  - So it is not an intensity setter. `GetRemainingBadWeatherTime` depends on it: it is the game's own cycle.
- **`CL_SetTransitionDuration`.**
  - It stores `minutes * 60000 * 1000` in a `uint32` at a global address, which overflows above 71 minutes.
  - There is no getter, so the game's value could not be restored.
  - Proto 1 uses only `instant` true / false; `transition_game_min` is reserved and refused.
- **`SetBlended*`.** It extrapolates both profiles towards a min / max, which is harder to restore exactly. The per-slot
  writes above restore exactly.
- **Not touched in this stage:**
  - `CL_SetDayInYear` and `CL_SetSummerTime` (daylight has its own mechanism, `daylight_mod.py`, so there are never
    two writers);
  - `CL_SetClimate`;
  - colours and textures (texture setters are stubs in 1.2.3);
  - temperature, fog, snow, lightning intensity, wind type and cloud shadows.

**Kept out of the claims:**
- Snow visuals are not snow on the road or grip.
- Cloud-shadow speed is not wind on the truck.

Rain values: the game's `def/climate/default/bad.sii` has 10 variations per sun profile, with `rain_intensity` from
0.14 to 0.93; SPF's own climate window uses a 0–1 slider. The app's kind → intensity table is a game parameter choice:

| weather | rain |
|---|---|
| rain | 0.45 |
| heavy rain | 0.8 |
| storm | 0.75 |
| heavy storm | 0.95 |

LIVE maps the precipitation of the last hour to an intensity:

| precipitation (last hour) | rain |
|---|---|
| < 0.5 mm | 0.3 |
| < 2.5 mm | 0.5 |
| < 7.5 mm | 0.75 |
| more | 0.95 |

The LIVE table is not a measured relation.

## Order of the calls, restore and lifecycle (probe, game thread)

1. **Apply.**
   - All checks come first, so a refusal writes nothing.
   - Then the profile values: rain into the bad-container slots, or put ours back when `rain` is absent.
   - Then the thunder probability.
   - Then `CL_SetWeatherMode`.
   - The original of every slot is saved before the first write, keyed by (climate, sun profile, variation).
2. **Hold** (once a second while the lease runs).
   - A new sun profile or variation gets saved, then written.
   - When the game's own cycle sets a different next mode, the mode is re-asserted, at most every 10 s (counted in
     `reasserts`).
3. **Release**, on any of these: `WEATHER_RELEASE`, the end of the lease, the app disconnecting, or OFF in the app.
   - Re-asserting stops.
   - Every saved slot of the current climate is written back, **only if it still holds the value we wrote**. Otherwise
     something else changed it: it is left alone and counted in `skipped_restores`.
   - Slots of another climate stay pending and are put back when that climate is current again.
   - The mode is **not** forced back: the game's own nice / bad cycle continues from the mode it is in.
4. **World reload.** SPF's world-reload callback, or `CL_IsReady` going false, drops every saved value **without
   writing**: the old world's values are never written over a new world. The lease ends with the notice
   `world_reload`.
5. **Multiplayer while holding.** The lease ends and the saved values are dropped. No write of any kind.

**Limits, to verify in game.** Exact restore is not promised.

- If ATS reloads climate data while the world stays loaded, we lose that slot's original. We then keep its new value
  as the original, which is right for the game but cannot be checked here.
- A climate change during a release leaves that climate's slots altered until it is current again, or until the world
  reloads.
- The game's own timer (`GetRemainingBadWeatherTime`) is not reset by us. After a release the game may switch soon, or
  keep the current mode for a while.

## CB

**LOCAL.**
- The line is made **only from a reserved event**: `WeatherSchedule.reserve(...)` first; if it is refused, nothing is
  said.
- The CB prefers an event the climate model already has coming (basis `model`).
- Otherwise, if allowed, it makes a 30–120 minute shower or snow event (basis `cb`). This happens only in a month with
  rain, and in proportion to the month's wet-day share.
- Each event has a zone, a start, a duration and an intensity.
- Future events are kept apart from the weather observed now.

**Rules:**

| situation | what happens |
|---|---|
| The truck is in the zone during the window | The event drives the game weather. |
| The truck left the zone (route change) | `missed`: it happened there, not in the game. |
| The event ended while sleeping | `missed` / `done`, never replayed. |
| Still running after the sleep | Applies for the rest of its window. |
| Source changed to LIVE / OFF | Every planned event is `cancelled`. |

**LIVE.**
- The CB only says what is observed, as an observation. A forecast line says it is a forecast.
- It never writes the weather and cannot reserve events: `reserve` refuses with `not_local`.

## Settings

Settings > Economy mod > Live weather and radar map > the game-weather block, and the same switches on the Weather
page in v6 / v7. Everything has Restore defaults.

| setting | default |
|---|---|
| Apply to the game | off |
| Also in LIVE mode | off |
| Rain intensity | on |
| Thunderstorm chance | on |
| Switch at once | off |
| Lease | 120 s |
| At most one change every | 20 s |
| Smallest rain change | 0.1 |
| CB announces the weather | on |
| CB may make a shower | on |
| CB weather talk every | 10 min |
| CB weather chance | 35 % |

## Automatic tests

- **Python:** `companion/test_game_weather.py` covers:
  - protocol round trip and strict validation;
  - capabilities;
  - dedupe, rate limit and lease renewal;
  - old probe (no retry) and SPF not ready;
  - multiplayer, and apply off;
  - ack ≠ confirmation, readback confirm / not confirmed, and refusals without hammering;
  - disconnect and OFF release;
  - LIVE / LOCAL never overlapping, and LIVE writes gated;
  - sleep jump;
  - model / live normalization;
  - schedule rules, an announced event driving LOCAL, route change / sleep / mode change;
  - LIVE CB lines;
  - wiring with a fake probe state: nothing written by default, LOCAL writes, old probe, OFF releases, every CB line
    has its reserved event.
- **C++ (host, fake SPF):** `tools/spf-probe/test/test_weather_control.cpp` covers:
  - strict parse and its refusal reasons;
  - no write on refusals (multiplayer, unknown multiplayer, not ready, no API, missing rain cap);
  - apply writes only the active and next bad profiles;
  - `owner_busy`, mode re-assert, a new profile while holding;
  - release restoring only unchanged slots;
  - no re-assert after release;
  - lease expiry, disconnect, multiplayer while holding, `CL_IsReady` edge, world-reload callback;
  - climate change with deferred restore.

  Build the test:

  ```
  g++ -std=c++20 -I<SPF>/include -I<SPF>/include/SPF/SPF_API tools/spf-probe/test/test_weather_control.cpp
  ```

## For the local session (Claude local, SPF SDK v1.2.3)

1. **Build** the probe (`tools/spf-probe`, CMake, SPF tag v1.2.3), version 0.6.0. The new header is
   `weather_control.hpp`. Do not touch `phone_anchor_draft.hpp` or `bump_detector.hpp`.
2. **Install** it like the previous probe.

## In-game tests (ATS, single player)

1. **The block appears.** With the app connected, the status shows `weather_api` and "waiting" (Apply off). The log
   has no `weather refused`.
2. **Apply on, LOCAL, a dry hour.**
   - Expect `sent` → `applied` → `confirmed` (nice).
   - Force a rainy target: a `cb` test, or a date or zone with rain.
   - Watch the transition. Note how long it takes with `instant` off and with it on.
3. **Rain intensity.** At 0.45 and 0.95, check that the rain looks different and that `world.rain` follows. Check that
   a sun-profile change (dawn / dusk) keeps it.
4. **Thunder.** A storm target gives lightning; `CL_GetThunderstormProbability` is put back after OFF.
5. **The natural cycle.** Hold bad weather past `GetRemainingBadWeatherTime`: `reasserts` grows and the weather stays
   bad. After OFF the game's own cycle continues (note when it switches).
6. **OFF.** `restore_pending` falls to 0 and `skipped_restores` stays 0. Optionally compare the SPF climate window's
   rain values with the ones before Apply.
7. **Leaving without release.**
   - Close the app: after the disconnect the probe restores (`weather` lines in SPFProbe.log).
   - With the app frozen, the lease runs out after 120 s.
8. **World reload.** Load another profile or save while holding: the log shows "saved values dropped" and nothing is
   written.
9. **Multiplayer.** Convoy: no WEATHER is sent; a forced line is refused with `multiplayer`.
10. **Sleep.** Sleep 8 h with LOCAL: the weather is re-evaluated at once after waking. A CB event that ended during
    the sleep is not played.
11. **Old probe.** Run the app with probe 0.5.15: one "needs the probe update" message, nothing more.
