# Test fixtures

## spf_probe_schema2_fake_host.ndjson

Produced by the **real** `tools/spf-probe/probe_plugin.cpp` (wire schema 2),
compiled as a Linux shared object against SPF-Framework v1.2.3 headers and
driven by `tools/spf-probe/test/fake_host.cpp`, a fake SPF host that registers
the telemetry callbacks and fires synthetic data.

It proves the probe's JSON serialisation and the Python adapter agree. It is
**not** a capture from ATS: the values (truck `peterbilt.579`, a 250 $ fine,
a 9 h clock jump with rest timer reset, a ferry with quotes/backslash/unicode
in the port name, world unload/ready/reload) are synthetic.

Scripted sequence: connect -> truck constants -> 4 heartbeats of fuel rising
100 -> 340 L while parked -> idle -> player.fined -> job.delivered
(delivery_time 600) -> clock 1000 -> 1540 with rest.stop 120 -> 660 (sleep)
-> player.use.ferry -> clock 1540 -> 1840 (time skip, not sleep) ->
world_unloaded / world_ready / world_reload.

## ats160_real_info_scsc.sii

A real `info.sii` written by **ATS 1.60** with `uset g_save_format "2"`
(save "ADE test 2", 2026-09-30). It is an `ScsC` container whose payload is
plaintext `SiiNunit`. Used to prove that decoding works and that re-encoding an
unchanged payload with the original IV/HMAC reproduces the file byte for byte.

## ats160_real_sessions_excerpt.ndjson

Probe payloads (wire schema 2) captured from a real ATS 1.60 play session on
2026-09-30 with SPFProbe 0.2.0 (MinGW build):

- lines 1-120: session 1 start - connect, save load (`world_reload`,
  `world_ready` with game time/fuel/rest timer all 0, real values ~9 lines
  later). Must produce **no** sleep and **no** refuel.
- a reconnect marker, then 61 lines around a real sleep (game time
  7733 -> 7973, rest timer 719 -> 840) and one refuel stop (409 -> 833 L).
- a reconnect marker, then 11 lines around a real `job.delivered`
  (revenue 333, delivery_time 1615, distance 875 km).

Reconnect markers are the next window's first payload with `event` set to
`connected`, as a real reconnect snapshot carries current values.
