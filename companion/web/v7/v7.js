// v7 "Logbook": the app as a paper driver's log on a desk + an old LCD unit. Data = the app's snapshot only.
(() => {
const {$, $$, esc, hm, usd, usd0, t} = TL;
const TABS = [["drive", "#F2C14E"], ["log", "#9CC5A1"], ["money", "#E8A598"], ["truck", "#A9C3E0"], ["map", "#C9B8E8"], ["cal", "#E9D58A"], ["fleet", "#B8D8C8"], ["setup", "#D9CFB8"]];
let tab = (location.hash.slice(1) || localStorage.getItem("v7tab") || "drive"), S = null, sig = "";
function fit() { const k = Math.min(innerWidth / 1440, innerHeight / 900); const st = $("#stage");
  st.style.transform = `scale(${k})`; st.style.left = `${(innerWidth - 1440 * k) / 2}px`; st.style.top = `${(innerHeight - 900 * k) / 2}px`; }
addEventListener("resize", fit); fit();
function go(x) { if (x === "map" && !TL.mapAllowed(S)) return; tab = x; sig = ""; try { localStorage.setItem("v7tab", x); } catch (e) {} if (S) render(S); }
const RO = () => TL.lang() === "ro";
const W = s => RO() ? s[1] : s[0];
const field = (lbl, val, w) => `<div class="fld" style="width:${w}px"><div class="pen">${esc(val || " ")}</div><div class="lbl">${esc(lbl)}</div></div>`;
const cells = (v, n = 10) => `<span class="cells">${Array.from({length: n}, (_, i) => `<span class="${i < Math.round(v / 100 * n) ? "on" : ""}"></span>`).join("")}</span>`;
const DAYS = [["MON", "LUN"], ["TUE", "MAR"], ["WED", "MIE"], ["THU", "JOI"], ["FRI", "VIN"], ["SAT", "SÂM"], ["SUN", "DUM"]];

function tabs() {
  const names = {map: ["MAP", "HARTĂ"], drive: ["DRIVE", "DRUM"], log: ["LOG", "JURNAL"], money: ["MONEY", "BANI"], truck: ["TRUCK", "CAMION"], cal: ["CALENDAR", "CALENDAR"], fleet: ["FLEET", "FLOTĂ"], setup: ["SETUP", "SETĂRI"]};
  $("#tabs").innerHTML = TABS.map(([k, c]) => `<div class="tab ${k === tab ? "on" : ""}" data-t="${k}" style="background:${c}">${W(names[k])}</div>`).join("");
  $$("#tabs .tab").forEach(e => { e.onclick = () => go(e.dataset.t); const blocked = e.dataset.t === "map" && !TL.mapAllowed(S);
    e.setAttribute("aria-disabled", String(blocked)); e.style.opacity = blocked ? ".4" : ""; e.title = blocked ? TL.mapOnly() : ""; });
}

// ---- the paper log grid (the in-game day so far: driving / not driving - all the app knows) -------------------------
function logGrid(h) {
  const gx = 132, gw = 610, rowh = 30, X = m => gx + m / 1440 * gw, R = ["1. OFF DUTY", "2. SLEEPER BERTH", "3. DRIVING", "4. ON DUTY (not driving)"];
  const RR = ["1. LIBER", "2. CUȘETĂ", "3. CONDUS", "4. ÎN SERVICIU (fără condus)"];
  let g = `<rect x="${gx}" y="0" width="${gw}" height="${rowh * 4}" fill="none" stroke="#C2412D" stroke-width="1.4"/>`;
  for (let i = 1; i < 4; i++) g += `<line x1="${gx}" x2="${gx + gw}" y1="${i * rowh}" y2="${i * rowh}" stroke="#C2412D"/>`;
  for (let hh = 0; hh <= 24; hh++) {
    g += `<line x1="${X(hh * 60)}" x2="${X(hh * 60)}" y1="0" y2="${rowh * 4}" stroke="#C2412D" opacity=".85"/>`;
    g += `<text x="${X(hh * 60)}" y="-6" font-size="9" fill="#C2412D" text-anchor="middle" font-family="Segoe UI, DejaVu Sans">${hh % 24 === 0 ? "M" : hh === 12 ? "N" : hh % 12}</text>`;
    if (hh < 24) for (const q of [1, 2, 3]) for (let r = 0; r < 4; r++) { const L = q === 2 ? 8 : 5;
      g += `<line x1="${X(hh * 60 + q * 15)}" x2="${X(hh * 60 + q * 15)}" y1="${r * rowh + rowh - L}" y2="${r * rowh + rowh}" stroke="#C2412D" stroke-width=".7"/>`; }
  }
  (RO() ? RR : R).forEach((n, i) => g += `<text x="${gx - 8}" y="${i * rowh + 19}" font-size="9.5" text-anchor="end" fill="#6b4a3a" font-family="Segoe UI, DejaVu Sans">${n}</text>`);
  g += `<text x="${gx + gw + 14}" y="-6" font-size="9" fill="#C2412D" font-family="Segoe UI, DejaVu Sans">${RO() ? "TOTAL ORE" : "TOTAL HRS"}</text>`;
  for (let i = 0; i < 5; i++) g += `<line x1="${gx + gw + 10}" x2="${gx + gw + 84}" y1="${i * rowh}" y2="${i * rowh}" stroke="#C2412D" stroke-width=".8"/>`;
  let drv = 0;
  const D = S && S.duty;
  if (D && D.on && D.now_of_day != null) {
    const ys = {off: rowh / 2, sleeper: rowh * 1.5, driving: rowh * 2.5, on: rowh * 3.5}, segs = [];
    Object.entries(D.rows).forEach(([r, list]) => list.forEach(([a, b]) => segs.push([a, b, ys[r]])));
    segs.sort((p, q) => p[0] - q[0]);
    if (segs.length) {
      let d = `M${X(segs[0][0]).toFixed(1)},${segs[0][2]}`;
      segs.forEach(([a, b, y], i) => { d += ` L${(X(a) + Math.sin(i * 7.3) * .5).toFixed(1)},${(y + Math.cos(i * 3.1)).toFixed(1)} L${X(b).toFixed(1)},${y}`; });
      g += `<path d="${d}" fill="none" stroke="#1D3F8F" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>`;
    }
    ["off", "sleeper", "driving", "on"].forEach((r, i) => g += `<text x="${gx + gw + 22}" y="${i * rowh + 22}" font-size="19" fill="#1D3F8F" font-family="Ink Free, Segoe Print, DejaVu Serif">${hm(D.totals[r])}</text>`);
    g += `<text x="${gx + gw + 22}" y="${rowh * 4 + 26}" font-size="19" fill="#1D3F8F" font-family="Ink Free, Segoe Print, DejaVu Serif">= ${hm(D.now_of_day)}</text>`;
    g += `<line x1="${X(D.now_of_day)}" x2="${X(D.now_of_day)}" y1="${rowh * 4}" y2="${rowh * 4 + 14}" stroke="#1D3F8F" stroke-width="1.3"/>`;
  } else if (h.known && h.today) {
    const yOff = rowh / 2, yDrv = 2 * rowh + rowh / 2; let pts = [[0, yOff]];
    h.today.forEach(([a, b]) => { pts.push([a, yOff], [a, yDrv], [b, yDrv], [b, yOff]); drv += b - a; });
    pts.push([h.now_of_day, pts[pts.length - 1][1]]);
    const d = "M" + pts.map(([m, y], i) => `${(X(m) + Math.sin(i * 7.3) * .5).toFixed(1)},${(y + Math.cos(i * 3.1) * 1).toFixed(1)}`).join(" L");
    g += `<path d="${d}" fill="none" stroke="#1D3F8F" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>`;
    const tot = [hm(h.now_of_day - drv), "", hm(drv), ""];
    tot.forEach((x, i) => g += `<text x="${gx + gw + 22}" y="${i * rowh + 22}" font-size="19" fill="#1D3F8F" font-family="Ink Free, Segoe Print, DejaVu Serif">${x}</text>`);
    g += `<text x="${gx + gw + 22}" y="${rowh * 4 + 26}" font-size="19" fill="#1D3F8F" font-family="Ink Free, Segoe Print, DejaVu Serif">= ${hm(h.now_of_day)}</text>`;
    g += `<line x1="${X(h.now_of_day)}" x2="${X(h.now_of_day)}" y1="${rowh * 4}" y2="${rowh * 4 + 14}" stroke="#1D3F8F" stroke-width="1.3"/>`;
  }
  return `<svg width="860" height="190" viewBox="0 -18 860 190" style="overflow:visible">${g}</svg>`;
}

function drive(s) {
  const j = s.job, h = s.hours, v = s.verdict;
  const date = TL.gameDate(s) || (s.game.weekday != null ? W(DAYS[s.game.weekday]) : "");
  const page = `<div class="hd"><div><div class="title">${RO() ? "JURNAL ZILNIC AL ȘOFERULUI" : "DRIVER'S DAILY LOG"}</div>
      <div class="lbl" style="margin-top:4px">${RO() ? "O ZI CALENDARISTICĂ — 24 DE ORE" : "ONE CALENDAR DAY — 24 HOURS"}</div></div>
      <div class="stamp" style="margin-top:6px;${h.known && h.drive_left_signed < 0 ? "" : "color:#2d6b3c;border-color:#2d6b3c"}">${h.known ? (h.drive_left_signed < 0 ? (RO() ? "PESTE ORE" : "OVER HOURS") : (RO() ? "LEGAL ✓" : "LEGAL ✓")) : "—"}</div></div>
    <div class="flds">${field(RO() ? "Data (în joc)" : "Date (in game)", date, 170)}${field(RO() ? "Distanța cursei" : "Trip distance", j.on ? j.dist : "", 130)}
      ${field(RO() ? "Camion" : "Truck / tractor", j.truck, 220)}${field(RO() ? "Ora în joc" : "Game time", s.game.clock, 120)}
      ${field(RO() ? "De la" : "From", j.on ? j.from : "", 250)}${field(RO() ? "La" : "To", j.on ? j.to : "", 230)}
      ${field(RO() ? "Încărcătură" : "Shipping doc / load", j.on ? `${j.cargo} ${j.mass} · ${usd0(j.pay)}` : (RO() ? "fără cursă" : "no load"), 330)}</div>
    <div style="margin:46px 0 0 -4px">${logGrid(h)}</div>
    <div class="lines" style="position:absolute;left:44px;top:620px;width:430px"><div class="lbl" style="margin-bottom:6px">${RO() ? "Observații" : "Remarks"}</div>
      <div class="ln pen" style="font-size:18px;color:#5b5446">${s.duty && s.duty.on ? (s.duty.pretrip_today ? (RO() ? "Pre-trip făcut ✓" : "Pre-trip done ✓") : (RO() ? "Pre-trip: încă nu (⌫)" : "Pre-trip: not yet (⌫)")) : esc(s.game.city || "")}</div>
      <div class="ln pen" style="font-size:18px;color:#5b5446">${h.known ? `${RO() ? "Săptămâna" : "Week"} ${h.text.week} / ${h.text.week_max}` : ""}</div>
      <div class="ln pen" style="font-size:18px;color:#5b5446">${j.on && j.left_min ? `${RO() ? "Termen" : "Due"} ${esc(j.to)} — ${j.left}` : ""}</div></div>
    <div class="post" style="left:520px;top:590px"><div class="lbl" style="color:#7a6420">${RO() ? "Acum" : "Now"} · ${s.game.clock}${v.more ? ` · +${v.more}` : ""}</div>
      <div class="pen" style="margin-top:8px;${v.level === "bad" ? "color:#a3261a" : ""}">${esc(v.text)}</div>${v.detail ? `<div style="font:13px var(--sans);color:#6b5a20;margin-top:8px">${esc(v.detail)}</div>` : ""}</div>
    <div class="ring" style="left:600px;top:-40px"></div>`;
  const left = h.known ? hm(h.drive_left_signed) : "-:--";
  const n = s.needs || {}, m = s.money || {};          // FW-01: null without those addons
  const dev = `<div class="lcd"><div>${RO() ? "CONDUS RĂMAS AZI" : "DRIVING LEFT TODAY"}</div><div style="margin-top:10px">${SEG(left.padStart(5, " "), {w: 46, h: 84, t: 10, gap: 12})}</div>
      <div style="display:flex;justify-content:space-between;margin-top:6px;font-size:13.5px"><span>${h.known ? (h.resting ? `${RO() ? "ODIHNĂ" : "REST"} ${h.text.rest}` : `${RO() ? "AZI" : "DAY"} ${h.text.day}`) : (RO() ? "ORE NECUNOSCUTE" : "HOURS UNKNOWN")}</span>
      <span>${h.known ? `${RO() ? "SĂPT" : "WEEK"} ${h.text.week}` : ""}</span></div></div>
    <div class="lcd" style="line-height:1.6">${n.on ? Object.entries(n.levels).map(([k, v]) => `<div>${t(k).toUpperCase().slice(0, 7).padEnd(8, " ")}${cells(v)} ${String(Math.round(v)).padStart(3, " ")}</div>`).join("") : "NEEDS OFF"}
      <div style="font-size:13px;margin-top:2px">&gt; ${esc((n.reach || t("nothingreach")).toUpperCase())}</div></div>
    <div class="lcd"><div style="display:flex;justify-content:space-between"><span>BANK $</span><span style="font-size:12.5px">${m.pending_count ? `${RO() ? "AȘTEAPTĂ" : "PEND"} ${(m.pending_cents / 100).toFixed(2)} ×${m.pending_count}` : (m.linked ? "LINKED" : "NOT LINKED")}</span></div>
      <div style="margin-top:6px">${SEG(m.bank != null ? String(m.bank).slice(-7).padStart(6, " ") : "     -", {w: 22, h: 40, t: 5, gap: 7})}</div></div>
    <div class="leds"><span><i class="${s.game.connected && !s.game.mp ? "g" : ""}"></i>ATS LIVE</span><span><i class="${m.linked ? "a" : ""}"></i>BANK</span>
      <span><i class="${s.game.mp ? "r" : ""}"></i>MP LOCK</span><span><i class="${s.cb.length ? "r" : ""}"></i>CH 19</span></div>
    ${dutyKeys(s)}
    <div class="keys">${TL.KEYS.slice(0, 8).map(([k, a, en, ro]) => `<button class="key" data-a="${a}"><b>${esc(k)}</b>${(RO() ? ro : en).toUpperCase()}</button>`).join("")}</div>`;
  return [page, dev, ""];
}

function dutyKeys(s) {
  const d = s.duty; if (!d || !d.on) return "";
  const sts = [["off", "OFF"], ["sleeper", "SB"], ["on", "ON"]].concat(d.yard ? [["yard", "YM"]] : [], d.pc ? [["pc", "PC"]] : []);
  return `<div class="dkeys">${sts.map(([k, a]) => `<button class="dkey ${d.status === k && !d.walk ? "on" : ""}" data-st="${k}"><i></i>${a}</button>`).join("")}
    ${d.pretrip ? `<button class="dkey pre ${d.walk ? "on" : ""}" data-st="pretrip"><i></i>PRE ⌫</button>` : ""}</div>`;
}

function log(s) {
  const h = s.hours, n = s.needs || {};
  const row = (a, used, max, f) => `<tr><td class="d">${a}</td><td>${used}</td><td class="n">${max}</td><td class="n cr">${f}</td></tr>`;
  const page = `<div class="hd"><div><div class="title">${RO() ? "REZUMAT ORE ȘI CABINĂ" : "HOURS RECAP & CAB"}</div><div class="lbl" style="margin-top:4px">${RO() ? "Din tahograful aplicației" : "From the app's tachograph"}</div></div></div>
    <table class="led"><tr><th>${RO() ? "Perioada" : "Period"}</th><th>${RO() ? "Condus" : "Driven"}</th><th style="text-align:right">${RO() ? "Limită" : "Limit"}</th><th style="text-align:right">${RO() ? "Rămas" : "Left"}</th></tr>
    ${h.known ? row(t("day"), h.text.day, h.text.day_max, hm(h.day_max - h.day)) + row(t("week"), h.text.week, h.text.week_max, hm(h.week_max - h.week)) + row(t("two"), h.text.two_weeks, h.text.two_weeks_max, hm(h.two_weeks_max - h.two_weeks)) : `<tr><td colspan="4">${t("hoursunknown")}</td></tr>`}</table>
    <div class="sec" style="margin-top:34px">${RO() ? "INVENTAR CABINĂ" : "CAB INVENTORY"}</div>
    <table class="led" style="margin-top:6px"><tr><th>${RO() ? "Articol" : "Item"}</th><th style="text-align:right">${t("reach")}</th><th style="text-align:right">${t("stored")}</th><th style="text-align:right">${t("bag")}</th></tr>
    ${(n.supplies || []).map(x => `<tr><td>${esc(x.name)}</td><td class="n">${x.reach != null ? x.reach + "/" + x.cap : "–"}</td><td class="n">${x.scap ? x.stored + "/" + x.scap : "–"}</td><td class="n">${x.bag ? "✓" : ""}</td></tr>`).join("")}</table>
    ${n.food_pending ? `<div class="stamp" style="margin-top:22px">${RO() ? "MÂNCARE LA OPRIRE" : "FOOD AT NEXT STOP"}</div>` : ""}`;
  const dev = `<div class="lcd" style="line-height:1.7"><div>${RO() ? "STARE ȘOFER" : "DRIVER STATUS"}</div><div>${esc((s.cond ? s.cond.text : "—").toUpperCase())}</div>
    ${n.on ? Object.entries(n.levels).map(([k, v]) => `<div>${t(k).toUpperCase().slice(0, 7).padEnd(8, " ")}${cells(v)} ${String(Math.round(v)).padStart(3, " ")}</div>`).join("") : ""}</div>`;
  return [page, dev, ""];
}

function money(s) {
  const m = s.money || {entries: []}, L = RO() ? 1 : 0;
  m.entries = m.entries || [];
  const rows = m.entries.map(e => `<tr><td class="d">${esc((e.day || "").slice(5))}</td><td>${esc(e.note || (TL.CAT[e.cat] || [e.cat, e.cat])[L])}${e.where ? ` — ${esc(e.where)}` : ""}</td>
    <td class="n">${e.income ? "" : (e.cents / 100).toFixed(2)}</td><td class="n cr">${e.income ? (e.cents / 100).toFixed(2) : ""}</td></tr>`).join("");
  const empty = Array.from({length: Math.max(0, 12 - m.entries.length)}, () => `<tr><td class="d"></td><td></td><td class="n"></td><td class="n"></td></tr>`).join("");
  const page = `<div class="hd"><div><div class="title">${RO() ? "REGISTRU DE CHELTUIELI" : "EXPENSE LEDGER"}</div><div class="lbl" style="margin-top:4px">${m.entries.length ? "" : t("nolg")}</div></div>
      <div class="stamp" style="${m.linked ? "color:#2d6b3c;border-color:#2d6b3c;" : ""}transform:rotate(4deg)">${m.linked ? (RO() ? "BANCĂ LEGATĂ" : "BANK LINKED") : (RO() ? "NELEGATĂ" : "NOT LINKED")}</div></div>
    <table class="led"><tr><th>${RO() ? "Data" : "Date"}</th><th>${RO() ? "Detalii" : "Particulars"}</th><th style="text-align:right">${RO() ? "Plăți $" : "Debit $"}</th><th style="text-align:right">${RO() ? "Încasări $" : "Credit $"}</th></tr>${rows}${empty}</table>
    <div style="display:flex;gap:40px;margin-top:20px;align-items:flex-end">
      ${m.d30 ? `<div><div class="lbl">${t("spent")} · ${t("d30")}</div><div class="pen" style="font-size:26px">${usd(m.d30.spent)}</div></div><div><div class="lbl">${t("earned")} · ${t("d30")}</div><div class="pen" style="font-size:26px;color:#2d6b3c">${usd(m.d30.earned)}</div></div>` : ""}
      <div style="margin-left:auto"><div class="lbl">${RO() ? "Sold" : "Balance carried"}</div><div class="pen" style="font-size:30px">${m.bank != null ? usd0(m.bank) : "–"}</div></div></div>`;
  const dev = `<div class="lcd vfd"><div style="display:flex;justify-content:space-between"><span>BALANCE $</span><span>${m.linked ? "LINKED" : "--"}</span></div>
    <div style="margin-top:10px">${SEG(m.bank != null ? String(m.bank).slice(-7).padStart(6, " ") : "     -", {w: 26, h: 46, t: 6, gap: 8, on: "#FFB64A", off: "rgba(255,182,74,.07)"})}</div>
    <div style="margin-top:10px">${m.pending_count ? `${RO() ? "AȘTEAPTĂ" : "PENDING"} ${(m.pending_cents / 100).toFixed(2)} ×${m.pending_count}` : (RO() ? "NIMIC ÎN AȘTEPTARE" : "NOTHING PENDING")}</div></div>`;
  const rc = m.entries.filter(e => !e.income).slice(0, 2);
  const extra = rc.map((e, i) => `<div class="rcpt" style="left:${1010 + i * 140}px;top:${380 + i * 230}px;transform:rotate(${i ? 5 : -3}deg)"><div class="c"><b>${esc((e.where || "TRUCK STOP").toUpperCase())}</b></div><hr>
    <div class="r"><span>${esc((e.note || (TL.CAT[e.cat] || [e.cat])[0]).toUpperCase())}</span></div><hr><div class="r"><b>TOTAL</b><b>${usd(e.cents)}</b></div><div class="c" style="margin-top:6px">${esc(e.day || "")}</div></div>`).join("");
  return [page, dev, extra];
}

function truck(s) {
  const j = s.job, mark = p => p >= 15 ? "✗" : p >= 5 ? "!" : "✓";
  const page = `<div class="hd"><div><div class="title">${RO() ? "RAPORT DE INSPECȚIE A VEHICULULUI" : "DRIVER VEHICLE INSPECTION REPORT"}</div><div class="lbl" style="margin-top:4px">${esc(j.truck || "")}</div></div></div>
    <div class="flds">${field(RO() ? "Încărcătură" : "Load", j.on ? `${j.cargo} ${j.mass}` : (RO() ? "fără cursă" : "no load"), 300)}${field(RO() ? "Traseu" : "Route", j.on ? `${j.from} → ${j.to}` : "", 420)}
      ${field(RO() ? "Plată" : "Pay", j.on ? usd0(j.pay) : "", 140)}${field(RO() ? "Timp rămas" : "Time left", j.on ? j.left : "", 140)}${field(t("fuel"), j.fuel, 160)}</div>
    <table class="led" style="margin-top:26px"><tr><th>${RO() ? "Componentă" : "Item"}</th><th style="text-align:right">${RO() ? "Uzură" : "Wear"}</th><th style="text-align:center">${RO() ? "Stare" : "Condition"}</th></tr>
    ${(j.wear || []).map(w => `<tr><td>${w.group === "trailer" ? t("trailer") : t("tractor")} · ${esc(w.part)}</td><td class="n">${w.pct}%</td><td style="text-align:center"><span class="pen" style="font-size:22px;color:${w.pct >= 15 ? "#a3261a" : w.pct >= 5 ? "#9a6b00" : "#1D3F8F"}">${mark(w.pct)}</span></td></tr>`).join("")}</table>
    ${j.worst && j.worst.pct >= 15 ? `<div class="stamp" style="margin-top:20px">${RO() ? "NECESITĂ REPARAȚIE" : "NEEDS REPAIR"}</div>` : `<div class="stamp" style="margin-top:20px;color:#2d6b3c;border-color:#2d6b3c">${RO() ? "SATISFĂCĂTOR" : "SATISFACTORY"}</div>`}`;
  const dev = `<div class="lcd" style="line-height:1.7"><div>${RO() ? "MOTORINĂ" : "FUEL"} ${esc(j.fuel)}</div><div>${RO() ? "CEL MAI UZAT" : "WORST"} ${j.worst ? esc(j.worst.part.toUpperCase()) + " " + j.worst.pct + "%" : "--"}</div></div>`;
  return [page, dev, ""];
}

function atlas(s) {
  const m = s.map || {}, l = m.live;
  $("#atl_t").textContent = (RO() ? "ATLAS RUTIER — VREMEA REALĂ ACUM" : "ROAD ATLAS — REAL WEATHER NOW");
  $("#atl_n").textContent = t("real") + " · " + (RO() ? "trage cu mouse-ul, rotița = zoom" : "drag to move, wheel to zoom");
  if (m.opts && m.opts.map_on === false) { $("#v7map").innerHTML = `<p class="pen" style="padding:30px">${esc(TL.S[TL.lang()].map_on[0])}: ${t("off2")}</p>`; $("#v7map")._map = null; }
  else TL.mapMount($("#v7map"), s, {routeColor: "#C2412D"});
  const dev = `<div class="lcd" style="line-height:1.7"><div>${RO() ? "VREMEA LIVE" : "LIVE WEATHER"}</div><div>${esc((l ? (RO() ? l.ro : l.en) : "--").toUpperCase())}</div>
    <div style="font-size:13px">${esc(l ? l.place.toUpperCase() : "")}</div>
    <div style="font-size:13px">${esc(TL.gameWx(s).toUpperCase())}</div></div>
    <div class="dkeys" style="grid-template-columns:repeat(3,1fr)">${["app", "live", "off"].map(x => `<button class="dkey ${m.source === x ? "on" : ""}" data-src="${x}"><i></i>${x.toUpperCase()}</button>`).join("")}</div>`;
  return ["", dev, ""];
}

function setup(s) {
  // 0.69: the whole checklist = every setting of the app (common/settings.js), drawn on this paper
  const html = `<div class="hd"><div><div class="title">${RO() ? "LISTĂ DE VERIFICARE ÎNAINTE DE CURSĂ" : "PRE-TRIP SETUP"}</div><div class="lbl" style="margin-top:4px">${RO() ? "Bifează, scrie valorile. Ce cere ATS închis se aplică cu ștampila." : "Tick what you want, write the numbers. What needs ATS closed is applied with the stamp."}</div></div></div><div id="sfroot" class="sfwrap"></div>`;
  const skins = ["v6", "v7"], cur = s.skin;
  const dev = `<div class="lcd" style="line-height:1.7"><div>${RO() ? "NIVEL" : "LEVEL"}&nbsp;&nbsp; ${esc(String(s.level).toUpperCase())}</div><div>${RO() ? "ASPECT" : "LOOK"}&nbsp;&nbsp;&nbsp; ${esc(cur.toUpperCase())} ${cur === "v7" ? "LOGBOOK" : "SHIFT"}</div>
      <div style="font-size:13px">&gt; ${RO() ? "ROTEȘTE BUTONUL" : "TURN THE KNOB"}</div></div>
    <div class="knob" id="knob" style="--a:${[-30, 30][skins.indexOf(cur)] ?? 0}deg"></div>
    <div class="kl">${skins.map(k => `<span data-skin="${k}" class="${k === cur ? "on" : ""}">${k.toUpperCase()}</span>`).join("")}</div>`;
  return [html, dev, ""];
}

function bind(s) {
  $$(".key").forEach(b => b.onclick = () => { TL.send({a: "button", b: b.dataset.a}); b.classList.add("sent"); setTimeout(() => b.classList.remove("sent"), 900); });
  $$(".dkey[data-st]").forEach(b => b.onclick = () => TL.duty(b.dataset.st));
  $$(".dkey[data-src]").forEach(b => b.onclick = () => TL.send({a: "set", key: "wx_source", value: b.dataset.src}));
  $$("[data-skin]").forEach(b => b.onclick = () => TL.send({a: "set", key: "ui_skin", value: b.dataset.skin}));
  const k = $("#knob"); if (k) k.onclick = () => { const sk = ["v6", "v7"], i = sk.indexOf(s.skin); TL.send({a: "set", key: "ui_skin", value: sk[(i + 1) % 2]}); };
}

const THEME7 = {bg: "#F3EAD3", body: "#e9dfc4", glass: "#c9d6e2", frame: "#e9dfc4", trailer: "#efe6cc", tire: "#3b372f",
  line: "#6b6250", accent: "#C2412D", ok: "#1D3F8F", dot: "#F3EAD3", path: "#8b7e63", walker: "#1D3F8F"};
function walkFrame() {
  const w = S && S.duty && S.duty.walk, el = $("#walk");
  if (el) {
    el.style.display = w ? "block" : "none";
    if (w) {
      $("#w_title").textContent = (RO() ? "INSPECȚIE PRE-TRIP" : "PRE-TRIP INSPECTION") + ` · ${w.minutes} MIN`;
      $("#w_svg").innerHTML = TL.walkSVG(w, THEME7);
      $("#w_list").innerHTML = w.steps.map((x, i) => `<div class="wi"><span class="cb">${i < w.step || w.done ? `<svg width="30" height="30"><path d="M4,16 L11,24 L28,2" fill="none" stroke="#1D3F8F" stroke-width="3" stroke-linecap="round"/></svg>` : ""}</span><span style="${i === w.step && !w.done ? "font-weight:700" : ""}">${esc(x.text)}</span></div>`).join("");
      $("#w_lcd").innerHTML = w.done ? (RO() ? "INSPECȚIE GATA ✓" : "INSPECTION DONE ✓") + `<br>+${w.minutes} MIN` : `PRE-TRIP ${w.step + 1}/${w.steps.length}<br>${RO() ? "APOI" : "THEN"} +${w.minutes} MIN`;
    }
  }
  requestAnimationFrame(walkFrame);
}
requestAnimationFrame(walkFrame);

// 0.73.98: the calendar page - the shared component draws into #v7cal after the page is set
function cal(s) {
  const gd = TL.gameDate(s);
  return [`<div class="title" style="font-size:26px">${RO() ? "CALENDAR" : "CALENDAR"}</div><div id="v7cal"></div>`,
    `<div class="lcd">${esc(gd || "--")}<br>${esc(s.game.clock || "")}</div>`, ""];
}

// 0.74.15.2: the Fleet page (the maintainer: "v6 and v7 differ") - the shared component, like the calendar
function fleet(s) {
  return [`<div class="title" style="font-size:26px">${RO() ? "FLOTĂ" : "MY FLEET"}</div><div id="v7fleet"></div>`,
    `<div class="lcd">${RO() ? "DIN ULTIMUL SAVE" : "FROM THE LAST SAVE"}</div>`, ""];
}

let shown = 0;
function render(s) {
  if (!TL.mapAllowed(s)) { const el = $("#v7map"); if (el?._map) { el.innerHTML = ""; el._map = null; }
    if (tab === "map") tab = "drive"; }
  S = s; document.documentElement.lang = s.lang; $("#offline").textContent = t("offline");
  const m = (s.messages || []).filter(x => x.at > shown).pop();
  if (m) { shown = m.at; const el = $("#toast"); el.textContent = "> " + m.text.toUpperCase(); el.classList.add("on"); clearTimeout(el._t); el._t = setTimeout(() => el.classList.remove("on"), 5000); }
  // the setup page is built once and then only patched (typing a number must not be overwritten every second)
  const key = tab === "setup" ? JSON.stringify([s.lang, s.skin, s.level]) : null;
  if (key && key === sig && $("#sfroot")) { TLSet.render($("#sfroot"), s, {checklist: true, title: "INDEX"}); return; }
  sig = key || "";
  tabs();
  $("#atlas").style.display = tab === "map" ? "block" : "none";
  $("#page").style.display = tab === "map" ? "none" : "block";
  const [page, dev, extra] = ({drive, log, money, truck, map: atlas, cal, fleet, setup})[tab](s);
  $("#page").innerHTML = page; $("#devbody").innerHTML = dev; $("#extra").innerHTML = extra;
  $("#model").textContent = {map: "TL-7 · WX", cal: "TL-7 · CAL", fleet: "TL-7 · FLEET", drive: "TL-7 · HOS", log: "TL-7 · STATUS", money: "BANK · VFD", truck: "TL-7 · DVIR", setup: "MODE"}[tab];
  bind(s);
  if (tab === "cal") TL.calendarMount($("#v7cal"), s, {skin: "v7"});      // 0.73.98 (common/calendar.js)
  if (tab === "fleet") TL.fleetMount($("#v7fleet"), s, {skin: "v7"});    // 0.74.15.2 (common/fleet.js)
  if (tab === "setup") TLSet.render($("#sfroot"), s, {checklist: true, title: "INDEX"});
}
TL.start(render);
})();
