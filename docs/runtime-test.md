# Runtime test

This is the first PC test. It is intentionally observation-only.

## 1. TruckTel

Build/install TruckTel for ATS using its documented Windows build instructions.

Do not enable semantical inputs for this first session.

TruckTel must be listening on its local HTTP/WebSocket endpoint. Default: http://127.0.0.1:8080

## 2. Companion

From the repository:

    python -m venv .venv
    .venv\Scripts\activate
    pip install -r companion\requirements.txt
    python companion\sniffer.py

The companion prints the telemetry and event WebSocket URLs.

## 3. Drive normally

Do not deliberately try to trigger every possible action. We want a realistic session.

For a useful first capture:
- load a save
- drive normally for 10–30 minutes
- refuel once
- use a rest/sleep location once
- open the map
- accept/change/finish a job if convenient
- use a toll/ferry only if encountered naturally

Stop the sniffer after exiting ATS.

## 4. Result

The session directory contains:
- session.json
- telemetry.ndjson
- events.ndjson
- summary.json
- errors.log

Compress the session directory and provide it for analysis.

## Safety

The discovery companion does not send input commands and does not access or modify save files.
