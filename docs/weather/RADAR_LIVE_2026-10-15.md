# Live radar and game-hour map shading — 0.62.0

Implemented on a test PC, 2026-10-15. Python app change only: no SPF rebuild/install, framework change or automatic enabling of weather writes.

## Latest image, not historical playback

RainViewer metadata is checked by one background app worker at most once per 60 real seconds. Only the newest fresh `radar.past` entry is selected, sorted by `time`, with a validated HTTPS host and path. Production paths can be opaque hashes, not numeric timestamps. The renderer receives that exact frame in the app snapshot; it no longer independently fetches an animation history or advances through frames every 700 ms. Play/animation controls are removed, and old saved `map_anim=true` is ignored.

The map does not redraw unchanged snapshots. Moving the truck, panning/zooming, a layer/lighting change, an alert refresh, or a new frame are actual changes. A new radar image is loaded in a detached layer and replaces the previous layer only after every requested visible tile has loaded; failure keeps the previous image and its original timestamp. The displayed age is updated once/minute without downloading unchanged tiles. The map uses 512-pixel tiles at one lower tile zoom to reduce request count on large displays; requests never exceed zoom 7. Universal Blue, no smoothing and no snow recolouring are used for both the renderer and the point sample.

NOAA/IEM remains a map-only alternative when radar-driven LIVE is disabled. It uses only the latest product, not historical frames. Its polling slot is not presented as a measured observation timestamp; the UI explicitly says that time is unavailable. There is no silent provider substitution for game weather.

NASA GIBS cloud imagery uses the published `Time/Default` of the GOES East/West Band13 layers from WMTS capabilities, checked once per ten minutes. The former guessed `now - 50 minutes` timestamp is removed. The cloud button tooltip shows the published time. Satellite and radar are separate observations and may have different publication delays; the last known satellite frame is retained if metadata cannot be refreshed.

## Radar drives LIVE rain

New setting **LIVE rain follows the latest radar** (`live_radar`, default true) chooses the radar point reader instead of the existing city-based Open-Meteo reader. Disabling it keeps Open-Meteo available. Enabling it uses RainViewer for both the map and the point reading. The existing `wx_apply` and `wx_apply_live` remain independent, off-by-default gates: this feature does not enable either setting.

The raw `truck.world.placement` x/z telemetry is converted through the ATS spherical Lambert projection (parallels 33/45, origin 39/-96 and the game's axis factors). The marker and radar sample use those projected coordinates instead of snapping to the nearest city. This is **an estimated correspondence**: compressed/reworked roads and map mods can disagree with geographic reality. It is not surveyed road GPS. City names remain labels only. Without coordinates, point weather is unknown; there is no city fallback disguised as exact positioning.

The background worker samples the point at most every five real seconds. Metadata is cached, coverage tiles and radar tiles use a bounded 24-image memory cache, and the published colour table is loaded once per app instance. Movement within an already-cached tile/frame does not download the tile again. No continent-wide scan or bulk download is performed.

First the provider's coverage mask is checked. Covered transparent radar pixels mean no echo. Missing coverage, failed HTTP/PNG, unknown palette colour, invalid coordinates or a radar frame older than 30 minutes mean **unknown**, not clear. Samples older than 20 seconds or over 5 km from the current projected position are rejected while the worker catches up (teleports/load). A lost desired reading releases a held weather lease rather than issuing a fabricated clear-weather command.

The dBZ colour is looked up in RainViewer's published Universal Blue table. The following is a **simulation mapping**, not a measured conversion to road rain or mm/h:

| Reflectivity | ATS target rain intensity |
|---|---|
| Below 15 dBZ / no echo | nice, 0 |
| 15–24 dBZ | bad, 0.25 |
| 25–34 dBZ | bad, 0.5 |
| 35–44 dBZ | bad, 0.75 |
| 45+ dBZ | bad, 0.95 |

Reflectivity alone does not establish lightning, hail or surface precipitation type. This reader controls rain only; it does not infer thunder from bright colours or promise physical snow/ice. CB in LIVE remains an observer and never reserves/modifies weather. The existing controller still enforces deduplication, 20-second change limits, lease renewal, single-player checks and readback confirmation. LOCAL/CB scheduling stays independent of this provider.

## Game-hour night map

New setting **Darken the map at night in game** (`map_night_auto`, default true). The telemetry clock, not the PC clock, selects night at 20:00–06:00. Unknown clock = no forced night overlay. This is an explicit fixed clock interval, not an astronomical sunrise/sunset calculation. Base-map brightness is reduced and satellite clouds are dimmed; radar colours, route lines, alert polygons and pins are not darkened. The app theme stays independent. Disable the setting to retain the selected map appearance at all hours.

## Verification

- Python unit tests: radar freshness/metadata validation, coverage, PNG palette sampling, cached movement, unknown/stale data, teleport/age rejection, releasing a weather lease on lost input, projection reference points and night boundaries; plus existing weather, window and UI-server tests.
- JavaScript regression tests: unchanged frames do not redraw; new frames redraw once; failed replacement tiles retain the previous image/time; successful tiles swap together.
- Live RainViewer request at 39 N, 96 W returned a valid coverage/palette sample (25–31 dBZ across two successive frames during the check). This is a provider check, not an ATS gameplay test.
- Live NASA capabilities returned both GOES published times.
- Projection samples independently compared with the installed truckermudgeon/proj4 implementation at two non-origin coordinates; agreement to seven decimal places. That validates the mathematics, not geographic alignment of every modded road.

Actual weather writing, transitions and marker alignment still need an ATS drive with the user-selected apply switches. No claim of exact entry into a real-world shower at an exact road metre is made. RainViewer's `time` is a frame-generation time for a composite whose source observations may be older; it is not an instantaneous sensor reading or a future forecast.

## Sources

- [RainViewer Weather Maps API](https://www.rainviewer.com/api/weather-maps-api.html): frames, coverage mask, tile parameters and timestamp meaning.
- [RainViewer API transition](https://www.rainviewer.com/api/transition-faq.html): personal/educational API, Universal Blue only, maximum zoom 7, no future radar and rate limit. No claim that these terms authorize commercial distribution.
- [Universal Blue colour documentation](https://www.rainviewer.com/api/color-schemes.html) and [published CSV](https://www.rainviewer.com/files/rainviewer_api_colors_table.csv).
- [NASA GIBS WMTS capabilities](https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/1.0.0/WMTSCapabilities.xml): satellite layer defaults.
- Local read-only reference: `C:\ade\work\maps\maps-main\packages\libs\map\projections.ts`, projection constants and independent proj4 comparison. Nothing in `C:\ade` was modified.
