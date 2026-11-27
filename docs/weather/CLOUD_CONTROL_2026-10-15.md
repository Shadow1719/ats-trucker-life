# LIVE dry-overcast control — 0.62.9

This uses the installed probe 0.6.0 protocol 1. No SPF framework or DLL changes. The SDK describes the bad-weather profile container as normally overcast; requesting mode=bad, rain=0, thunder=0 is a two-state visual approximation, not a cloud texture/coverage setter. Texture setters in SPF 1.2.3 are stubs, so they are not used. Sky appearance depends on the active game's graphics/climate mods; readback confirms mode/rain, not actual cloud geometry.

## Inputs

- RainViewer remains the precipitation source at the projected truck coordinates. No radar coverage, stale radar or an unknown palette remains unknown, not dry.
- With `live_radar` and the new `live_clouds` setting enabled (default true), an Open-Meteo current cloud_cover request supplements radar at the same truck point. This is model-derived total cloud cover, not a measured percentage from the NASA display pixels. NASA GOES imagery and the model have different times/resolutions and may disagree.
- Fetch at most every five minutes, or every minute after moving >15 km. Reuse previous data only within 20 km, a 20-minute fetch age and 30-minute model-observation age (future tolerance five minutes). Invalid values and network failures never invent a cloud reading.
- Enter overcast at >=80%; remain overcast until <60%. If radar reports rain, radar intensity takes priority. Otherwise overcast sends bad/0/0; the non-overcast target remains nice. These thresholds are simulation choices, not a claim of continuous control over 0–100% cloudiness.
- If radar-based LIVE is disabled, the pre-existing Open-Meteo weather adapter is unchanged; this new cloud supplement is for radar-based LIVE.

## Controls

Existing apply/apply-live switches, single-player gate, capabilities, renewals, readback and release remain in force. Dry overcast requires both rain and thunder writing enabled and supported: it is refused rather than silently dropping either zero. The cloud display checkbox is independent of `live_clouds`: hiding map imagery does not change in-game weather control. Disable the new setting to retain radar-only mode selection.

## Validation

67 targeted Python tests pass, including cloud caching/location/freshness, hysteresis, invalid values, rain priority, dry-overcast protocol zeros and capability/setting gates. A real request at 39 N, 96 W returned cloud_cover=100 with a valid current model timestamp. No ATS sky/transition validation was performed; no claim of exact spatial agreement with NASA imagery.

Source: https://open-meteo.com/en/docs (`current=cloud_cover`, unix timestamps). Its free endpoint is for non-commercial use; product distribution should use an appropriate plan. The existing NASA/RainViewer display is independent.
