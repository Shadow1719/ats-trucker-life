# Telemetry Sniffer POC

We will not write a new low-level SCS DLL for the first runtime probe.

Research found TruckTel, an existing ATS/ETS2 plugin that bridges the SCS Telemetry SDK to local HTTP/WebSocket APIs and also implements the SCS Input API, including semantical input. It can expose telemetry channels, configuration data and gameplay events, and can send supported input back to the game.

This is ideal for discovery: observe a real ATS session before committing to our own plugin implementation.

## Capture

The sniffer connects to the local TruckTel WebSocket bridge and records:
- full telemetry delta stream
- gameplay events
- key/type inventory
- connection errors
- session metadata

Sniff mode never sends input and never touches ATS save files.

The first session should include normal driving, one refuel, one rest/sleep, map/menu use, job changes, and naturally encountered toll/ferry events.

## Output

Each session:
- session.json
- telemetry.ndjson
- events.ndjson
- summary.json
- errors.log

Raw frame data can be large, so session rotation/compression can be added after the first discovery run.

## Important

TruckTel documents that it can request all known telemetry channels and stream them through its WebSocket API. Its event WebSocket provides gameplay events. Its semantical input API is bidirectional, but only a subset of game mixes are supported, so Sleep must be discovered rather than assumed.

ATS 1.60 introduced an expanded rest mechanic with separate Rest State and Mandatory Break values. ATS 1.61 is in Open Beta as of September 2026. The recorder must therefore capture the actual game/API version reported at runtime.
