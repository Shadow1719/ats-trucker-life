# Addon: Live weather & map

<!-- GENERATED:BEGIN (tools/audit/addon_cards.py - do not edit by hand) -->
**Live weather & map** - id `weather`, tier `base`, removable

- card: `live_wx` - LIVE WEATHER AND RADAR MAP
- switch: `s.map_on` - turns 'live_wx' on/off
- card: `map_cover` - MAP COVERAGE
- card: `game_wx` - WEATHER IN THE GAME
- switch: `s.wx_apply` - turns 'game_wx' on/off
- card: `storm` - STORM LOOK
- switch: `s.wx_storm` - turns 'storm' on/off
- card: `wx_fog` - FOG AND MIST
- switch: `s.wx_fog` - turns 'wx_fog' on/off
- card: `alerts` - WEATHER ALERTS
- switch: `s.alert_on` - turns 'alerts' on/off
- card: `daylight` - DAYLIGHT AND SEASON
- switch: `s.daylight_mod` - turns 'daylight' on/off
- card: `season` - SEASON HINT
- switch: `s.season_hint` - turns 'season' on/off
- file: `live_ui`
- file: `sun_glare`
- file: `live_weather`
- file: `game_weather`
- file: `game_weather_ui`
- file: `weather`
- file: `weather_fusion`
- file: `radar_weather`
- file: `cloud_weather`
- file: `wx_alerts`
- file: `temp_profile`
- file: `map_view`
- file: `geo`
- file: `wind_grid`
- file: `wind_ui`
- file: `daylight_ui`
- file: `daylight_mod`
- file: `season_ui`
- mixin: `live_ui.LiveMixin`
- mixin: `game_weather_ui.GameWeatherMixin`
- mixin: `wind_ui.WindMixin`
- mixin: `daylight_ui.DaylightMixin`
- mixin: `season_ui.SeasonMixin`
- core: `WEATHER`
<!-- GENERATED:END -->

## What it does
Live weather at the truck's real-world position (MET Norway since 0.74.25.26; US measured wind from NWS), applied in game; the app map + cab phone map (OpenFreeMap vector tiles drawn by ofm_tiles.py, radar clouds GOES/GIBS, temperature, wind arrows, NWS alerts); fog; real-life daylight; storm skies; season. Public channel addon.

## Confirmed in game (the maintainer)
- the LIVE light through the climate API (0.74.23.13, CHANGELOG)

## Open bugs
- no rain under a radar cloud: cause = live weather was log-only; fixed 0.79.2 (apply_live on) - NOT confirmed
- map arrow a few hundred metres off: pin centring fixed 0.80.0 - NOT confirmed
- 'Low sun ahead' in the dark: glare used 21 June instead of the real-day mod's date; fixed 0.79.2 - NOT confirmed
- big-map offset near Edmonton (old, open)
- 2026-11-10 sky "jumps" ("verifica si vremea. inca mai are jump-uri"): the weather mode stayed nice all session; every
  jump was a sky-variation swap by the Skies addon (see docs/addons/skies.md). Core part here: the weather hold now
  sets its transition length (wx_transition_min, 45 game min) once when the hold starts, so the game's own transitions
  (climate borders, after a load / skip) blend slowly too; SKY fade no longer resets it to 5 min. NOT confirmed

## Decisions
- 2026-11-06: live weather in game ON by default ("Also in LIVE mode")
- public channel = this addon + Local radio only; no announcement before his "da"
(full list: docs/DECISIONS.md)

## Removed (why)
(the refresh adds every item that leaves this addon; replace the placeholder with the real reason)

## Notes
Memory: weather-model-plan, map-tiles-openfreemap. Season restored to this addon in 0.80.0 (season_ui.py).
