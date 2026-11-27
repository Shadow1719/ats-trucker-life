// Trucker Life web UIs (v6 / v7): talk to the app on 127.0.0.1. The app decides everything; pages only show it.
const TL = (() => {
  const dev = new URLSearchParams(location.search).get("dev") === "1" ? "&dev=1" : "";   // 0.74.25.29: the Dev Tools window
  // WEB-07 (audit 2026-11-03): the page token. The app opens its windows with it in the fragment (#k=..., never sent to
  // a server or in a Referer); the Dev Tools window and the in-window overlays still pass ?k=. Either way it is kept for
  // this tab (sessionStorage: a reload still works) and taken out of the address bar and this history entry at once.
  const k = (() => {
    let tok = "", hash = location.hash || "", search = location.search || "";
    const q = new URLSearchParams(search), h = new URLSearchParams(hash.replace(/^#/, ""));
    if (h.get("k")) tok = h.get("k"); else if (q.get("k")) tok = q.get("k");
    try { if (tok) sessionStorage.setItem("tl_k", tok); else tok = sessionStorage.getItem("tl_k") || ""; } catch (e) {}
    if (h.has("k") || q.has("k")) {
      q.delete("k");
      const qs = q.toString(), rest = hash.replace(/^#/, "");
      const keep = rest.includes("=") ? "" : rest;        // a page name stays (#map); "k=...&ingame=1" goes whole
      try { history.replaceState(history.state, "", location.pathname + (qs ? "?" + qs : "") + (keep ? "#" + keep : "")); } catch (e) {}
    }
    return tok;
  })();
  let state = null, listeners = [], failed = 0, pollTimer = null, polling = false, schema = null, schemaRev = "";
  let again = false;
  async function poll() {
    if (polling) { again = true; return; }          // 0.69: a click during a poll is not lost for a whole second
    clearTimeout(pollTimer); polling = true;
    try {
      const r = await fetch(`/api/state?k=${encodeURIComponent(k)}${dev}`, {cache: "no-store"});
      if (!r.ok) throw new Error(r.status);
      state = await r.json(); failed = 0;
      if (state.schema_rev && state.schema_rev !== schemaRev) {      // 0.69: every setting, once per language
        const sr = await fetch(`/api/schema?k=${encodeURIComponent(k)}${dev}`, {cache: "no-store"});
        if (sr.ok) { schema = await sr.json(); schemaRev = state.schema_rev; }
      }
      listeners.forEach(f => { try { f(state); } catch (e) { console.error(e); } });
    } catch (e) { if (++failed === 3) document.body.classList.add("offline"); }
    if (!failed) document.body.classList.remove("offline");
    polling = false;
    clearTimeout(pollTimer); pollTimer = setTimeout(poll, again ? 120 : 1000); again = false;
  }
  function send(obj) {
    return fetch(`/api/do?k=${encodeURIComponent(k)}`, {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify(obj), keepalive: obj.a === "map_view" || obj.a === "map_window"}).then(() => {
        clearTimeout(pollTimer); pollTimer = setTimeout(poll, 160); again = true;
      });
  }
  const hm = m => (typeof m !== "number") ? "–" : `${m < 0 ? "-" : ""}${Math.floor(Math.abs(Math.round(m)) / 60)}:${String(Math.abs(Math.round(m)) % 60).padStart(2, "0")}`;
  const usd = c => (typeof c !== "number") ? "–" : "$" + (c / 100).toLocaleString("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const usd0 = v => (typeof v !== "number") ? "–" : "$" + Math.round(v).toLocaleString("en-US");
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
  // static labels; the app's own texts (verdict, needs, parts) already come translated
  const L = {
    en: {shift: "Shift", wallet: "Wallet", driver: "Driver", truck: "Truck", settings: "Settings", drive: "Drive", log: "Log",
      money: "Money", setup: "Setup", calendar: "Calendar", fleet: "Fleet", live: "ATS live", nogame: "Waiting for ATS", mp: "Multiplayer - game writes off",
      single: "single player", search: "Search or do anything", next: "Now", left: "left today", day: "Today", week: "Week",
      two: "2 weeks", rest: "Resting", driving: "Driving", deadline: "Deadline", hoursout: "Hours run out", bank: "Game bank",
      linked: "Linked to your game bank", notlinked: "Bank not linked yet", pending: "Waiting to be charged", nothing: "Nothing waiting",
      load: "Load", noload: "No load", pay: "Pay", due: "Time left", dist: "Distance", fuel: "Fuel", worst: "Most worn",
      cb: "Channel 19", quiet: "Quiet on 19", feed: "Lately", keys: "In-game keys", today: "Today", d30: "30 days",
      spent: "Spent", earned: "Earned", statement: "Statement", nolg: "The ledger starts with your first in-game day",
      hunger: "Hunger", thirst: "Thirst", fatigue: "Sleep", stretch: "Stiffness", incab: "In the cab", reach: "in reach",
      stored: "stored", bag: "bag", logbook: "Logbook", last24: "Last 24 game hours", off: "Off duty", sleeper: "Sleeper",
      onduty: "On duty", parts: "Truck & trailer", tractor: "Truck", trailer: "Trailer", cargo: "Cargo", apply: "Apply",
      classic: "All settings (classic window)", look: "Look", offline: "No connection to the app - is it running?",
      on: "On", off2: "Off", roads: "Roads & traffic", weather: "Weather & daylight", moneyp: "Money", app: "App",
      foodw: "Food waiting at the next stop", defaults: "Restore defaults", map: "Map", radar: "Radar", real: "latest real weather; game control shown separately",
      live: "Live here", truckpos: "Your truck (nearest real city)", center: "Center on the truck", play: "Play / pause", gamewould: "The game would get", nothingreach: "Nothing in reach", level: "Level", hoursunknown: "Hours not known yet"},
    ro: {shift: "Tura", wallet: "Portofel", driver: "Șofer", truck: "Camion", settings: "Setări", drive: "Drum", log: "Jurnal",
      money: "Bani", setup: "Setări", calendar: "Calendar", fleet: "Flotă", live: "ATS pornit", nogame: "Aștept ATS", mp: "Multiplayer - scrierile în joc oprite",
      single: "single player", search: "Caută sau fă orice", next: "Acum", left: "rămas azi", day: "Azi", week: "Săptămâna",
      two: "2 săptămâni", rest: "Odihnă", driving: "Condus", deadline: "Termen", hoursout: "Se termină orele", bank: "Banca din joc",
      linked: "Legată de banca din joc", notlinked: "Banca nu e legată încă", pending: "În așteptare", nothing: "Nimic în așteptare",
      load: "Cursa", noload: "Fără cursă", pay: "Plată", due: "Timp rămas", dist: "Distanță", fuel: "Motorină", worst: "Cel mai uzat",
      cb: "Canalul 19", quiet: "Liniște pe 19", feed: "Adineauri", keys: "Taste în joc", today: "Azi", d30: "30 de zile",
      spent: "Cheltuit", earned: "Câștigat", statement: "Extras", nolg: "Registrul începe cu prima zi din joc",
      hunger: "Foame", thirst: "Sete", fatigue: "Somn", stretch: "Înțepenit", incab: "În cabină", reach: "la îndemână",
      stored: "depozitat", bag: "bagaj", logbook: "Jurnal de ore", last24: "Ultimele 24 de ore din joc", off: "Liber",
      sleeper: "Cușetă", onduty: "În serviciu", parts: "Camion și remorcă", tractor: "Camion", trailer: "Remorcă", cargo: "Marfă",
      apply: "Aplică", classic: "Toate setările (fereastra clasică)", look: "Aspect", offline: "Nu e legătură cu aplicația - rulează?",
      on: "Pornit", off2: "Oprit", roads: "Drumuri și trafic", weather: "Vreme și lumină", moneyp: "Bani", app: "Aplicația",
      foodw: "Mâncare la următoarea oprire", defaults: "Revino la valorile implicite", map: "Hartă", radar: "Radar", real: "ultima vreme reală; controlul jocului este afișat separat",
      live: "Live aici", truckpos: "Camionul tău (cel mai apropiat oraș real)", center: "Centrează pe camion", play: "Pornește / oprește", gamewould: "Jocul ar primi", nothingreach: "Nimic la îndemână", level: "Nivel", hoursunknown: "Orele nu se știu încă"}
  };
  const KEYS = [["4", "cb_police", "police", "poliție"], ["5", "cb_accident", "wreck", "accident"], ["6", "cb_roadwork", "roadwork", "lucrări"],
    ["7", "cb_traffic", "traffic", "trafic"], ["8", "cb_debris", "debris", "obiecte"], ["9", "cb_weather", "weather", "vreme"],
    ["3", "shop", "store", "magazin"], ["=", "weigh", "scale", "cântar"], ["0", "phone", "phone", "telefon"]];
  // what each settable key reads like, per language: [sentence / checklist line, note]
  const S = {
    en: {lights_mod: ["Traffic lights stay green longer", "Your game, DLC and map-mod lights stretched; yellow stays 4 s; rail crossings untouched. Apply with ATS closed."],
      lights_factor: ["Cycle length", "1.30 = a 20 s green becomes 27 s"],
      rstop_preset: ["At stop signs, AI traffic does", "game = full stop · rolling = under 18 km/h counts as stopped, then 1 s"],
      traffic_enabled: ["Rush hour follows the in-game clock", ""], traffic_strength: ["Rush hour strength", ""],
      daylight_mod: ["Real daylight from the in-game date", "Sunrise and sunset move with the seasons; written while ATS is closed"],
      storm_mode: ["Thunderstorms", "real = the climate of where you are, for the month"],
      season_hint: ["Tell me when to switch the seasonal graphics mod", ""],
      market_day: ["Market day: some days fewer loads", ""], ledger_on: ["Keep the expense ledger", ""],
      phone_web: ["Phone page on the home Wi-Fi", ""], ui_skin: ["Look of the app", "v6 Shift · v7 Logbook"],
      map_on: ["Radar map", "Real weather now: NOAA radar, NWS alerts, your truck and the job"],
      map_base: ["Map style", "satellite (NASA, static) · dark · light · OpenStreetMap"], map_radar: ["Radar source", "NOAA NEXRAD (USA) · RainViewer (world)"],
      live_clouds: ["LIVE: overcast without rain", "Radar LIVE: Open-Meteo cloud cover at the truck; radar controls rain. Requires rain and thunder writing."],
      live_radar: ["LIVE rain follows the latest radar", "At the projected truck position (approximate); no coverage means unknown"], map_night_auto: ["Darken the map at night in game", "20:00–06:00; independent of the app theme"], map_route: ["Show the real route of the job (approximate)", "OSRM, from the two cities"],
      map_alerts: ["Show NWS weather alerts", "storms, blizzards, floods (USA)"], map_opacity: ["Radar opacity", ""],
      map_clouds: ["Clouds from satellite", "NOAA GOES via NASA GIBS"], map_precip: ["Precipitation (radar)", ""],
      map_radar_style: ["Radar colours", "blue (like MSN, RainViewer) · classic (NOAA)"],
      wx_source: ["Weather for the game", "app: the climate model for the in-game date · live: the real weather now, synced · off (shown and logged until Trucker Life Core can set it)"],
      live_interval_min: ["Open-Meteo interval (minutes)", "Radar checks for a new published frame once/minute"],
      wx_apply: ["Apply the weather to the game", "SPF Climate API, Trucker Life Core · single player · the game's values come back when off"],
      wx_apply_live: ["Also in LIVE mode (experimental)", ""], wx_rain: ["Write the rain intensity", ""],
      wx_thunder: ["Write the thunderstorm chance", ""], wx_instant: ["Switch at once (no transition)", ""],
      cb_wx: ["CB announces the weather ahead", "LOCAL: planned first, so it comes · LIVE: only what is observed"],
      cb_wx_make: ["CB may announce a shower of its own", "only in a month that has rain"],
      alert_on: ["Severe weather alerts (like a phone emergency alert)", "live = NWS warnings where the truck really is · app = storms the climate model has coming"],
      alert_min_severity: ["NWS minimum severity", ""], alert_warnings_only: ["Only warnings (not watches)", ""],
      alert_sound: ["Alert sound (two-tone)", ""], alert_volume: ["Alert volume (%)", ""],
      alert_banner: ["Red banner in the app", "stays until OK"], alert_ingame: ["Message in game", ""],
      alert_ahead_h: ["App weather: warn this many game hours ahead", ""]},
    ro: {lights_mod: ["Semafoarele stau mai mult pe verde", "Semafoarele din joc, DLC-uri și mod-uri de hartă întinse; galbenul rămâne 4 s; trecerile de cale ferată neatinse. Aplică cu ATS închis."],
      lights_factor: ["Lungimea ciclului", "1,30 = un verde de 20 s devine 27 s"],
      rstop_preset: ["La semnele STOP, AI-ul face", "joc = oprire completă · rulare = sub 18 km/h contează ca oprit, apoi 1 s"],
      traffic_enabled: ["Orele de vârf urmează ora din joc", ""], traffic_strength: ["Cât de puternice", ""],
      daylight_mod: ["Lumina zilei reală după data din joc", "Răsăritul și apusul se mută cu anotimpurile; scris cât ATS e închis"],
      storm_mode: ["Furtuni", "reale = clima locului unde ești, pe lună"],
      season_hint: ["Spune-mi când să schimb mod-ul grafic de anotimp", ""],
      market_day: ["Ziua de piață: în unele zile mai puține curse", ""], ledger_on: ["Ține registrul de cheltuieli", ""],
      phone_web: ["Pagina pentru telefon pe Wi-Fi-ul de acasă", ""], ui_skin: ["Aspectul aplicației", "v6 Shift · v7 Logbook"],
      map_on: ["Harta radar", "Vremea reală acum: radar NOAA, alerte NWS, camionul tău și cursa"],
      map_base: ["Stilul hărții", "satelit (NASA, static) · întunecat · luminos · OpenStreetMap"], map_radar: ["Sursa radarului", "NOAA NEXRAD (SUA) · RainViewer (lume)"],
      live_clouds: ["LIVE: cer înnorat fără ploaie", "LIVE cu radar: nebulozitate Open-Meteo la camion; radarul controlează ploaia. Necesită scrierea ploii și furtunii."],
      live_radar: ["Ploaia LIVE urmează ultimul radar", "La poziția proiectată a camionului (aproximativă); lipsa acoperirii nu înseamnă senin"], map_night_auto: ["Întunecă harta noaptea din joc", "20:00–06:00; independent de tema aplicației"], map_route: ["Arată traseul real al cursei (aproximativ)", "OSRM, din cele două orașe"],
      map_alerts: ["Arată alertele meteo NWS", "furtuni, viscol, inundații (SUA)"], map_opacity: ["Opacitatea radarului", ""],
      map_clouds: ["Norii din satelit", "NOAA GOES prin NASA GIBS"], map_precip: ["Precipitații (radar)", ""],
      map_radar_style: ["Culorile radarului", "albastru (ca MSN, RainViewer) · clasic (NOAA)"],
      wx_source: ["Vremea pentru joc", "app: modelul de climă pe data din joc · live: vremea reală acum, sincronizată · oprit (arătată și notată până când Trucker Life Core o poate seta)"],
      live_interval_min: ["Interval Open-Meteo (minute)", "Radarul verifică o imagine nouă publicată o dată pe minut"],
      wx_apply: ["Aplică vremea în joc", "SPF Climate API, Trucker Life Core · doar single player · valorile jocului revin la oprire"],
      wx_apply_live: ["Și în modul LIVE (experimental)", ""], wx_rain: ["Scrie intensitatea ploii", ""],
      wx_thunder: ["Scrie șansa de furtună", ""], wx_instant: ["Schimbă imediat (fără tranziție)", ""],
      cb_wx: ["CB-ul anunță vremea de pe drum", "LOCAL: programată întâi, deci vine · LIVE: doar ce se observă"],
      cb_wx_make: ["CB-ul poate anunța o aversă a lui", "doar într-o lună cu ploi"],
      alert_on: ["Alerte de vreme severă (ca alertele de urgență de pe telefon)", "live = avertizările NWS unde e camionul în realitate · app = furtunile pe care le are modelul de climă"],
      alert_min_severity: ["Severitatea minimă NWS", ""], alert_warnings_only: ["Doar avertizări (nu atenționări)", ""],
      alert_sound: ["Sunetul alertei (două tonuri)", ""], alert_volume: ["Volumul alertei (%)", ""],
      alert_banner: ["Banner roșu în aplicație", "rămâne până la OK"], alert_ingame: ["Mesaj în joc", ""],
      alert_ahead_h: ["Vremea din aplicație: avertizează cu atâtea ore din joc înainte", ""]}
  };
  const CHOICE = {
    en: {satellite: "satellite (NASA)", game: "game", rolling: "rolling stop", mild: "mild", normal: "normal", strong: "strong", real: "real", custom: "custom",
      v5: "v5 Night cab", v6: "v6 Shift", v7: "v7 Logbook", dark: "dark", light: "light", osm: "OpenStreetMap", iem: "NOAA NEXRAD",
      rainviewer: "RainViewer", off: "off", log: "log only", blue: "blue", classic: "classic", app: "app (climate)", live: "live (real, synced)",
      Moderate: "moderate", Severe: "severe", Extreme: "extreme"},
    ro: {satellite: "satelit (NASA)", game: "joc", rolling: "oprire în rulare", mild: "ușor", normal: "normal", strong: "puternic", real: "reale", custom: "custom",
      v5: "v5 Night cab", v6: "v6 Shift", v7: "v7 Logbook", dark: "întunecat", light: "luminos", osm: "OpenStreetMap", iem: "NOAA NEXRAD",
      rainviewer: "RainViewer", off: "oprit", log: "doar jurnal", blue: "albastru", classic: "clasic", app: "din aplicație (climă)", live: "live (reală, sincronizată)",
      Moderate: "moderată", Severe: "severă", Extreme: "extremă"}
  };
  const CAT = {fuel: ["Fuel", "Motorină"], food: ["Food & drink", "Mâncare"], shower: ["Showers", "Dușuri"], motel: ["Motel", "Motel"],
    hotel: ["Hotel", "Hotel"], commodities: ["Shop", "Magazin"], misc: ["Other", "Altele"], fines: ["Fines", "Amenzi"],
    toll: ["Tolls", "Taxe"], ferry: ["Ferries", "Feribot"], cancel: ["Cancelled jobs", "Curse anulate"], job_pay: ["Deliveries", "Livrări"],
    bonus: ["Bonus", "Bonus"], loyalty: ["Rewards", "Recompense"]};
  return {start: f => { listeners.push(f); if (state) f(state); }, poll, send, token: k, hm, usd, usd0, esc, $, $$, L, KEYS, S, CHOICE, CAT,
    get state() { return state; },
    t: key => (L[(state && state.lang) || "en"] || L.en)[key] ?? key,
    lang: () => (state && state.lang) === "ro" ? "ro" : "en",
    lastState: () => state, schemaData: () => schema, schemaRev: () => schemaRev,
    schemaText: key => (schema && schema.text && schema.text[key]) || key};
})();
window.addEventListener("load", () => TL.poll());

// 0.59: the severe weather alert, the same red banner on every web look; OK tells the app
TL.start(s => {
  let el = document.getElementById("tl-alert");
  const a = s.alert;
  if (!a) { if (el) el.remove(); return; }
  if (el && el.dataset.id === a.id) return;
  if (!el) { el = document.createElement("div"); el.id = "tl-alert"; document.body.appendChild(el); }
  el.dataset.id = a.id;
  const src = {nws: ["National Weather Service (real, now)", "National Weather Service (real, acum)"],
    app: ["the app's climate model (the weather for the game)", "modelul de climă al aplicației (vremea pentru joc)"],
    test: ["test", "test"]}[a.source] || ["", ""];
  const ro = TL.lang() === "ro";
  el.innerHTML = `<div class="tla-box" role="alertdialog"><div class="tla-t">${TL.esc(a.title)}</div>
    <div class="tla-b">${TL.esc(a.body)}</div><div class="tla-s">${ro ? "Sursa" : "Source"}: ${TL.esc(src[ro ? 1 : 0])}</div>
    <button class="tla-ok">OK</button></div>`;
  el.querySelector(".tla-ok").onclick = () => TL.send({a: "alert_ok"});
});

// 2026-11-08 (the maintainer: "trebuie sa avem live logs si o atentionare inainte sa pornesti jocul, DACA aplicatia face ceva sau
// ii lipseste ceva"): on every look - the app's own check (readiness.py) at the top, and the live log behind a button
(function () {
  let css = false, hidden = "", open = false, which = "app", paused = false, filter = "";
  function ensureCss() {
    if (css) return; css = true;
    const s = document.createElement("style");
    s.textContent = `
      #tl-ready{position:fixed;top:12px;left:12px;z-index:61;max-width:min(520px,calc(100vw - 24px));background:#12161c;color:#eef0f4;
        border:1px solid rgba(242,173,46,.55);border-radius:14px;box-shadow:0 18px 50px rgba(0,0,0,.5);padding:12px 14px;font:13px "Segoe UI",system-ui,sans-serif}
      #tl-ready.w{border-color:#E5534B}
      #tl-ready .r-t{font-weight:700;font-size:14px;margin-bottom:6px;color:#F2AD2E}
      #tl-ready.w .r-t{color:#FF7B72}
      #tl-ready ul{margin:0 0 8px;padding:0 0 0 16px;color:#d5dae3;line-height:1.4;font-size:12.5px;max-height:220px;overflow:auto}
      #tl-ready .r-b{display:flex;gap:8px;justify-content:flex-end}
      #tl-log-btn{position:fixed;right:12px;bottom:12px;z-index:61;padding:6px 12px;border-radius:9px;border:1px solid rgba(255,255,255,.16);
        background:#12161c;color:#cfd5df;font:12px "Segoe UI",system-ui,sans-serif;cursor:pointer}
      #tl-ready button,#tl-log button{padding:6px 12px;border-radius:9px;border:1px solid rgba(255,255,255,.16);background:transparent;color:#eef0f4;cursor:pointer;font:12px "Segoe UI",system-ui,sans-serif}
      #tl-log{position:fixed;left:12px;right:12px;bottom:52px;height:min(46vh,420px);z-index:61;background:#0c0f14;color:#d5dae3;border:1px solid rgba(255,255,255,.14);
        border-radius:12px;box-shadow:0 18px 50px rgba(0,0,0,.55);display:flex;flex-direction:column;font:12px "Segoe UI",system-ui,sans-serif}
      #tl-log .l-h{display:flex;gap:8px;align-items:center;padding:8px 10px;border-bottom:1px solid rgba(255,255,255,.1)}
      #tl-log button.on{background:#4FE3A6;color:#07130d;border-color:transparent;font-weight:700}
      #tl-log input{flex:1;min-width:60px;padding:6px 8px;border-radius:8px;border:1px solid rgba(255,255,255,.16);background:#12161c;color:#eef0f4;font:12px inherit}
      #tl-log pre{flex:1;margin:0;padding:8px 10px;overflow:auto;font:11.5px Consolas,monospace;white-space:pre-wrap;word-break:break-word}`;
    document.head.appendChild(s);
  }
  const W = (en, ro) => TL.lang() === "ro" ? ro : en;
  function banner(r) {
    let el = document.getElementById("tl-ready");
    const items = (r && r.items) || [], sig = items.map(i => i.id).join("|");
    if (!items.length || (hidden === sig && r.state === "missing")) { if (el) el.remove(); return; }
    if (el && el.dataset.sig === sig + r.game) return;
    if (!el) { el = document.createElement("div"); el.id = "tl-ready"; document.body.appendChild(el); }
    el.dataset.sig = sig + r.game;
    const blocking = r.state === "wait";
    el.className = blocking ? "w" : "";
    const title = blocking && !r.game ? W("Do not start the game yet", "Nu porni jocul încă")
      : blocking ? W("Close the game", "Închide jocul")
      : r.state === "restart" ? W("Restart the app", "Repornește aplicația")
      : W("Something is missing", "Lipsește ceva");
    el.innerHTML = `<div class="r-t">${title}</div><ul>${items.map(i => `<li>${TL.esc(i.text)}</li>`).join("")}</ul>
      <div class="r-b">${blocking ? "" : `<button class="r-h">${W("Hide", "Ascunde")}</button>`}</div>`;
    const h = el.querySelector(".r-h");
    if (h) h.onclick = () => { hidden = sig; el.remove(); };
  }
  function panel(r) {
    let el = document.getElementById("tl-log");
    if (!open) { if (el) el.remove(); return; }
    if (!el) {
      el = document.createElement("div"); el.id = "tl-log";
      el.innerHTML = `<div class="l-h"><button data-w="app"></button><button data-w="core"></button><input placeholder="${W("Filter", "Filtru")}">
        <button class="l-p"></button></div><pre></pre>`;
      document.body.appendChild(el);
      el.querySelector('[data-w="app"]').textContent = W("App", "Aplicație");
      el.querySelector('[data-w="core"]').textContent = "Core";
      el.querySelectorAll("[data-w]").forEach(b => { b.onclick = () => { which = b.dataset.w; panel(TL.lastState().ready); }; });
      el.querySelector("input").oninput = e => { filter = e.target.value.toLowerCase(); panel(TL.lastState().ready); };
      el.querySelector(".l-p").onclick = () => { paused = !paused; panel(TL.lastState().ready); };
    }
    el.querySelectorAll("[data-w]").forEach(b => b.classList.toggle("on", b.dataset.w === which));
    el.querySelector(".l-p").textContent = paused ? W("Resume", "Continuă") : W("Pause", "Pauză");
    if (paused) return;
    const lines = ((r && (which === "core" ? r.core_log : r.log)) || []).filter(x => !filter || x.toLowerCase().includes(filter));
    const pre = el.querySelector("pre"), end = pre.scrollHeight - pre.scrollTop - pre.clientHeight < 30;
    pre.textContent = lines.join("\n");
    if (end) pre.scrollTop = pre.scrollHeight;
  }
  TL.start(s => {
    ensureCss();
    banner(s && s.ready);
    if (!document.getElementById("tl-log-btn")) {
      const b = document.createElement("button"); b.id = "tl-log-btn";
      b.textContent = W("Live log", "Log live");
      b.onclick = () => { open = !open; TL.send({a: "log_panel", on: open}); panel(TL.lastState().ready); };
      document.body.appendChild(b);
    }
    panel(s && s.ready);
  });
})();

// 0.73.82: a new release is ready - a banner at the top on every skin (version + summary changelog + Update now)
(function () {
  let css = false, shownVer = "", laterVer = "";        // 0.74.15: Later = not again for that version (this page)
  function ensureCss() {
    if (css) return; css = true;
    const s = document.createElement("style");
    s.textContent = `
      #tl-upd{position:fixed;top:12px;left:50%;transform:translateX(-50%);z-index:60;max-width:min(560px,94vw);
        background:#12161c;color:#eef0f4;border:1px solid rgba(255,255,255,.12);border-radius:14px;
        box-shadow:0 18px 50px rgba(0,0,0,.5);padding:14px 16px;font:13px "Segoe UI",system-ui,sans-serif}
      #tl-upd .u-t{font-weight:700;font-size:14px;margin-bottom:2px}
      #tl-upd .u-t b{color:#4FE3A6}
      #tl-upd .u-n{color:#b7becb;font-size:12px;line-height:1.45;white-space:pre-wrap;max-height:130px;overflow:auto;margin:6px 0 12px}
      #tl-upd .u-b{display:flex;gap:8px;justify-content:flex-end}
      #tl-upd button{padding:7px 14px;border-radius:9px;border:1px solid rgba(255,255,255,.14);background:transparent;color:#eef0f4;cursor:pointer;font:13px inherit}
      #tl-upd button.u-go{background:#4FE3A6;color:#07130d;border-color:transparent;font-weight:700}`;
    document.head.appendChild(s);
  }
  TL.start(s => {
    const u = s && s.update;
    let el = document.getElementById("tl-upd");
    if (!u || !u.version || u.version === laterVer) { if (el) { el.remove(); shownVer = ""; } return; }
    if (el && shownVer === u.version) return;              // already showing this version
    ensureCss();
    if (!el) { el = document.createElement("div"); el.id = "tl-upd"; document.body.appendChild(el); }
    shownVer = u.version;
    const ro = TL.lang() === "ro";
    el.innerHTML = `<div class="u-t">${ro ? "Actualizare disponibilă" : "Update available"} · <b>v${TL.esc(u.version)}</b></div>
      ${u.notes ? `<div class="u-n">${TL.esc(u.notes)}</div>` : ""}
      <div class="u-b"><button class="u-later">${ro ? "Mai târziu" : "Later"}</button>
        <button class="u-go">${ro ? "Actualizează acum" : "Update now"}</button></div>`;
    el.querySelector(".u-go").onclick = () => { el.querySelector(".u-go").textContent = ro ? "Se instalează…" : "Installing…"; TL.send({a: "update_now"}); };
    el.querySelector(".u-later").onclick = () => { laterVer = u.version; el.remove(); shownVer = ""; TL.send({a: "update_dismiss"}); };
  });
})();

// 0.74.9: the game was updated - our generated mods are from the old version. Like the update banner: the player
// decides (Rebuild now / Later); nothing is rebuilt at startup on its own.
(function () {
  let css = false, shown = "", later = "";            // 0.74.15: Later = not again for this version pair
  function ensureCss() {
    if (css) return; css = true;
    const s = document.createElement("style");
    s.textContent = `
      #tl-mods{position:fixed;top:12px;left:50%;transform:translateX(-50%);z-index:59;max-width:min(560px,94vw);
        background:#12161c;color:#eef0f4;border:1px solid rgba(242,173,46,.45);border-radius:14px;
        box-shadow:0 18px 50px rgba(0,0,0,.5);padding:14px 16px;font:13px "Segoe UI",system-ui,sans-serif}
      #tl-mods .m-t{font-weight:700;font-size:14px;margin-bottom:4px;color:#F2AD2E}
      #tl-mods .m-n{color:#b7becb;font-size:12px;line-height:1.45;margin:4px 0 12px}
      #tl-mods .m-b{display:flex;gap:8px;justify-content:flex-end}
      #tl-mods button{padding:7px 14px;border-radius:9px;border:1px solid rgba(255,255,255,.14);background:transparent;color:#eef0f4;cursor:pointer;font:13px inherit}
      #tl-mods button.m-go{background:#F2AD2E;color:#1a1204;border-color:transparent;font-weight:700}`;
    document.head.appendChild(s);
  }
  TL.start(s => {
    const m = s && s.mods_old;
    let el = document.getElementById("tl-mods");
    if (!m || !m.to || (later === m.from + ">" + m.to && !m.busy)) { if (el) { el.remove(); shown = ""; } return; }
    const key = m.from + ">" + m.to + "|" + (m.msg || "") + (m.busy ? "|b" : "") + (m.done ? "|d" : "");
    const upd = document.getElementById("tl-upd");
    const place = () => { el.style.top = upd && upd.isConnected ? (upd.offsetTop + upd.offsetHeight + 12) + "px" : "12px"; };
    if (el) place();
    if (el && shown === key) return;
    ensureCss();
    if (!el) { el = document.createElement("div"); el.id = "tl-mods"; document.body.appendChild(el); }
    shown = key;
    const older = / \(older parts\)$/.test(m.from || "");
    const head = m.done && m.ok ? `Mods rebuilt for ATS ${TL.esc(m.to)}`
      : older ? `Mods older than ATS ${TL.esc(m.to)}` : `Game updated · ATS ${TL.esc(m.from)} → ${TL.esc(m.to)}`;
    el.innerHTML = `<div class="m-t">${head}</div>
      <div class="m-n">Your Trucker Life mods were made from the old game files and can crash the new version.
        Rebuild deletes them and builds them again with the same settings (ATS must be closed, about a minute).
        ${m.msg ? `<br><b>${TL.esc(m.msg)}</b>` : ""}</div>
      <div class="m-b">${m.done ? `<button class="m-later">OK</button>` : m.busy ? "" :
        `<button class="m-later">Later</button><button class="m-go">Rebuild now</button>`}</div>`;
    const go = el.querySelector(".m-go"), laterBtn = el.querySelector(".m-later");
    if (go) go.onclick = () => { go.textContent = "Rebuilding…"; go.disabled = true; TL.send({a: "mods_rebuild"}); };
    if (laterBtn) laterBtn.onclick = () => { later = m.from + ">" + m.to; el.remove(); shown = ""; TL.send({a: "mods_later"}); };
    place();
  });
})();

// 0.74.26 (the maintainer: "no scroll bar anywhere - but a minimum the window can go down to"): the in-app window has its
// own minimum (pywebview min_size 900 x 640); the Edge app-mode window (no pywebview) is held at it from here
(function () {
  const MIN_W = 900, MIN_H = 640;
  let busy = false;
  addEventListener("resize", () => {
    if (busy || !window.outerWidth || (outerWidth >= MIN_W && outerHeight >= MIN_H)) return;
    busy = true;
    try { resizeTo(Math.max(MIN_W, outerWidth), Math.max(MIN_H, outerHeight)); } catch (e) {}
    setTimeout(() => { busy = false; }, 300);
  });
})();

// 0.74.26: the promo links' icons (simple shapes in the brands' colours; the full version = a star)
const TL_PICON = {
  addons: `<svg viewBox="0 0 24 24" width="16" height="16"><g fill="currentColor"><rect x="3" y="3" width="8" height="8" rx="2"/><rect x="13" y="3" width="8" height="8" rx="2"/><rect x="3" y="13" width="8" height="8" rx="2"/><path d="M17 13v8M13 17h8" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/></g></svg>`,
  full: `<svg viewBox="0 0 24 24" width="16" height="16"><path fill="currentColor" d="M12 2.5l2.9 6 6.6.9-4.8 4.6 1.2 6.5L12 17.4l-5.9 3.1 1.2-6.5L2.5 9.4l6.6-.9z"/></svg>`,
  patreon: `<svg viewBox="0 0 24 24" width="16" height="16"><circle cx="14.5" cy="9.5" r="6.5" fill="#FF424D"/><rect x="3" y="3" width="3.6" height="18" fill="#FF424D"/></svg>`,
  discord: `<svg viewBox="0 0 24 24" width="16" height="16"><path fill="#5865F2" d="M19.5 5.3A17 17 0 0 0 15.3 4l-.5 1a15.7 15.7 0 0 0-5.6 0l-.5-1a17 17 0 0 0-4.2 1.3C1.8 9.3 1.1 13.2 1.4 17a17 17 0 0 0 5.2 2.6l1.1-1.8a11 11 0 0 1-1.7-.8l.4-.3a12.2 12.2 0 0 0 11.2 0l.4.3c-.5.3-1.1.6-1.7.8l1.1 1.8a17 17 0 0 0 5.2-2.6c.4-4.4-.7-8.3-3.1-11.7zM8.5 14.7c-1 0-1.9-1-1.9-2.1s.8-2.1 1.9-2.1 1.9 1 1.9 2.1-.8 2.1-1.9 2.1zm7 0c-1 0-1.9-1-1.9-2.1s.8-2.1 1.9-2.1 1.9 1 1.9 2.1-.8 2.1-1.9 2.1z"/></svg>`,
  youtube: `<svg viewBox="0 0 24 24" width="16" height="16"><rect x="1.5" y="5" width="21" height="14" rx="4" fill="#FF0000"/><path fill="#fff" d="M10 9l5.5 3-5.5 3z"/></svg>`,
};

// 0.74.26: the promo module (promo.py) - a welcome with the three links, then now and then one link with a rotating
// line. Later = closed; the app decides when the next one comes (after a drive, at most one per few hours of play).
// 2026-11-05 (the maintainer: "the startup pop-up can be bigger, a page that presents a random addon"): kind "spot" = one addon
// from the catalog, big - what it is, what you get, what it does with the others - and "See it in Addons".
// A paying Patreon supporter never gets any of this (promo_ui.py sends nothing).
const TL_OPEN_ADDONS = id => { if (window.TLv6 && window.TLv6.openAddon) window.TLv6.openAddon(id || null); };
(function () {
  let css = false, shown = "";
  const NAMES = {patreon: "Patreon", discord: "Discord", youtube: "YouTube"};
  function ensureCss() {
    if (css) return; css = true;
    const s = document.createElement("style");
    s.textContent = `
      #tl-promo{position:fixed;inset:0;z-index:60;display:flex;align-items:center;justify-content:center;
        background:rgba(4,6,8,.55)}
      #tl-promo .p-c{max-width:min(460px,92vw);background:#12161c;color:#eef0f4;border:1px solid rgba(242,173,46,.35);
        border-radius:16px;box-shadow:0 24px 60px rgba(0,0,0,.55);padding:20px 22px;font:13px "Segoe UI",system-ui,sans-serif}
      #tl-promo .p-t{font-weight:700;font-size:17px;margin-bottom:8px;color:#F2AD2E}
      #tl-promo .p-n{color:#c9ced8;font-size:13px;line-height:1.55;margin:0 0 16px}
      #tl-promo .p-b{display:flex;gap:8px;justify-content:flex-end;flex-wrap:wrap}
      #tl-promo button{padding:8px 15px;border-radius:10px;border:1px solid rgba(255,255,255,.14);background:transparent;
        color:#eef0f4;cursor:pointer;font:13px inherit}
      #tl-promo button.p-go{background:#F2AD2E;color:#1a1204;border-color:transparent;font-weight:700}
      #tl-promo button{display:inline-flex;align-items:center;gap:7px}
      #tl-promo button svg{background:#fff;border-radius:5px;padding:2px;box-sizing:content-box}
      #tl-promo .p-big{max-width:min(720px,94vw);width:100%;max-height:92vh;overflow:auto;padding:0;display:grid;
        grid-template-columns:220px minmax(0,1fr)}
      #tl-promo .p-art{position:relative;display:grid;place-items:center;min-height:260px;
        background:radial-gradient(120% 90% at 30% 20%,rgba(242,173,46,.28),rgba(242,173,46,.04) 60%,transparent),#171b23;
        border-right:1px solid rgba(255,255,255,.06)}
      #tl-promo .p-art b{font-size:96px;font-weight:800;color:#F2AD2E;opacity:.9;line-height:1}
      #tl-promo .p-art svg{color:#F2AD2E;opacity:.92} #tl-promo .p-art.free svg{color:#4FE3A6}
      #tl-promo .p-art.free{background:radial-gradient(120% 90% at 30% 20%,rgba(79,227,166,.24),rgba(79,227,166,.04) 60%,transparent),#171b23}
      #tl-promo .p-art.free b{color:#4FE3A6}
      #tl-promo .p-badge{position:absolute;left:14px;top:14px;padding:3px 9px;border-radius:999px;font-size:11px;font-weight:700;
        letter-spacing:.03em;background:rgba(242,173,46,.16);color:#F2AD2E;border:1px solid rgba(242,173,46,.4)}
      #tl-promo .p-art.free .p-badge{background:rgba(79,227,166,.14);color:#4FE3A6;border-color:rgba(79,227,166,.4)}
      #tl-promo .p-body{padding:22px 24px 18px;display:flex;flex-direction:column}
      #tl-promo .p-eye{font-size:11px;letter-spacing:1.4px;text-transform:uppercase;color:#8b93a3;font-weight:600;margin-bottom:6px}
      #tl-promo .p-big .p-t{font-size:22px;color:#eef0f4;margin-bottom:6px}
      #tl-promo .p-big .p-n{font-size:14px;margin-bottom:10px}
      #tl-promo .p-f{margin:0 0 10px;padding:0;list-style:none}
      #tl-promo .p-f li{position:relative;padding-left:18px;margin:5px 0;color:#d6dae2;line-height:1.45}
      #tl-promo .p-f li:before{content:"";position:absolute;left:2px;top:7px;width:7px;height:7px;border-radius:2px;background:#F2AD2E}
      #tl-promo .p-art.free ~ .p-body .p-f li:before{background:#4FE3A6}
      #tl-promo .p-tog{margin:4px 0 12px;padding:10px 12px;border-radius:12px;background:rgba(255,255,255,.035);border:1px solid rgba(255,255,255,.06)}
      #tl-promo .p-tog p{margin:4px 0 0;color:#c9ced8;line-height:1.45}
      #tl-promo .p-big .p-b{margin-top:auto;padding-top:6px}
      #tl-promo .p-soc{display:flex;gap:6px;flex-wrap:wrap;margin-top:12px;padding-top:12px;border-top:1px solid rgba(255,255,255,.06)}
      #tl-promo .p-soc button{padding:5px 10px;border-radius:999px;font-size:12px}
      @media (max-width:640px){#tl-promo .p-big{grid-template-columns:1fr} #tl-promo .p-art{min-height:130px}}`;
    document.head.appendChild(s);
  }
  TL.start(s => {
    const p = s && s.promo;
    let el = document.getElementById("tl-promo");
    if (!p || !p.text) { if (el) { el.remove(); shown = ""; } return; }
    const key = p.kind + "|" + (p.addon || p.link || "") + "|" + p.text;
    if (el && shown === key) return;
    ensureCss();
    if (!el) { el = document.createElement("div"); el.id = "tl-promo"; document.body.appendChild(el); }
    shown = key;
    const esc = TL.esc;
    // the addon's own icon (the Addons tab's set, v6.js), else its letter
    const icon = q => { const svg = window.TLv6 && window.TLv6.icon ? window.TLv6.icon(q.addon) : "";
      return svg ? `<svg viewBox="0 0 24 24" width="104" height="104" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">${svg}</svg>`
        : `<b>${esc(q.glyph || "")}</b>`; };
    const soc = (p.links || []).map(l => `<button class="p-s" data-l="${esc(l.id)}">${TL_PICON[l.id] || ""}${esc(NAMES[l.id] || l.id)}</button>`).join("");
    if (p.kind === "spot") {
      el.innerHTML = `<div class="p-c p-big">
        <div class="p-art ${p.paid ? "paid" : "free"}"><span class="p-badge">${esc(p.badge || "")}</span>${icon(p)}</div>
        <div class="p-body">
          <div class="p-eye">${esc(p.eyebrow || "Addon spotlight")}</div>
          <div class="p-t">${esc(p.title)}</div><div class="p-n">${esc(p.text)}</div>
          ${(p.features || []).length ? `<ul class="p-f">${p.features.map(f => `<li>${esc(f)}</li>`).join("")}</ul>` : ""}
          ${(p.together || []).length ? `<div class="p-tog"><div class="p-eye" style="margin:0">Better together</div>${p.together.map(t =>
            `<p><b>+ ${esc(t.with)}:</b> ${esc(t.gives)}</p>`).join("")}</div>` : ""}
          <div class="p-b"><button class="p-later">Later</button><button class="p-go p-add">${TL_PICON.addons}${esc(p.button || "See it in Addons")}</button></div>
          ${soc ? `<div class="p-soc">${soc}</div>` : ""}
        </div></div>`;
    } else {
      const go = p.kind === "welcome"
        ? (p.links || []).map(l => `<button class="p-go" data-l="${esc(l.id)}">${TL_PICON[l.id] || ""}${esc(NAMES[l.id] || l.id)}</button>`).join("")
        : `<button class="p-go" data-l="${esc(p.link)}">${TL_PICON[p.link] || ""}${esc(p.button || "Open")}</button>`;
      el.innerHTML = `<div class="p-c"><div class="p-t">${esc(p.title)}</div><div class="p-n">${esc(p.text)}</div>
        <div class="p-b"><button class="p-later">${p.kind === "welcome" ? "Let's drive" : "Later"}</button>${go}</div></div>`;
    }
    const close = () => { el.remove(); shown = ""; };
    el.querySelector(".p-later").onclick = () => { close(); TL.send({a: "promo", what: "later"}); };
    const add = el.querySelector(".p-add");
    if (add) add.onclick = () => { close(); TL.send({a: "promo", what: "later"}); TL_OPEN_ADDONS(p.addon); };
    el.querySelectorAll("[data-l]").forEach(b => b.onclick = () => {
      TL.send({a: "promo", what: "open", link: b.dataset.l});
      if (p.kind === "link") close();                  // the welcome and the spotlight stay until their own buttons
    });
  });
})();

// 2026-11-05: the app asks for the Addons tab (Settings > Trucker Life online > Browse addons): a one-shot, by number
(function () {
  let last = null;
  TL.start(s => {
    const n = s && s.nav;
    if (!n) return;
    if (last === null) { last = n.n; return; }         // a request from before this page loaded: not replayed
    if (n.n !== last) { last = n.n; TL_OPEN_ADDONS(n.addon); }
  });
})();

// 0.74.26: Base - the links on every page (the maintainer: "visible everywhere, not only at the bottom of a page").
// 2026-11-05: no "full version" any more - the Addons tab is the way to more (the maintainer); none for a paying supporter.
(function () {
  let css = false, shown = "";
  const NAMES = {patreon: "Patreon", discord: "Discord", youtube: "YouTube"};
  function ensureCss() {
    if (css) return; css = true;
    const s = document.createElement("style");
    s.textContent = `
      #tl-pbar{position:fixed;left:0;right:0;bottom:0;z-index:57;height:44px;display:flex;align-items:center;gap:10px;
        padding:0 14px;background:linear-gradient(90deg,#2a1d06,#141821 55%);border-top:1px solid rgba(242,173,46,.45);
        font:13px "Segoe UI",system-ui,sans-serif;color:#eef0f4;box-shadow:0 -8px 24px rgba(0,0,0,.35)}
      #tl-pbar .pb-t{flex:1;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
      #tl-pbar button{padding:6px 12px;border-radius:999px;border:1px solid rgba(255,255,255,.16);background:transparent;
        color:#eef0f4;cursor:pointer;font:13px inherit;white-space:nowrap;display:inline-flex;align-items:center;gap:7px}
      #tl-pbar button:hover{border-color:rgba(255,255,255,.4)}
      #tl-pbar button.pb-full{background:#F2AD2E;color:#1a1204;border-color:transparent;font-weight:700}
      body.tl-has-pbar{padding-bottom:44px!important}
      body.tl-has-pbar #tl-play{bottom:58px}`;
    document.head.appendChild(s);
  }
  TL.start(s => {
    const b = s && s.promo_bar;
    let el = document.getElementById("tl-pbar");
    if (!b) { if (el) { el.remove(); document.body.classList.remove("tl-has-pbar"); shown = ""; } return; }
    const key = b.text + "|" + (b.links || []).join(",");
    if (el && shown === key) return;
    ensureCss();
    if (!el) { el = document.createElement("div"); el.id = "tl-pbar"; document.body.appendChild(el); }
    document.body.classList.add("tl-has-pbar");
    shown = key;
    el.innerHTML = `<span class="pb-t">${TL.esc(b.text)}</span>`
      + (window.TLv6 ? `<button class="pb-full" data-addons="1">${TL_PICON.addons}Browse addons</button>` : "")
      + (b.links || []).map(l => `<button data-l="${TL.esc(l)}">${TL_PICON[l] || ""}${TL.esc(NAMES[l] || l)}</button>`).join("");
    el.querySelectorAll("button").forEach(x => x.onclick = () => x.dataset.addons ? TL_OPEN_ADDONS()
      : TL.send({a: "promo", what: "open", link: x.dataset.l}));
  });
})();

// 2026-11-05 (the maintainer: "we need an About button"): the version, who makes it, the links, the notices - for everyone.
(function () {
  let css = false, shown = "";
  const NAMES = {patreon: "Patreon", discord: "Discord", youtube: "YouTube"};
  function ensureCss() {
    if (css) return; css = true;
    const s = document.createElement("style");
    s.textContent = `
      #tl-about-b{flex:none;width:34px;height:34px;border-radius:50%;border:1px solid rgba(255,255,255,.14);background:rgba(255,255,255,.03);
        color:#c9ced8;cursor:pointer;font:600 14px Georgia,serif;display:grid;place-items:center;padding:0}
      #tl-about-b:hover{color:#fff;border-color:rgba(255,255,255,.35)}
      #tl-about-b.corner{position:fixed;top:12px;right:12px;z-index:56}
      #tl-about{position:fixed;inset:0;z-index:61;display:flex;align-items:center;justify-content:center;background:rgba(4,6,8,.6)}
      #tl-about .a-c{width:min(560px,94vw);max-height:90vh;display:flex;flex-direction:column;background:#12161c;color:#eef0f4;
        border:1px solid rgba(255,255,255,.1);border-radius:16px;box-shadow:0 24px 60px rgba(0,0,0,.55);font:13px "Segoe UI",system-ui,sans-serif}
      #tl-about .a-h{display:flex;align-items:center;gap:14px;padding:20px 22px 0}
      #tl-about .a-h img{width:48px;height:48px;border-radius:12px}
      #tl-about .a-h b{font-size:20px;display:block} #tl-about .a-h span{color:#8b93a3}
      #tl-about .a-m{padding:14px 22px;overflow:auto;line-height:1.55;color:#c9ced8}
      #tl-about .a-m p{margin:0 0 10px}
      #tl-about .a-sup{padding:9px 12px;border-radius:10px;background:rgba(79,227,166,.1);border:1px solid rgba(79,227,166,.35);color:#4FE3A6;margin-bottom:12px}
      #tl-about pre{white-space:pre-wrap;font:12px/1.5 Consolas,monospace;color:#c9ced8;margin:0}
      #tl-about .a-b{display:flex;gap:8px;flex-wrap:wrap;padding:14px 22px 18px;border-top:1px solid rgba(255,255,255,.06)}
      #tl-about button{padding:7px 13px;border-radius:10px;border:1px solid rgba(255,255,255,.14);background:transparent;color:#eef0f4;
        cursor:pointer;font:13px inherit;display:inline-flex;align-items:center;gap:7px}
      #tl-about button svg{background:#fff;border-radius:5px;padding:2px;box-sizing:content-box}
      #tl-about .a-x{margin-left:auto}
      #tl-about .a-c{width:min(640px,94vw)}
      #tl-about .a-t{display:flex;gap:4px;flex-wrap:wrap;padding:14px 22px 0}
      #tl-about .a-t button{padding:6px 11px;font-size:13px;border-color:transparent;color:#8b93a3}
      #tl-about .a-t button.on{border-color:rgba(79,227,166,.45);color:#4FE3A6;background:rgba(79,227,166,.08)}
      #tl-about .a-v{padding:10px 0;border-bottom:1px solid rgba(255,255,255,.06)}
      #tl-about .a-v:last-child{border-bottom:0}
      #tl-about .a-v b{color:#eef0f4} #tl-about .a-v p{margin:4px 0}
      #tl-about .a-v ul{margin:6px 0 0;padding-left:18px} #tl-about .a-v li{margin:3px 0}
      #tl-about .a-src li{color:#8b93a3;font-size:13px}
      #tl-about .a-now{margin-left:8px;font-size:11px;padding:2px 7px;border-radius:999px;background:rgba(79,227,166,.12);color:#4FE3A6}
      #tl-about .a-d{float:right;color:#8b93a3;font-size:12px}`;
    document.head.appendChild(s);
  }
  function button() {
    if (document.getElementById("tl-about-b")) return;
    ensureCss();
    const b = document.createElement("button");
    b.id = "tl-about-b"; b.title = "About Trucker Life"; b.textContent = "i";
    b.onclick = () => TL.send({a: "about", what: "open"});
    const bar = document.querySelector("header.top"), cmdk = document.getElementById("cmdk");
    if (bar && cmdk && cmdk.parentNode === bar) bar.insertBefore(b, cmdk);
    else if (bar) bar.appendChild(b);
    else { b.classList.add("corner"); document.body.appendChild(b); }
  }
  TL.start(s => {
    button();
    const a = s && s.about;
    let el = document.getElementById("tl-about");
    if (!a) { if (el) { el.remove(); shown = ""; } return; }
    const key = JSON.stringify(a);
    if (el && shown === key) return;
    ensureCss();
    if (!el) { el = document.createElement("div"); el.id = "tl-about"; document.body.appendChild(el); }
    shown = key;
    const esc = TL.esc;
    const head = `<div class="a-h"><img src="../common/icon.png" alt=""><div><b>Trucker Life</b>
      <span>v${esc(a.version || "")}${a.edition === "base" ? " · Base" : a.edition ? " · " + esc(a.edition) : ""}</span></div></div>`;
    // 2026-11-05 (the maintainer: "the description is very dry - I want the changes of this version and a summary of all our
    // research"): four views - About, What's new, Built on real life, Third-party notices
    const view = a.view || "open";
    const tabs = `<div class="a-t">${[["open", "About"], ["new", "What's new"], ["real", "Built on real life"],
      ["notices", "Third-party notices"]].map(([v, n]) => `<button data-v="${v}" class="${v === view ? "on" : ""}">${n}</button>`).join("")}</div>`;
    // 0.76.0 (the maintainer: "a newsletter through Patreon"): free Patreon members get every release post by email - we keep
    // no addresses ourselves
    const news = `<div class="a-v" style="display:flex;gap:10px;align-items:center;flex-wrap:wrap">
        <span style="flex:1;min-width:220px">Want the next release news by email? Join us on Patreon for free.</span>
        <button data-l="patreon">${TL_PICON.patreon || ""}Get free update emails</button></div>`;
    let inner;
    if (view === "notices") inner = `<pre>${esc(a.notices || "")}</pre>`;
    else if (view === "new") inner = news + ((a.whats_new || []).map((r, i) => `<div class="a-v"><b>v${esc(r.version)}</b>
        ${r.version === a.version ? `<span class="a-now">this version</span>` : ""}<span class="a-d">${esc(r.date || "")}</span>
        <ul>${r.lines.map((x, j) => `<li>${esc(x)}${r.soon && r.soon[j] ? ' <span style="display:inline-block;margin-left:6px;padding:0 7px;border-radius:9px;background:#FFB547;color:#111;font-size:.78em;font-weight:600">Coming soon</span>' : ""}</li>`).join("")}</ul></div>`).join("") || "<p>No notes for this version.</p>");
    else if (view === "real") inner = `<p>Trucker Life follows the real world wherever it can - the law, the weather, the
        prices, the roads. Every addon was built from public sources; here is what each one follows and where it comes from.</p>` +
        (a.real || []).map(r => `<div class="a-v"><b>${esc(r.name)}</b><p>${esc(r.why)}</p>
          <ul class="a-src">${r.sources.map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>`).join("");
    else inner = `${a.supporter ? `<div class="a-sup">Patreon supporter${a.tier ? " - " + esc(a.tier) : ""}. Thank you for keeping Trucker Life on the road!</div>` : ""}
          <p>Trucker Life brings the real world into American Truck Simulator. The weather outside your cab is the live
            weather at that place, with the radar, the clouds and the alerts. The radio plays the real local stations,
            heard as far as their transmitters reach.</p>
          <p>Everything else comes as addons you switch on and off - a tachograph that keeps your hours as the law counts
            them, walking in the cab and around the truck, the driver's needs, mechanical trouble, the CB, the law on the
            road, the economy and more - each one built on how it really works (see Built on real life). The Addons tab
            shows which are here and which are coming soon.</p>
          <p>Join Trucker Life on Patreon for free to get release news by email (the button in What's new).</p>
          <p>Made by Shadow1719. © 2026, all rights reserved.</p>
          <p style="color:#8b93a3">Not affiliated with SCS Software. American Truck Simulator is a trademark of SCS Software.</p>`;
    const body = `${tabs}<div class="a-m">${inner}</div>`;
    const links = (a.links || []).map(l => `<button data-l="${esc(l.id)}">${TL_PICON[l.id] || ""}${esc(NAMES[l.id] || l.id)}</button>`).join("");
    el.innerHTML = `<div class="a-c">${head}${body}<div class="a-b">${links}
      <button class="a-x" data-close="1">Close</button></div></div>`;
    el.onclick = e => { if (e.target === el) TL.send({a: "about", what: "close"}); };
    el.querySelectorAll("[data-l]").forEach(b => b.onclick = () => TL.send({a: "promo", what: "open", link: b.dataset.l}));
    el.querySelectorAll("[data-close]").forEach(b => b.onclick = () => { el.remove(); shown = ""; TL.send({a: "about", what: "close"}); });
    el.querySelectorAll("[data-v]").forEach(b => b.onclick = () => TL.send({a: "about", what: b.dataset.v}));
  });
})();

// 0.73.83: opened the app before the game? one button to launch ATS. Hidden once the game is attached.
(function () {
  let css = false;
  function ensureCss() {
    if (css) return; css = true;
    const s = document.createElement("style");
    s.textContent = `
      #tl-play{position:fixed;left:18px;bottom:18px;z-index:55;padding:10px 18px;border:none;border-radius:999px;
        background:#4FE3A6;color:#07130d;font:600 14px "Segoe UI",system-ui,sans-serif;cursor:pointer;
        box-shadow:0 10px 30px rgba(0,0,0,.45);transition:opacity .2s,filter .2s}
      #tl-play:hover{filter:brightness(1.06)}
      #tl-play[disabled]{opacity:.6;cursor:default}
      #tl-play.in-bar{position:static;padding:7px 14px;font-size:13px;box-shadow:none;margin-left:-12px;white-space:nowrap;flex:none}
      #tl-play.in-dev{position:static;display:block;margin:8px 0 4px;padding:6px 12px;font-size:12px;box-shadow:none}
      .top:has(#tl-play.in-bar) .cmdk{width:auto} .top:has(#tl-play.in-bar) .cmdk span:nth-child(2){display:none}`;
    document.head.appendChild(s);
  }
  TL.start(s => {
    const connected = s && s.game && s.game.connected;
    let el = document.getElementById("tl-play");
    if (connected) { if (el) el.remove(); return; }       // game is live - no launch button needed
    const ro = TL.lang() === "ro";
    ensureCss();
    if (!el) {
      el = document.createElement("button"); el.id = "tl-play";
      // 0.74.15 (the maintainer: "Start game must NOT cover anything"): in the top bar next to the game status when the skin
      // has one (v6), else the old corner
      const live = document.getElementById("live"), bar = document.querySelector("header.top");
      const model = document.getElementById("model");                 // v7: on the device, under its model name
      if (bar && live) { el.classList.add("in-bar"); live.after(el); }
      else if (model) { el.classList.add("in-dev"); model.after(el); }
      else document.body.appendChild(el);
      el.onclick = () => {
        el.disabled = true; el.textContent = ro ? "Se pornește…" : "Starting…";
        TL.send({a: "action", f: "newprofile", id: "start_game"});
        setTimeout(() => { el.disabled = false; el.textContent = ro ? "▶ Pornește jocul" : "▶ Start game"; }, 6000);
      };
    }
    if (!el.disabled) el.textContent = ro ? "▶ Pornește jocul" : "▶ Start game";
  });
})();

// 0.57: the pre-trip walk-around, drawn from above (truck faces up). walk = snapshot.duty.walk; theme = colours.
TL.walkSVG = function (walk, th) {
  if (!walk) return "";
  const X = x => 30 + x * 2.4, Y = y => 20 + y * 4.2, n = walk.steps.length;
  const t = Math.max(0, (Date.now() / 1000 - walk.started) / Math.max(1, walk.seconds));
  let g = "";
  g += `<rect x="${X(30)}" y="${Y(2)}" width="${X(70) - X(30)}" height="${Y(28) - Y(2)}" rx="10" fill="${th.body}" stroke="${th.line}" stroke-width="2"/>`;
  g += `<rect x="${X(36)}" y="${Y(5)}" width="${X(64) - X(36)}" height="${Y(9) - Y(5)}" rx="3" fill="${th.glass}"/>`;
  g += `<rect x="${X(33)}" y="${Y(28)}" width="${X(67) - X(33)}" height="${Y(44) - Y(28)}" fill="${th.frame}" stroke="${th.line}"/>`;
  g += `<circle cx="${X(50)}" cy="${Y(37)}" r="9" fill="none" stroke="${th.accent}" stroke-width="2"/>`;
  g += `<rect x="${X(28)}" y="${Y(42)}" width="${X(72) - X(28)}" height="${Y(96) - Y(42)}" rx="4" fill="${th.trailer}" stroke="${th.line}" stroke-width="2"/>`;
  for (let i = 0; i < 5; i++) g += `<line x1="${X(32)}" x2="${X(68)}" y1="${Y(50 + i * 10)}" y2="${Y(50 + i * 10)}" stroke="${th.line}" stroke-dasharray="3 5" opacity=".6"/>`;
  [[27, 12], [73, 12], [27, 33], [73, 33], [27, 82], [73, 82], [27, 89], [73, 89]].forEach(([x, y]) =>
    g += `<rect x="${X(x) - 6}" y="${Y(y) - 13}" width="12" height="26" rx="3" fill="${th.tire}" stroke="${th.line}"/>`);
  const pts = walk.steps.map(s => [X(s.x), Y(s.y)]);
  g += `<path d="M${pts.map(p => p.join(",")).join(" L")}" fill="none" stroke="${th.path}" stroke-width="1.5" stroke-dasharray="2 6"/>`;
  walk.steps.forEach((s, i) => {
    const done = i < walk.step || walk.done, cur = i === walk.step && !walk.done;
    g += `<circle cx="${pts[i][0]}" cy="${pts[i][1]}" r="${cur ? 11 : 9}" fill="${done ? th.ok : cur ? th.accent : th.dot}" stroke="${done ? th.ok : th.accent}" stroke-width="2"/>`;
    if (done) g += `<text x="${pts[i][0]}" y="${pts[i][1] + 4}" font-size="12" font-weight="700" text-anchor="middle" fill="${th.bg}">✓</text>`;
    else g += `<text x="${pts[i][0]}" y="${pts[i][1] + 4}" font-size="10" font-weight="700" text-anchor="middle" fill="${cur ? th.bg : th.line}">${i + 1}</text>`;
  });
  if (!walk.done) {
    const seg = Math.max(0, Math.min(n - 1, walk.step)), f = Math.min(1, Math.max(0, (t * n - seg) * 1.6));
    const a = pts[Math.max(0, seg - 1)], b = pts[seg], px = a[0] + (b[0] - a[0]) * f, py = a[1] + (b[1] - a[1]) * f;
    const bob = Math.sin(Date.now() / 90) * 2;
    g += `<circle cx="${px}" cy="${py + bob - 8}" r="5" fill="${th.walker}"/><rect x="${px - 4}" y="${py + bob - 3}" width="8" height="12" rx="3" fill="${th.walker}"/>`;
    g += `<circle cx="${px}" cy="${py + bob}" r="22" fill="none" stroke="${th.walker}" opacity=".25"/>`;
  }
  return `<svg viewBox="0 0 300 440" width="100%" style="max-height:62vh">${g}</svg>`;
};
TL.duty = st => TL.send({a: "duty", status: st});

// 0.73.84: a short in-game date (e.g. "Thu 29 Oct") from snapshot.game.date (ISO) + weekday. "" when unknown.
TL.gameDate = function (s) {
  const d = s && s.game && s.game.date;
  if (!d) return "";
  const p = String(d).split("-");
  if (p.length !== 3) return "";
  const ro = TL.lang() === "ro";
  const mo = (ro ? ["ian", "feb", "mar", "apr", "mai", "iun", "iul", "aug", "sep", "oct", "nov", "dec"]
                 : ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])[(+p[1]) - 1] || "";
  const wd = s.game.weekday;
  const dn = wd != null ? (ro ? ["Lun", "Mar", "Mie", "Joi", "Vin", "Sâm", "Dum"]
                              : ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])[wd] + " " : "";
  return `${dn}${+p[2]} ${mo}`.trim();
};

// 0.59: one map per page, fed by the snapshot; the live reading as text
TL.mapMount = function (el, s, extra = {}) {
  if (!el || typeof TLMap === "undefined") return null;
  if (!TL.mapAllowed(s)) {
    el.innerHTML = `<p style="padding:24px">${TL.esc(TL.mapOnly())}</p>`;
    el._map = null;
    return null;
  }
  const o = s.map?.opts || {};
  const keys = {precip: "map_precip", clouds: "map_clouds", alerts: "map_alerts", route: "map_route", wind: "map_wind", temp: "map_temp",
                trail: "map_trail"};
  const opts = {base: extra.base || o.map_base || "dark", radar: o.map_radar || "rainviewer", radarStyle: o.map_radar_style || "blue",
    view: o.map_view, onView: view => TL.send({a: "map_view", view}),
    night: !!o.map_night, dusk: typeof o.map_dusk === "number" ? o.map_dusk : null, route: o.map_route !== false, alerts: o.map_alerts !== false, clouds: o.map_clouds !== false,
    precip: o.map_precip !== false, opacity: o.map_opacity || 0.7, lang: TL.lang(),
    wind: o.map_wind !== false, temp: o.map_temp === true, trail: o.map_trail !== false, units: s.units,
    labels: {radar: TL.t("radar"), real: TL.t("real")}, routeColor: extra.routeColor,
    onToggle: (k, v) => keys[k] && TL.send({a: "set", key: keys[k], value: v}),
    // 2026-11-06 (the maintainer: "a manual day / night switch + auto"): the map's ◐ / ☀ / ☾ button
    daynight: o.map_daynight || null,
    onDayNight: m => { TL.send({a: "set", key: "map_night_auto", value: m === "auto"});
                       TL.send({a: "set", key: "map_base", value: m === "night" ? "dark" : "light"}); }};
  if (!el._map) el._map = new TLMap.Map(el, opts); else el._map.set(opts);
  const lbl = {truck: TL.t("truckpos")};
  const m = s.map ? JSON.parse(JSON.stringify(s.map)) : null;
  if (m && m.truck) m.truck.label = m.truck.label || lbl.truck;
  el._map.update(m);
  return el._map;
};
TL.mapAllowed = s => s?.map?.source === "live";
TL.mapOnly = () => TL.lang() === "ro" ? "Harta radar este disponibilă doar cu vremea pe LIVE." : "Radar map is available only with LIVE weather.";
TL.gameWx = function (s) {           // the weather the game gets / would get, from the chosen source
  const m = s.map || {}, ro = TL.lang() === "ro";
  if (m.source === "off") return ro ? "Vremea pentru joc: oprită" : "Weather for the game: off";
  const w = m.source === "app" ? m.app : m.live;
  const src = m.source === "app" ? (ro ? "din aplicație" : "app") : "live";
  if (!w) return `${ro ? "Vremea pentru joc" : "Weather for the game"} (${src}): …`;
  const c = m.control || {};
  const ST = {off: ["off", "oprit"], idle: ["waiting", "în așteptare"], old_probe: ["Trucker Life Core update needed", "necesită actualizarea Trucker Life Core"],
    no_probe: ["no Trucker Life Core", "fără Trucker Life Core"], multiplayer: ["multiplayer: no writes", "multiplayer: fără scrieri"],
    sent: ["sent", "trimis"], refused: ["refused", "refuzat"], applied: ["applied, not confirmed yet", "aplicat, neconfirmat încă"],
    confirmed: ["confirmed in game", "confirmat în joc"], not_confirmed: ["not confirmed", "neconfirmat"], released: ["released", "eliberat"]};
  const how = !c.apply ? (ro ? "doar jurnal" : "log only") : ((ST[c.status] || [c.status || "", c.status || ""])[ro ? 1 : 0] + (c.status === "refused" && c.reason ? ` (${c.reason})` : ""));
  return `${ro ? "Vremea pentru joc" : "Weather for the game"} (${src}): ${ro ? w.ro : w.en} → ${m.game === "bad" ? (ro ? "vreme rea" : "bad") : (ro ? "frumos" : "nice")} · ${how}`;
};
TL.liveText = function (s) {
  const ro = TL.lang() === "ro";
  const l = s.map?.live;
  if (!l) {
    const statuses = {position_unknown: ["Waiting for truck position", "Aștept poziția camionului"],
      unavailable: ["Radar unavailable", "Radar indisponibil"], no_coverage: ["No radar coverage", "Fără acoperire radar"],
      stale: ["Radar data is stale", "Datele radar sunt învechite"]};
    return s.map?.mode === "off" ? "—" : (statuses[s.map?.radar?.status] || ["Waiting for radar", "Aștept radarul"])[ro ? 1 : 0];
  }
  return `${ro ? l.ro : l.en} · ${l.place}${l.source === "radar" ? (ro ? " · poziție estimată" : " · estimated position") : ""}${typeof l.temp === "number" ? ` · ${Math.round(l.temp)}°C` : ""}${typeof l.temp_real === "number" && Math.round(l.temp_real) !== Math.round(l.temp) ? (ro ? ` (real acum ${Math.round(l.temp_real)}°C)` : ` (real now ${Math.round(l.temp_real)}°C)`) : ""}${l.mm ? ` · ${l.mm} mm` : ""}`;
};
