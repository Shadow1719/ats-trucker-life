# Roadmap

## POC-001 — Bidirectional integration

Prove:

ATS -> DLL -> companion

and:

companion -> DLL -> ATS

Success criteria:

- stable connection
- live telemetry visible in companion
- command sent from companion reaches the ATS-side component
- no gameplay instability

## POC-002 — Truck configuration

Detect sleeper/daycab reliably from telemetry or accessible vehicle data.

## POC-003 — Map extraction

Build a reproducible map-data extraction pipeline and inspect real ATS map entities.

## POC-004 — POI classification

Classify accommodation and driver-service locations.

## POC-005 — Spatial lookup

Given telemetry position, return nearby relevant POIs efficiently.

## POC-006 — Expense engine

Food, fuel-station purchases, shower, hotel/motel and configurable random pools.

## POC-007 — Save manager

Safe money deduction with backups, validation and transaction/audit log.

## POC-008 — Notifications

Native ATS UI if supported; otherwise a reliable overlay fallback.

## POC-009 — Sleep restriction

Only after the control path has been proven.

## POC-010 — Integrated alpha

End-to-end daycab/sleeper scenarios.
