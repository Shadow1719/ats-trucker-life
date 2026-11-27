# Architecture

## High-level

ATS
|
+-- SCS Telemetry / plugin DLL
|       |
|       +-- live telemetry
|       +-- game events
|       +-- control/input path (to be proven)
|
+-- .scs content/mod
|
+-- save files
|
v
Companion
|
+-- Telemetry adapter
+-- Command/IPC layer
+-- Truck classifier
+-- Map/POI database
+-- Spatial lookup
+-- Expense engine
+-- Save manager
+-- Notification/UI bridge
+-- Audit log

## Responsibilities

### Telemetry DLL

Small, deterministic bridge to ATS. It should not contain business rules.

### Companion

The companion is the brain:

- decides whether a daycab may sleep
- identifies relevant POIs
- calculates expenses
- keeps an expense ledger
- coordinates save updates
- sends commands to the ATS bridge

### Map database

Offline/cacheable representation of useful ATS locations:

- hotel
- motel
- truck stop
- fuel station
- restaurant/food
- shower
- other driver services

### Save manager

Owns money changes and backups. It must be conservative and recoverable.

## Example

Daycab + rest requested:

Telemetry -> companion
-> truck has no sleeper
-> spatial lookup finds motel within configured radius
-> companion calculates hotel price
-> command/control layer allows Sleep if possible
-> after confirmed sleep, expense is committed
-> notification shown

No suitable accommodation:

Telemetry -> companion
-> daycab
-> no qualifying POI
-> command/control layer blocks Sleep if technically possible

Sleeper:

Telemetry -> companion
-> sleeper present
-> no accommodation lookup
-> normal Sleep

## IPC

The preferred local IPC mechanism should be selected during POC-001. Candidate approaches include named pipes, localhost sockets, shared memory, or another mechanism that keeps the DLL/companion boundary simple and robust.

Do not introduce a network dependency for a purely local application unless there is a concrete reason.
