# Cab detection research — 2026-09-24

## New evidence

The supplied search results lead to a stronger conclusion than the original telemetry-only assessment.

SCS explicitly models the player truck as separate mandatory **cabin** and **chassis** accessories. The official modding documentation states that player truck definitions contain mandatory fallback rules for chassis and cabin, and that the vehicle accessory model can point to accessory_cabin_data and accessory_chassis_data. The actual cabin definitions live under `/def/vehicle/truck/<brand.model>/cabin/` and chassis definitions under `/def/vehicle/truck/<brand.model>/chassis/`.

This means ATS necessarily has enough internal vehicle-definition state to distinguish the selected cabin/chassis configuration. The remaining question is the best public runtime path for reading the player's currently selected accessory.

## What telemetry does and does not expose

TruckTel/SCS telemetry exposes:
- truck.id
- truck.brand_id
- truck.name
- truck.wear.cabin
- truck.wear.chassis
- world placement and other live truck state

The standard telemetry reference does not expose a direct truck.cab_type, truck.sleeper, or current cabin/chassis accessory path.

Therefore a pure telemetry-only detector should not be assumed to exist.

## Better detection strategy

Use a layered detector:
1. Plugin/runtime state if the SCS plugin can expose the active cabin/chassis accessory.
2. Current truck/save state if the player's truck configuration contains the active vehicle_accessory entries.
3. Vehicle definition lookup using truck model + active cabin/chassis paths.
4. Cache the normalized result as SLEEPER, DAYCAB, or UNKNOWN.

Do not infer from wheelbase, fuel capacity, model appearance, or truck.cabin.position. Those may correlate with cab type but are not authoritative.

## Why the supplied community results matter

The SCS forum thread on cab/sleeper features explicitly frames the desired gameplay distinction as sleeper-equipped trucks being able to sleep anywhere and day-cab users needing hotel stops. Community discussions also confirm the current vanilla game allows sleep in day cabs, which is the exact gap this project is intended to change.

This is useful as behavioral confirmation, but it does not prove an API field exists.

## Current conclusion

The daycab/sleeper detector is probably not a hard blocker anymore.

The likely blocker is selecting the cleanest public place to read the player's currently attached cabin/chassis accessory.

The next offline task is to inspect ATS save structures and/or SCS plugin SDK interfaces for active vehicle_accessory entries, then make the runtime adapter feed the existing SleepCapability enum.

## Sources
- https://modding.scssoft.com/wiki/Documentation/Engine/Game_data/Player_trucks_definitions
- https://modding.scssoft.com/wiki/Documentation/Engine/Units/vehicle_accessory
- https://modding.scssoft.com/wiki/Documentation/Engine/Units/accessory_cabin_data
- https://modding.scssoft.com/wiki/Documentation/Engine/Units/accessory_chassis_data
- https://forum.scssoft.com/viewtopic.php?t=312870
- https://steamcommunity.com/app/270880/discussions/0/144512942757246983
- https://www.reddit.com/r/trucksim/comments/186s8qb/
## Architecture decision

The runtime SCS configuration is the preferred source of truth.

Do not make fuel capacity or save inspection the primary cab detector:
- save state is incomplete for Quick Jobs because the active Quick Job truck does not have to be the player's owned truck;
- fuel capacity is useful corroborating evidence but is not semantically equivalent to sleeper/daycab;
- the game already knows the active vehicle configuration, so the clean target is to consume that runtime configuration if the telemetry/plugin path exposes the relevant active cabin/chassis entries.

Priority:
1. SCS runtime configuration / active vehicle configuration -> authoritative source when proven exposed.
2. Vehicle-definition lookup from the active cabin/chassis paths -> normalization layer.
3. Fuel capacity -> optional diagnostic/cross-check only.
4. Save inspection -> fallback for owned-truck startup/recovery only, never required for normal runtime classification.
5. UNKNOWN -> fail closed.

Quick Jobs must work without reading the owned-truck save.

Important implementation constraint: TruckTel documentation confirms that SCS configuration data is exposed to the plugin, but we have not yet observed a concrete runtime key containing the active cabin/chassis vehicle_accessory.data_path. Do not invent such a key. Keep a runtime configuration enumerator and use actual captured keys as evidence when ATS is available again.