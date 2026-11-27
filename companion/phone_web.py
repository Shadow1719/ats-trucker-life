"""0.55: the phone in your hand - a small read-only web page for a real phone on the home Wi-Fi.

The desktop app runs a tiny HTTP server on the LAN (port 37660). The page shows what the in-game phone shows: time,
weather, where you are, the logbook, needs, the job, money, today's ledger and the notifications / texts. Every data
request needs the pairing code (a random token in the link / QR); without it nothing is shown. 0.55.1: the buttons
(CB reports, store, scale, phone, announce) do what the in-game keys do - only these, and only when allowed in the app. On Android: open the link in Chrome > menu > Add to Home screen.
"""
from __future__ import annotations

from . import res  # 0.80.0: the Framework's / the addons' own files (res.find)
import json
import secrets
import socket
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

PORT = 37660
ACTIONS = {"cb_police", "cb_accident", "cb_roadwork", "cb_traffic", "cb_debris", "cb_weather", "weigh",
           "phone", "phone_next", "announce",
           "pretrip", "sleep", "noloads", "duty_off", "duty_sleeper", "duty_on", "duty_yard", "duty_pc"}       # 0.57: duty status
ASSETS = res.find("assets")                  # 0.80.0: the Framework's icons (res: the Phone addon lives apart)


def lan_ip() -> str:
    """This PC's address on the home network (no packet is sent)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))
        return s.getsockname()[0]
    except OSError:
        return socket.gethostbyname(socket.gethostname())
    finally:
        s.close()


class PhoneWeb:
    def __init__(self, token: str | None = None, port: int = PORT):
        self.token = token or secrets.token_urlsafe(12)
        self.port = port
        self.lock = threading.Lock()
        self.fields: dict = {}
        self.extra: dict = {}
        self.notes: deque = deque(maxlen=40)
        self.actions: deque = deque(maxlen=20)       # taps from the phone, taken by the app's main loop
        self.allow_actions = True
        self.seq = 0
        self.server: ThreadingHTTPServer | None = None
        self.error: str | None = None

    # -- feeding (from the app) -----------------------------------------------------------
    def update(self, fields: dict, extra: dict | None = None) -> None:
        with self.lock:
            self.fields = dict(fields)
            if extra is not None:
                self.extra = dict(extra)

    def note(self, cat, icon, title, text, style="info") -> None:
        with self.lock:
            self.seq += 1
            self.notes.appendleft({"id": self.seq, "at": time.time(), "cat": cat, "icon": icon, "title": str(title),
                                   "text": str(text), "style": style})

    def snapshot(self) -> dict:
        with self.lock:
            return {"fields": self.fields, "extra": self.extra, "notes": list(self.notes), "now": time.time(),
                    "actions": self.allow_actions}

    def take_actions(self) -> list[str]:
        with self.lock:
            out = list(self.actions)
            self.actions.clear()
        return out

    # -- server ---------------------------------------------------------------------------
    def url(self) -> str:
        return f"http://{lan_ip()}:{self.port}/?k={self.token}"

    def start(self) -> bool:
        if self.server is not None:
            return True
        web = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):          # quiet
                pass

            def _send(self, code, body: bytes, ctype: str, cache: bool = False):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "max-age=86400" if cache else "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):  # noqa: N802
                u = urlparse(self.path)
                q = parse_qs(u.query)
                if u.path != "/api/action" or (q.get("k") or [""])[0] != web.token:
                    return self._send(403, b'{"error":"pairing code"}', "application/json")
                a = (q.get("a") or [""])[0]
                if not web.allow_actions or a not in ACTIONS:
                    return self._send(400, b'{"ok":false}', "application/json")
                with web.lock:
                    web.actions.append(a)
                self._send(200, b'{"ok":true}', "application/json")

            def do_GET(self):  # noqa: N802
                u = urlparse(self.path)
                q = parse_qs(u.query)
                if u.path == "/api/state":
                    if (q.get("k") or [""])[0] != web.token:
                        return self._send(403, b'{"error":"pairing code"}', "application/json")
                    return self._send(200, json.dumps(web.snapshot()).encode(), "application/json")
                if u.path in ("/", "/index.html"):
                    return self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
                if u.path == "/pair" and self.client_address[0] == "127.0.0.1":
                    return self._send(200, PAIR.replace("{URL}", web.url()).encode("utf-8"), "text/html; charset=utf-8")
                if u.path == "/manifest.webmanifest":
                    return self._send(200, MANIFEST.encode(), "application/manifest+json", True)
                if u.path == "/sw.js":
                    return self._send(200, SW.encode(), "text/javascript")
                if u.path == "/logo.png" and (ASSETS / "logo_header.png").is_file():
                    return self._send(200, (ASSETS / "logo_header.png").read_bytes(), "image/png", True)
                if u.path == "/icon.png" and (ASSETS / "icon.png").is_file():
                    return self._send(200, (ASSETS / "icon.png").read_bytes(), "image/png", True)
                self._send(404, b"not found", "text/plain")

        try:
            server_cls = type("PhoneServer", (ThreadingHTTPServer,), {"allow_reuse_address": False, "daemon_threads": True})
            self.server = server_cls(("0.0.0.0", self.port), Handler)   # 0.69: one owner per port (Windows)
        except OSError as e:
            self.error = str(e)
            return False
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return True

    def stop(self) -> None:
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.server = None


MANIFEST = json.dumps({"name": "ATS Trucker Life", "short_name": "Trucker Life", "start_url": "/", "scope": "/",
                       "display": "standalone", "orientation": "portrait", "background_color": "#101418",
                       "theme_color": "#101418",
                       "icons": [{"src": "/icon.png", "sizes": "256x256", "type": "image/png", "purpose": "any"}]})

SW = "self.addEventListener('install',e=>self.skipWaiting());self.addEventListener('fetch',e=>{});"

PAIR = """<!doctype html><html><head><meta charset="utf-8"><title>Pair your phone</title>
<style>body{background:#101418;color:#eee;font-family:Segoe UI,Arial;text-align:center;padding:30px}
#q{background:#fff;display:inline-block;padding:16px;border-radius:12px;margin:20px}code{font-size:18px;color:#f0b429}</style>
</head><body><h2>Scan with your phone (same Wi-Fi)</h2><div id="q"></div><p>or type: <code>{URL}</code></p>
<p>Then in Chrome: menu &#8942; &gt; <b>Add to Home screen</b>.</p>
<script src="https://cdnjs.cloudflare.com/ajax/libs/qrcodejs/1.0.0/qrcode.min.js"></script>
<script>try{new QRCode(document.getElementById('q'),{text:"{URL}",width:260,height:260})}catch(e){
document.getElementById('q').textContent='(QR needs internet - type the address instead)'}</script></body></html>"""

PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#101418"><meta name="mobile-web-app-capable" content="yes">
<link rel="manifest" href="/manifest.webmanifest"><link rel="icon" href="/icon.png">
<title>Trucker Life</title>
<style>
:root{--bg:#101418;--card:#1b2128;--ink:#eef1f4;--mut:#8b96a3;--gold:#f0b429;--good:#3fb950;--warn:#e3a008;--bad:#e5534b;--line:#2a323c}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.35 system-ui,Segoe UI,Roboto,Arial;
padding:max(12px,env(safe-area-inset-top)) 12px 24px}
.top{display:flex;justify-content:space-between;align-items:baseline}.time{font-size:44px;font-weight:700;letter-spacing:1px}
.mut{color:var(--mut)}.sm{font-size:13px}.card{background:var(--card);border-radius:16px;padding:14px;margin-top:12px}
.h{font-size:12px;letter-spacing:1.5px;color:var(--mut);text-transform:uppercase;margin-bottom:8px}
.big{font-size:30px;font-weight:700}.bar{height:8px;background:var(--line);border-radius:5px;overflow:hidden;margin:6px 0 10px}
.bar i{display:block;height:100%;background:var(--good)}.row{display:flex;justify-content:space-between;gap:8px}
.need{display:grid;grid-template-columns:90px 1fr 42px;align-items:center;gap:8px;margin:5px 0}
.note{border-left:4px solid var(--mut);padding:8px 10px;margin:8px 0;background:#151a20;border-radius:8px}
.note.good{border-color:var(--good)}.note.warn{border-color:var(--warn)}.note.bad{border-color:var(--bad)}.note.sms{border-color:#4aa3ff}
.note b{display:block}.gold{color:var(--gold)}#off{display:none;background:var(--bad);color:#fff;padding:8px;border-radius:10px;margin-top:10px;text-align:center}
button{background:var(--line);color:var(--ink);border:0;border-radius:10px;padding:8px 12px;font:inherit}
.keys{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}
.k{background:#2b3440;border-bottom:5px solid #141a21;border-radius:10px;padding:14px 4px;font-weight:600;min-height:52px}
.k:active{transform:translateY(3px);border-bottom-width:2px;background:#3a4655}.k.sent{border-bottom-color:var(--good)}
</style></head><body>
<div style="text-align:center;margin-bottom:6px"><img src="/logo.png" alt="Trucker Life" style="height:44px"></div>
<div class="top"><div><div class="time" id="time">--:--</div><div class="mut" id="day"></div></div>
<div style="text-align:right"><div class="big gold" id="money"></div><div class="mut sm" id="wx"></div></div></div>
<div class="mut" id="where" style="margin-top:4px"></div><div id="off">No data - is the app running? (pairing code?)</div>
<div class="card"><div class="h">You can still drive</div><div class="big" id="left">-</div><div class="bar"><i id="leftbar" style="width:0"></i></div>
<div class="row sm mut"><span>Day <span id="tday"></span></span><span>Week <span id="tweek"></span></span></div><div class="sm gold" id="rest"></div></div>
<div class="card" id="jobc"><div class="h">Job</div><div id="job" class="mut">No job</div></div>
<div class="card"><div class="h">Driver</div><div id="needs"></div><div class="sm mut" id="carry"></div></div>
<div class="card"><div class="h">Today</div><div class="row"><span>Spent</span><b id="spent">-</b></div>
<div class="row"><span>Earned</span><b id="earned">-</b></div><div class="row mut sm"><span>Waiting to be charged</span><span id="pending">-</span></div>
<div class="mut sm" id="date" style="margin-top:6px"></div></div>
<div class="card" id="ctl"><div class="h">Buttons</div><div class="keys">
<button class="k" data-a="cb_police">Police</button><button class="k" data-a="cb_accident">Accident</button>
<button class="k" data-a="cb_roadwork">Roadwork</button><button class="k" data-a="cb_traffic">Traffic</button>
<button class="k" data-a="cb_debris">Debris</button><button class="k" data-a="cb_weather">Weather</button>
<button class="k" data-a="weigh">Weigh</button>
<button class="k" data-a="announce">Announce</button><button class="k" data-a="phone">Phone</button>
<button class="k" data-a="phone_next">Next screen</button><button class="k" data-a="noloads">No loads: wait</button></div><div class="sm mut" id="ack" style="margin-top:6px">CB: report what you see. Store, scale: at a truck stop.</div></div>
<div class="card"><div class="h">Duty status</div><div class="keys">
<button class="k" data-a="duty_off">Off duty</button><button class="k" data-a="duty_sleeper">Sleeper</button>
<button class="k" data-a="duty_on">On duty</button><button class="k" data-a="duty_yard">Yard</button>
<button class="k" data-a="duty_pc">PC</button><button class="k" data-a="pretrip">Pre-trip</button><button class="k" data-a="sleep">Sleep</button></div></div>
<div class="card"><div class="h">Messages</div><div id="notes" class="mut sm">Nothing yet.</div></div>
<div style="text-align:center;margin-top:14px"><button onclick="document.documentElement.requestFullscreen&&document.documentElement.requestFullscreen()">Full screen</button></div>
<script>
const q=new URLSearchParams(location.search);let k=q.get('k');
try{if(k)localStorage.setItem('k',k);else k=localStorage.getItem('k')}catch(e){}
if(k&&!q.get('k'))history.replaceState(null,'','/?k='+encodeURIComponent(k));
if('serviceWorker'in navigator)navigator.serviceWorker.register('/sw.js').catch(()=>{});
const $=id=>document.getElementById(id),esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const NEED={hunger:'Hungry',thirst:'Thirsty',fatigue:'Sleepy',stretch:'Stretch',hygiene:'Shower',bladder:'Restroom'};
function color(v){return v>=75?'var(--bad)':v>=50?'var(--warn)':'var(--good)'}
async function tick(){try{const r=await fetch('/api/state?k='+encodeURIComponent(k||''),{cache:'no-store'});
if(!r.ok)throw 0;const s=await r.json(),f=s.fields||{},x=s.extra||{};$('off').style.display='none';$('ctl').style.display=s.actions?'':'none';
$('time').textContent=f.time||'--:--';$('day').textContent=f.day||'';$('money').textContent=f.money||'';
$('wx').textContent=[f.temp,f.wx].filter(Boolean).join('  ');$('where').textContent=f.where||'';
$('left').textContent=f.drive_left||'-';$('leftbar').style.width=(100*(+f.drive_frac||0))+'%';
$('tday').textContent=f.tacho_day||'';$('tweek').textContent=f.tacho_week||'';$('rest').textContent=f.rest_note||'';
$('job').className=+f.job_on?'':'mut';$('job').innerHTML=+f.job_on?`<b>${esc(f.cargo)}</b><br>${esc(f.from)} &rarr; ${esc(f.to)}<br><span class="mut">${esc(f.km||'')} ${f.pay?'&middot; '+esc(f.pay):''}</span>`:'No job';
let n='';for(const key in NEED){if(f['n_'+key]===undefined)continue;const v=+f['n_'+key];
n+=`<div class="need"><span>${NEED[key]}</span><div class="bar" style="margin:0"><i style="width:${v}%;background:${color(v)}"></i></div><span class="sm">${v}%</span></div>`}
$('needs').innerHTML=n||'<span class="mut">Needs are off.</span>';$('carry').textContent=f.carry?'For the road: '+f.carry:'';
$('spent').textContent=x.spent||'-';$('earned').textContent=x.earned||'-';$('pending').textContent=f.pending||'-';$('date').textContent=x.date||'';
$('notes').innerHTML=(s.notes||[]).slice(0,25).map(m=>`<div class="note ${esc(m.style)}"><b>${esc(m.title)}</b>${esc(m.text)}<div class="mut sm">${new Date(m.at*1000).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'})}</div></div>`).join('')||'Nothing yet.';
}catch(e){$('off').style.display='block'}}
document.querySelectorAll('.k').forEach(b=>b.onclick=async()=>{try{
const r=await fetch('/api/action?k='+encodeURIComponent(k||'')+'&a='+b.dataset.a,{method:'POST'});
$('ack').textContent=r.ok?b.textContent+' - sent':'Not allowed (turn the buttons on in the app)';
if(r.ok){b.classList.add('sent');setTimeout(()=>b.classList.remove('sent'),900);navigator.vibrate&&navigator.vibrate(30)}
}catch(e){$('ack').textContent='No connection'}});
tick();setInterval(tick,2000);
</script></body></html>"""
