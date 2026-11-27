# SPF capability inventory (2026-10-09)

Checked against the SPF Framework headers: **v1.2.3** (installed, what SPFProbe is built on) and **v1.2.5** (latest
upstream tag, 2026-10-03). Between them only three API files changed: Environment (VFS mount list), KeyBinds (+8 lines)
and Sound (a full FMOD API). Everything else is identical.

Legend: **game** = seen working in ATS by the user; **probe** = used by SPFProbe, contract-tested only (fake host);
**API** = in the headers, never used by us.

## Read

| What | Where | Status |
|---|---|---|
| SCS telemetry: speed, rpm, gear, odometer, fuel, range, consumption, temps, pressures, lights, brakes, cruise, input | Telemetry | game |
| Job constants/data, gameplay events (delivered, cancelled, fined, toll, refuel, ferry/train) | Telemetry | game |
| Game time, next rest stop, paused | Telemetry | game |
| Wear: engine, transmission, cabin, chassis, wheels; trailer body/chassis/wheels; cargo damage | Telemetry (`SPF_TruckData`, trailers) | probe (fields read, wear not used by the app yet) |
| Truck constants: tank/AdBlue capacity, gear count + ratios, differential, rpm limit, shifter type/slots, wheel geometry | Telemetry (`SPF_TruckConstants`, gearbox constants) | API |
| Per-wheel substance index + the game's substance list (surface type) | Telemetry (`substance`, `substances[]`) | API |
| Live bank money | Hooks: `Reflection_GetAttributeOffset("bank", …)` + memory scan | game |
| Weather: mode, bad-weather factor, rain, temperature, sun, climate profile, thunderstorm probability | Climate | probe |
| World: day of week, game day/week, simulation time, paused, cities (name, country, position, population, **price coef**, time zone) | GameWorld | probe (cities, day) |
| AI traffic: handles, id, speed, acceleration, target speed, lane speed, patience, safety, speed limit | Vehicle | probe (speed only) |
| Camera: current camera, interior seat/head/roll/FOV, every camera type's settings, debug camera, hovered/selected object | Camera | game (seat, head, roll, FOV) |
| Environment: **multiplayer status (None/Convoy/TruckersMP)**, game version, profile name/path, mods dir, renderer, VR | Environment | probe 0.5.9 (multiplayer) |
| **VFS mount list** (every mounted archive: base, DLC, mods, in load order) | Environment, **1.2.5 only** | API |
| Game log lines (e.g. "Handled action (Weigh check)") | GameLog | game |
| Key binds (our actions, rebindable in the SPF menu) | KeyBinds | game |
| FMOD: buses, VCAs, global params, events, live instances, banks, sound refs | Sound, **1.2.5 only** | API |
| Any reflected attribute of an engine object (class + attribute name → offset) | Hooks: `Reflection_*` | game (bank only) |
| Player unit: driving_time, last_sleep_time, since break, on break | Hooks: economy → player (read-only finder) | probe 0.5.9 (offline only) |
| Truck paint job colors (base, mask r/g/b) of my_truck / assigned_truck / quick-job truck, confirmed against the save by the app | Hooks: player → vehicle.accessories → vehicle_paint_job_accessory (read-only) | probe 0.5.12 (offline only) |
| Interior head turn limits + azimuth overrides (logged for calibration) | Camera | probe 0.5.11 (offline only) |

## Write

| What | Where | Status |
|---|---|---|
| Bank money (`CHARGE`: compare-and-set + readback) | Hooks: memory write at the reflected offset | game |
| Console command (only `g_traffic <0-10>` is whitelisted) | GameConsole | game |
| Clock forward (`SKIP`) | GameWorld `GW_SetSimulationTime` | probe |
| Interior camera seat offset, roll, head rotation | Camera | game |
| ImGui overlay (phone, toasts, the phone in the cab) | UI | game |
| Weather, sun, climate, bad-weather factor | Climate `CL_Set*` | API |
| City price coef, population, time zone, position; global time warp; pause; engine halt | GameWorld `GW_Set*` | API |
| Every camera type's settings, free/debug camera | Camera `Cam_Set*` | API |
| Play own FMOD events/banks, override game sounds (volume, pitch, 3D, replace a sound ref), mute/pause buses | Sound, **1.2.5 only** | API |
| Mount our own folder into the game VFS (`/spf/<plugin>`) | Environment `Env_VfsMount`, **1.2.5 only** | API |
| Paint `mask_r_color` and any other reflected attribute | Hooks: reflection + memory write | specced, each needs its own finder + one test with restore (T4 not done) |
| Virtual input device (buttons, axes) | VirtInput | API, **never used** (house rule: no input) |
| Function hooks (pattern scan, vtables, detours) | Hooks `Hook_*` | API, tier 2: report + approval first |

## Not possible / not allowed

- Console money: `money` does not exist in 1.60.
- Dashboard screen values: there is no API for them.
- Per-station fuel price: the game only defines it per state. `GW_SetCityPriceCoef` exists, but what it scales in game is unverified.
- Save-only data on quick jobs.
- Writing a save while playing. The save editor stays offline.
- Input / controlling the truck (VirtInput exists; we never use it).
- Any write in multiplayer. Probe 0.5.9 and app 0.38 block them; fail closed.

## Worth a look later (new or unused)

- **VFS mount list (1.2.5):** the exact DLC and mods active in this session, live. The economy mod could follow the
  session's real DLC set instead of what is installed on disk.
- **FMOD (1.2.5):** CB and driver lines played through the game's own audio (in-cab 3D, the game's volume sliders,
  pause with the game) instead of Windows audio.
- **City price coef (GameWorld):** a candidate for regional prices. What it affects in game is unknown; read-only first.
- **Wheel substance:** dirt/mud for the AO dirt idea (§5 of the brief): gravel/mud time would drive dirt progression.
- **Debug camera hovered object:** might help identify prefabs (motels, truck stops) in game for the sleep-spot research.

## Upgrading to SPF 1.2.5

Not needed for anything built so far. Worth it only for the VFS list or FMOD. Its release targets the current game (1.61);
whether it runs on 1.60.1.8 is untested. Test it alone, with a backup of the 1.2.3 `plugins` folder, before building on it.
