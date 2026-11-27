#!/usr/bin/env python3
"""Probe wire-contract test: real probe code + fake SPF host + Python adapter.

Usage: run_fake_host.py <fake_host binary> <probe shared object> [capture.ndjson]

Starts a TCP listener on 127.0.0.1:37651, runs the fake host (which loads the
probe and fires scripted callbacks), then checks that every line is valid
JSON that companion.spf_adapter accepts without warnings, and that the
scripted events arrive with their attributes. No ATS involved.

0.5.9: FAKE_MP=Convoy / TruckersMP / - (no Environment API) runs the multiplayer kill-switch case:
no console command, no clock skip, no camera write, and the status reaches the app.
"""
import json
import os
import socket
import subprocess
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from companion.spf_adapter import adapt  # noqa: E402


def main() -> int:
    host_bin, probe = sys.argv[1], sys.argv[2]
    out_path = Path(sys.argv[3]) if len(sys.argv) > 3 else None
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 37651))
    srv.listen(1)
    srv.settimeout(60)
    chunks = []

    def receive():
        conn, _ = srv.accept()
        conn.settimeout(10)
        # 0.4.8: one valid traffic command and three that must be refused
        for cmd in ("TRAFFIC 1.8", "TRAFFIC 99", "TRAFFIC 1; quit", "CONSOLE quit", "SKIP 90", "SKIP 999", "SKIP -5", "CAM 1 1 1 1 1 1 1 60 120",
                    "HUDCFG 1 3 1 1.0 1", "HUD time=12:34\tcargo=Film\tjob_on=1\tn_thirst=72\tcb1=Gravel Dog|Quiet out here",
                    "TOAST sms\tMom\tDid you eat today?\t6\tsms", "PHONE open", "PHONE3D 1 -0.30 -0.12 -0.60 0 0 0.15 0",
                    "CREDIT ow:test:1 500 2868"):
            conn.sendall((cmd + "\n").encode())
        with conn:
            while True:
                try:
                    data = conn.recv(65536)
                except socket.timeout:
                    break
                if not data:
                    break
                chunks.append(data)

    t = threading.Thread(target=receive)
    t.start()
    mp = os.environ.get("FAKE_MP", "None")
    blocked = mp != "None"
    host = subprocess.run([host_bin, probe], check=True, timeout=120, capture_output=True, encoding="utf-8", errors="replace")
    console = [l for l in host.stderr.splitlines() if l.startswith("CONSOLE:")]
    simtime = [l for l in host.stderr.splitlines() if l.startswith("SIMTIME:")]
    sets = int(next(l for l in host.stderr.splitlines() if l.startswith("CAMSETS:")).split()[1])
    looked = int(next(l for l in host.stderr.splitlines() if l.startswith("LOOKED:")).split()[1])
    if blocked:                                                              # 0.5.9: kill-switch, nothing written
        assert console == [] and simtime == [] and sets == 0 and looked == 0, (console, simtime, sets, looked)
    else:
        assert console == ["CONSOLE: g_traffic 1.80"], console          # only the whitelisted command ran
        assert simtime == ["SIMTIME: 1090"], simtime                     # 0.4.9: only the valid skip, forward
        assert sets > 0, host.stderr[-500:]                                      # 0.5.1: the head moved
        assert looked > 0, host.stderr[-500:]                                    # 0.5.3: looked around at the light
    seat = next(l for l in host.stderr.splitlines() if l.startswith("SEAT:"))
    x, y, z = (float(v) for v in seat.split()[1:4])
    assert abs(x - 0.1) < 0.05 and abs(y - 1.2) < 0.05 and abs(z - 0.3) < 0.05, seat   # small offsets only
    draws = int(next(l for l in host.stderr.splitlines() if l.startswith("DRAWS:")).split()[1])
    texts = next(l for l in host.stderr.splitlines() if l.startswith("TEXTS:"))
    assert draws > 50, draws                                                  # 0.5.4: the phone was drawn
    assert "12:34" in texts and "Mom" in texts and "Film" in texts, texts[:300]  # with the companion's data + a toast
    cx, cy = (float(v) for v in next(l for l in host.stderr.splitlines() if l.startswith("CLOCK_AT:")).split()[1:3])
    assert 0 < cx < 960 and 540 < cy < 1080, (cx, cy)                        # 0.5.6: the phone sits low left in the cab
    head =next(l for l in host.stderr.splitlines() if l.startswith("HEADSETS:")).split()
    assert abs(float(head[3])) < 0.01 and abs(float(head[4])) < 0.01, head   # and looked ahead again
    lim = next(l for l in host.stderr.splitlines() if l.startswith("LIMITS:")).split()
    if blocked:                                                              # 0.5.11: rotate camera
        assert float(lim[2]) == 0, lim
    else:
        assert float(lim[2]) >= 179, lim                                     # the head could turn all the way back
    assert float(lim[4]) == -100 and float(lim[5]) == 100, lim               # and the player's limits came back
    t.join(timeout=30)
    raw = b"".join(chunks)
    if out_path:
        out_path.write_bytes(raw)

    lines = [l for l in raw.splitlines() if l.strip()]
    events, tel, steering = {}, {}, set()
    for l in lines:
        payload = json.loads(l)  # raises on invalid JSON
        msg = adapt(payload)
        assert msg.schema == 2, payload
        assert not msg.warnings, msg.warnings
        tel.update(msg.telemetry)
        steering.add(msg.telemetry.get("truck.input.steering"))
        if msg.event:
            events.setdefault(msg.event["_"], msg.event)   # first of each kind (the host sends a second fine later)
    expected = {"spf.connected", "player.fined", "job.delivered", "player.use.ferry",
                "spf.world_unloaded", "spf.world_ready", "spf.world_reload"}
    missing = expected - set(events)
    assert tel.get("truck.cruise") == 25, tel.get("truck.cruise")            # probe 0.4.7
    assert tel.get("world.temperature") == 12.5 and tel.get("world.weather_bad") == 1, tel   # probe 0.4.9
    assert tel.get("world.day_of_week") == 3 and tel.get("world.vehicles") is None, tel
    assert tel.get("world.city") == "Yuma", tel.get("world.city")      # 0.5.2: the truck is near Yuma
    assert 0.25 in steering, steering                                    # 0.4.7 (0.5.3 lets go of the wheel later)
    assert tel.get("truck.lights.high") is False and tel.get("truck.lights.left") is False, tel.get("truck.lights.high")
    assert tel.get("job.on") is True, tel.get("job.on")                 # 0.5.3: job in progress + what it is
    assert tel.get("job.market") == "quick_job", tel.get("job.market")
    assert tel.get("job.cargo") == 'Film "Bales"', tel.get("job.cargo")
    assert tel.get("job.to") == "Columbus" and tel.get("job.km") == 1342, (tel.get("job.to"), tel.get("job.km"))
    assert not missing, f"missing events: {missing}"
    assert tel.get("player.status") in ("found", "found_bank"), (tel.get("player.status"), tel.get("player.detail"))  # 0.5.9
    assert tel.get("player.driving_time") == 121 and tel.get("player.last_sleep_time") == 960, tel.get("player.driving_time")
    assert tel.get("player.since_break") == 240 and tel.get("player.on_break") == 0, tel.get("player.since_break")
    assert tel.get("paint.status") == "found", (tel.get("paint.status"), tel.get("paint.detail"))   # 0.5.12, read-only
    assert tel.get("paint.base_color") == [0.366, 0.328, 0.279] and tel.get("paint.mask_r_color") == [1, 0, 0], tel.get("paint.base_color")
    cr = events.get("spf.credit_result") or {}                               # 0.5.14: money into the bank
    assert cr.get("id") == "ow:test:1" and cr.get("ok") is False, cr        # sent before the bank is linked: refused
    assert cr.get("reason") in (("not_confirmed", "mp_unknown") if not blocked else ("multiplayer", "mp_unknown")), cr   # fail closed
    assert isinstance(tel.get("axles.truck"), list), tel.get("axles.truck")  # axle positions for the bridge formula
    want_mp ={"Convoy": "Convoy", "TruckersMP": "TruckersMP"}.get(mp, "None" if not blocked else "unknown")
    assert tel.get("game.multiplayer") == want_mp, tel.get("game.multiplayer")     # 0.5.9
    assert events.get("spf.mp_status", {}).get("writes") is (not blocked), events.get("spf.mp_status")
    if blocked:
        assert events.get("spf.traffic_result", {}).get("ok") is False, events.get("spf.traffic_result")
        assert events.get("spf.skip_result", {}).get("reason") in ("multiplayer", "mp_unknown"), events.get("spf.skip_result")
    assert events.get("spf.cb_report", {}).get("kind") == "police", events.get("spf.cb_report")   # 0.5.0
    assert events.get("spf.game_action", {}).get("action", "").startswith("Weigh check"), events.get("spf.game_action")
    assert events["player.fined"]["fine.amount"] == 250
    assert events["player.fined"]["fine.offence"] == "speeding"
    assert events["job.delivered"]["delivery.time"] == 600
    assert events["player.use.ferry"]["source.name"] == 'Port "Alpha" \\ Ünïcødé\ttab'
    print(f"probe contract OK: {len(lines)} lines, events: {sorted(events)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
