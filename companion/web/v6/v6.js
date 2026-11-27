// v6 "Shift": the day as a timeline. Everything shown comes from the app's snapshot (TL.state).
(() => {
const {$, $$, esc, hm, usd, usd0, t} = TL;
const COL = {fatigue: "#B59CFF", thirst: "#7AA7FF", hunger: "#E9C46A", stretch: "#5BD1D7"};
let page = (location.hash.slice(1) || localStorage.getItem("v6page") || "shift"), S = null;
function go(p) { if (p === "map" && !TL.mapAllowed(S)) { if (S) return; p = "shift"; } page = p; try { localStorage.setItem("v6page", p); } catch (e) {} $$(".page").forEach(x => x.classList.toggle("on", x.dataset.page === p));
  $$("#nav a").forEach(a => a.classList.toggle("on", a.dataset.p === p)); if (S) render(S); }
$$("#nav a").forEach(a => a.onclick = () => go(a.dataset.p));
// 2026-11-05: core.js (the promo spotlight, the bar) opens the Addons tab - and one addon in it - through this
window.TLv6 = {openAddon(id) { if (id) addonOpen = id; go("addons"); }};
const lv = l => ({bad: "hot", warn: "warn", ok: "go", idle: "mute"}[l] || "mute");
const AHEAD = s => { const w = s.map && s.map.wind && s.map.wind.ahead;      // 0.74.26: what the road ahead holds
  return w && w.lines ? `<div class="eyebrow" style="margin-top:16px">On the way to ${esc(w.to || "")}</div>`
    + w.lines.map(x => `<p class="soft" style="margin-top:6px;font-size:13px">${esc(x)}</p>`).join("")
    + `<p class="mute" style="margin-top:6px;font-size:11.5px">Real weather (NOAA GFS). The wind is not felt in the game yet - still in testing.</p>` : ""; };

// 0.74.26 (the maintainer 2026-11-02): the Base app's pages - Dashboard (wallet / driver / truck folded in), Map, Calendar,
// Addons, Settings. the maintainer (later): no Fleet tab at all - nothing of it exists yet, a locked tab only raises hopes
const BASE = () => !!(S && S.edition === "base");
const BASE_GONE = ["wallet", "driver", "truck", "fleet"];
// what the addons bring (the maintainer's split, 2026-11-02): the paid ones first, then the free ones
const MORE = ["Your driver gets hungry, thirsty and tired - and needs real breaks",
  "Cook in the cab, shop at the truck stop, keep your supplies stocked",
  "The CB comes alive: drivers' voices, reports and road talk",
  "Police stops, roadside inspections, the scales - and a knock on the window",
  "Flat tyres, wear, breakdowns - and the walk-around that finds them",
  "Free addons too: a real economy, sleep anywhere, hours of service, the logbook, light and skies"];

function header(s) {
  const base = s.edition === "base";
  $$("#nav a").forEach(a => { const p = a.dataset.p;
    // FW-09: with the Live weather & map addon off (map: null) there is no Map page to point at
    a.style.display = base && (BASE_GONE.includes(p) || (p === "map" && !s.map)) ? "none" : "";
    if (base && p === "shift") { a.textContent = "Dashboard"; return; }
    if (p === "addons") { a.textContent = "Addons"; return; }
    a.textContent = t(a.dataset.p); const blocked = a.dataset.p === "map" && !TL.mapAllowed(s);
    a.setAttribute("aria-disabled", String(blocked)); a.style.opacity = blocked ? ".4" : ""; a.title = blocked ? TL.mapOnly() : ""; });
  $("#ver").textContent = "v" + (s.version || "") + (base ? " · Base" : " · Shift");
  $("#cmdk_t").textContent = t("search"); $("#offline").textContent = t("offline");
  const L = $("#live"); L.className = "live" + (s.game.connected ? (s.game.mp ? " mp" : " on") : "");
  L.lastChild.textContent = s.game.connected ? (s.game.mp ? t("mp") : `${t("live")} · ${t("single")}`) : t("nogame");
}

function shift(s) {
  const v = s.verdict, h = s.hours, j = s.job;
  $(".hero").className = "hero " + v.level;
  const gd = TL.gameDate(s);
  $("#h_eye").textContent = `${t("next")} · ${gd ? gd + " · " : ""}${s.game.clock}${s.game.city ? " · " + s.game.city : ""}`;
  $("#h_say").textContent = v.text; $("#h_d").textContent = v.detail || "";
  $("#h_more").innerHTML = v.more ? `<span class="pill p-${lv(v.level)}">+${v.more}</span>` : "";
  // pills
  let p = "";
  if (h.known) {
    const left = h.drive_left_signed;
    p += `<span class="pill p-${left <= 30 ? "hot" : left <= 90 ? "warn" : "go"}">${t("driving")} ${h.text.day} / ${h.text.day_max}</span>`;
    p += `<span class="pill p-mute">${t("week")} ${h.text.week} / ${h.text.week_max}</span>`;
    if (h.resting) p += `<span class="pill p-sky">${t("rest")} ${h.text.rest} / ${h.text.day_rest_needed}</span>`;
  } else p += `<span class="pill p-mute">${t("hoursunknown")}</span>`;
  p += `<span class="mute" style="margin-left:auto;font-size:13px">${t("last24")} · ${s.lang === "ro" ? "linia plină = ce s-a întâmplat" : "solid = what happened"}</span>`;
  $("#tl_pills").innerHTML = p;
  $("#tl_svg").innerHTML = timeline(s);
  const n = s.needs || {};                             // FW-01: null without the needs addon (every Base build)
  $("#needs").innerHTML = n.on ? Object.entries(n.levels).map(([k, v]) => {
    const c = v >= 95 ? "#FF6B57" : v >= n.warn ? "#FFB547" : COL[k];
    return `<div class="card nd"><div class="row" style="margin:0"><span class="soft">${t(k)}</span><b style="color:${v >= n.warn ? c : "var(--ink)"}">${Math.round(v)}%</b></div>
      <div class="bar" style="position:relative"><i style="width:${v}%;background:${c}"></i></div></div>`; }).join("") +
    `<div class="card nd"><div class="soft">${t("incab")}</div><b style="display:block;margin-top:6px;font-size:13.5px">${esc(n.reach || t("nothingreach"))}</b></div>` : "";
  // tiles
  const m = s.money || {};                             // FW-01: null without the economy addon
  $("#t_wallet").innerHTML = `<div class="eyebrow">${t("wallet")}</div><div class="big v">${m.bank != null ? usd0(m.bank) : "–"}</div>
    <div class="soft" style="margin-top:4px">${m.linked ? t("linked") : t("notlinked")}</div>
    <div class="row soft" style="margin-top:20px"><span>${t("pending")}</span><b style="color:${m.pending_count ? "var(--warn)" : "var(--go)"}">${m.pending_count ? usd(m.pending_cents) + " · " + m.pending_count : t("nothing")}</b></div>
    ${m.today ? `<div class="row soft"><span>${t("today")}</span><span><b style="color:var(--hot)">−${usd(m.today.spent)}</b> &nbsp;<b style="color:var(--go)">+${usd(m.today.earned)}</b></span></div>` : ""}`;
  $("#t_load").innerHTML = j.on ? `<div class="eyebrow">${t("load")} · ${esc(j.cargo)} ${esc(j.mass)}</div><div class="big v" style="font-size:26px">${esc(j.from)} → ${esc(j.to)}</div>
    <div class="kv"><div><span>${t("pay")}</span><b>${usd0(j.pay)}</b></div><div><span>${t("due")}</span><b style="${j.left_min && j.left_min < 60 ? "color:var(--hot)" : ""}">${j.left}</b></div><div><span>${t("dist")}</span><b>${esc(j.dist)}</b></div></div>
    <div class="row soft" style="margin-top:16px"><span>${t("worst")}</span><b style="color:${j.worst && j.worst.pct >= 15 ? "var(--hot)" : j.worst && j.worst.pct >= 5 ? "var(--warn)" : "var(--go)"}">${j.worst ? esc(j.worst.part) + " " + j.worst.pct + "%" : "–"}</b></div>`
    : `<div class="eyebrow">${t("load")}</div><div class="big v" style="font-size:26px">${t("noload")}</div><div class="soft" style="margin-top:8px">${esc(j.truck)} · ${t("fuel")} ${esc(j.fuel)}</div>`;
  $("#t_cb").innerHTML = `<div class="eyebrow">${t("cb")}</div><div class="cbl">${s.cb.length ? s.cb.slice(-4).map(c => `<p>${c.who ? `<b>${esc(c.who)}</b> ` : ""}${esc(c.text)}</p>`).join("") : `<p>${t("quiet")}</p>`}</div>
    ${s.feed.length ? `<div class="eyebrow" style="margin-top:14px">${t("feed")}</div><div class="cbl">${s.feed.slice(0, 2).map(f => `<p><span class="mute">${esc(f.when)}</span> ${esc(f.text)}</p>`).join("")}</div>` : ""}`;
  keys(s);
  dutyChips(s, "#duty");
  if (s.edition === "base") baseTiles(s);
}

function baseTiles(s) {
  $("#keys").innerHTML = "";                                       // the maintainer: no in-game keys on the Dashboard
  const m = s.map || {}, l = m.live, r = s.radio || {}, ro = TL.lang() === "ro";
  // FW-09: an addon that is off says so, instead of a weather line that waits for good / a radio that is "Off"
  const wx = s.map ? esc(TL.gameWx(s)) : esc(ro ? "Addonul Vremea live și harta este oprit." : "The Live weather & map addon is off.");
  $("#t_wallet").innerHTML = `<div class="eyebrow">On the road</div>
    <div class="big v" style="font-size:24px">${esc(l ? (TL.lang() === "ro" ? l.ro : l.en) : "–")}</div>
    <div class="soft" style="margin-top:4px">${esc(l && l.place ? l.place : (s.game.city || ""))}</div>
    <div class="soft" style="margin-top:6px">${wx}</div>
    ${s.radio ? `<div class="row soft" style="margin-top:18px"><span>Radio</span><b style="color:${r.on ? "var(--go)" : "var(--mute)"}">${r.on ? (r.now ? esc(r.now.call + " " + r.now.freq) : "Scanning…") : "Off"}</b></div>` : ""}
    ${r.on && r.now ? `<div class="soft" style="font-size:12.5px">${esc((r.now.genre || "radio") + " · " + r.now.city + ", " + r.now.region)}</div>` : ""}
    ${AHEAD(s)}`;
  $("#t_cb").innerHTML = `<div class="eyebrow">More on the road</div>
    <div class="cbl">${MORE.map(x => `<p>• ${esc(x)}</p>`).join("")}</div>
    <button class="key" style="margin-top:12px" data-full>See the addons</button>`;
  const b = $("#t_cb [data-full]"); if (b) b.onclick = () => go("addons");     // 2026-11-05: addons, no "full version"
}

function dutyChips(s, sel) {
  const d = s.duty; if (!d || !d.on) { $(sel).innerHTML = ""; return; }
  const sts = ["off", "sleeper", "on"].concat(d.yard ? ["yard"] : [], d.pc ? ["pc"] : []);
  $(sel).innerHTML = `<span class="eyebrow" style="margin-right:6px">${TL.lang() === "ro" ? "Stare" : "Duty"}</span>` +
    sts.map(x => `<button class="dchip ${d.status === x && !d.walk ? "on" : ""}" data-st="${x}">${esc(d.labels[x])}</button>`).join("") +
    `<span class="pill ${d.pretrip_today ? "p-go" : "p-warn"}" style="margin-left:10px">${d.pretrip_today ? "✓ pre-trip" : (TL.lang() === "ro" ? "fără pre-trip azi" : "no pre-trip today")}</span>` +
    (d.pretrip ? `<button class="dchip pre" data-st="pretrip">${esc(d.labels.pretrip)} ⌫</button>` : "");
  $$(sel + " .dchip").forEach(b => b.onclick = () => TL.duty(b.dataset.st));
}

// the walk-around overlay (animated between snapshots)
const THEME6 = {bg: "#0B0D12", body: "#1B2030", glass: "#2c3a55", frame: "#151922", trailer: "#151922", tire: "#0B0D12",
  line: "#4D5566", accent: "#FFB547", ok: "#4FE3A6", dot: "#10131A", path: "#7B8496", walker: "#EEF0F4"};
function walkFrame() {
  const w = S && S.duty && S.duty.walk, el = $("#walk");
  el.classList.toggle("on", !!w);
  if (w) {
    $("#w_t").textContent = `${TL.lang() === "ro" ? "Inspecție pre-trip" : "Pre-trip inspection"} · ${w.minutes} min`;
    $("#w_svg").innerHTML = TL.walkSVG(w, THEME6);
    const cur = w.steps[Math.max(0, Math.min(w.steps.length - 1, w.step))];
    $("#w_step").textContent = w.done ? (TL.lang() === "ro" ? "Inspecție completă ✓" : "Inspection complete ✓") : cur.text;
    $("#w_sub").textContent = w.done ? "" : `${w.step + 1} / ${w.steps.length}`;
    $("#wk_list").innerHTML = w.steps.map((x, i) => `<li class="${i < w.step || w.done ? "d" : i === w.step ? "c" : ""}">${esc(x.text.split(":")[0])}</li>`).join("");
    $("#w_bar").style.width = `${w.done ? 100 : Math.min(100, 100 * (Date.now() / 1000 - w.started) / w.seconds)}%`;
  }
  requestAnimationFrame(walkFrame);
}
requestAnimationFrame(walkFrame);

function timeline(s) {
  const h = s.hours, W = 1320, x0 = 70, span = 1440 + 720, X = m => x0 + m / span * (W - x0 - 20);
  // m = minutes from (now - 24 h); now at 1440; 12 h ahead shown
  let g = "";
  const now = s.game.time;
  if (typeof now === "number") {
    const first = now - 1440;
    for (let tm = first + ((60 - first % 60) % 60); tm <= now + 720; tm += 60) {
      const hh = Math.floor(((tm % 1440) + 1440) % 1440 / 60), x = X(tm - first);
      g += `<line x1="${x}" x2="${x}" y1="40" y2="${hh % 3 ? 120 : 128}" stroke="rgba(255,255,255,${hh % 6 ? .035 : .07})"/>`;
      if (hh % 3 === 0) g += `<text x="${x}" y="146" fill="#4D5566" font-size="11" text-anchor="middle">${String(hh).padStart(2, "0")}:00</text>`;
    }
  }
  g += `<rect x="${X(0)}" y="64" width="${X(1440) - X(0)}" height="14" rx="7" fill="rgba(255,255,255,.05)"/>`;
  (h.intervals || []).forEach(([a, b]) => g += `<rect x="${X(a)}" y="64" width="${Math.max(2, X(b) - X(a))}" height="14" rx="7" fill="#4FE3A6"/>`);
  g += `<text x="${X(0)}" y="54" fill="#7B8496" font-size="12">−24 h</text>`;
  if (h.known && !h.resting && h.drive_left_signed > 0) {
    const e = Math.min(1440 + h.drive_left_signed, span);
    g += `<rect x="${X(1440)}" y="64" width="${X(e) - X(1440)}" height="14" rx="7" fill="#4FE3A6" fill-opacity=".14" stroke="#4FE3A6" stroke-dasharray="4 4"/>`;
    g += `<line x1="${X(e)}" x2="${X(e)}" y1="48" y2="128" stroke="#B59CFF" stroke-dasharray="3 4"/><text x="${X(e) + 4}" y="54" fill="#B59CFF" font-size="11.5">${t("hoursout")} ${hm(h.drive_left_signed)}</text>`;
  }
  if (s.job.on && s.job.left_min) {
    const e = Math.min(1440 + s.job.left_min, span - 1);
    g += `<line x1="${X(e)}" x2="${X(e)}" y1="90" y2="128" stroke="#FF6B57" stroke-dasharray="3 4"/><text x="${X(e) - 4}" y="104" fill="#FF6B57" font-size="11.5" text-anchor="end">${t("deadline")} · ${esc(s.job.to)} · ${s.job.left}</text>`;
  }
  if (typeof now === "number") g += `<line x1="${X(1440)}" x2="${X(1440)}" y1="34" y2="128" stroke="#EEF0F4" stroke-width="1.5"/>
    <rect x="${X(1440) - 26}" y="18" width="52" height="20" rx="10" fill="#EEF0F4"/><text x="${X(1440)}" y="32" fill="#090B10" font-size="11.5" font-weight="700" text-anchor="middle">${s.game.clock}</text>`;
  return `<svg viewBox="0 0 ${W} 156" width="100%" font-family="Segoe UI, Inter, sans-serif">${g}</svg>`;
}

function keys(s) {
  const L = TL.lang();
  $("#keys").innerHTML = `<span class="eyebrow">${t("keys")}</span>` + TL.KEYS.map(([k, a, en, ro]) => `<button class="key" data-a="${a}"><b>${esc(k)}</b>${L === "ro" ? ro : en}</button>`).join("");
  $$("#keys .key").forEach(b => b.onclick = () => { TL.send({a: "button", b: b.dataset.a}); b.classList.add("sent"); setTimeout(() => b.classList.remove("sent"), 900); });
}

const CATCOL = {fuel: "#7AA7FF", food: "#FFB547", commodities: "#FFB547", shower: "#4FE3A6", motel: "#4FE3A6", hotel: "#4FE3A6",
  toll: "#B59CFF", ferry: "#B59CFF", fines: "#FF8FA3", misc: "#8A93A6", cancel: "#FF6B57"};
const ICON = {fuel: "⛽", food: "☕", commodities: "🛒", shower: "🚿", motel: "🛏", hotel: "🛏", toll: "🛣", ferry: "⛴", fines: "!",
  job_pay: "$", bonus: "$", loyalty: "★", cancel: "✕", misc: "•"};
function wallet(s) {
  const m = s.money || {}, L = TL.lang();             // FW-01
  $("#w_bal").innerHTML = `<div class="eyebrow">${t("bank")} · ${m.linked ? t("linked") : t("notlinked")}</div><div class="big">${m.bank != null ? usd0(m.bank) : "–"}</div>
    <div style="display:flex;gap:10px;margin-top:12px">${m.pending_count ? `<span class="pill p-warn">${t("pending")} ${usd(m.pending_cents)} · ${m.pending_count}</span>` : `<span class="pill p-go">${t("nothing")}</span>`}
    ${m.today ? `<span class="pill p-mute">${t("today")} −${usd(m.today.spent)} / +${usd(m.today.earned)}</span>` : ""}</div>`;
  if (m.d30) {
    const cats = Object.entries(m.d30.by_cat).filter(([c]) => !["job_pay", "bonus", "loyalty"].includes(c)).sort((a, b) => b[1] - a[1]);
    const tot = cats.reduce((a, [, v]) => a + v, 0) || 1;
    $("#w_split").innerHTML = `<div class="row" style="margin:0"><div class="eyebrow">${t("spent")} · ${t("d30")}</div><b>${usd(m.d30.spent)}</b></div>
      <div class="sb">${cats.map(([c, v]) => `<i style="width:${100 * v / tot}%;background:${CATCOL[c] || "#8A93A6"}"></i>`).join("")}</div>
      <div class="lgs">${cats.map(([c, v]) => `<div class="lg"><span style="background:${CATCOL[c] || "#8A93A6"}"></span>${(TL.CAT[c] || [c, c])[L === "ro" ? 1 : 0]}<b>${usd(v)}</b></div>`).join("")}</div>
      <div class="row soft" style="margin-top:12px"><span>${t("earned")} · ${t("d30")}</span><b class="pos">${usd(m.d30.earned)}</b></div>`;
  } else $("#w_split").innerHTML = `<div class="eyebrow">${t("d30")}</div><p class="soft" style="margin-top:10px">${t("nolg")}</p>`;
  let last = null, rows = "";
  (m.entries || []).forEach(e => {
    if (e.day !== last) { rows += `<div class="day">${esc(e.day || "")}</div>`; last = e.day; }
    const c = CATCOL[e.cat] || (e.income ? "#4FE3A6" : "#8A93A6");
    rows += `<div class="tx"><div class="ti" style="background:${c}22;color:${c}">${ICON[e.cat] || "•"}</div><div><div>${esc(e.note || (TL.CAT[e.cat] || [e.cat])[0])}</div><div class="s">${esc(e.where)}</div></div>
      <div class="amt ${e.income ? "pos" : ""}">${e.income ? "+" : "−"}${usd(e.cents)}</div></div>`;
  });
  $("#w_list").innerHTML = `<div class="hd eyebrow">${t("statement")}</div>${rows || `<p class="soft" style="padding:16px 18px">${t("nolg")}</p>`}`;
}

function ring(name, v, col, sub) {
  const r = 46, c = 2 * Math.PI * r;
  return `<div><svg width="120" height="120"><circle cx="60" cy="60" r="${r}" stroke="rgba(255,255,255,.07)" stroke-width="9" fill="none"/>
    <circle cx="60" cy="60" r="${r}" stroke="${col}" stroke-width="9" fill="none" stroke-linecap="round" stroke-dasharray="${c * v / 100} ${c}" transform="rotate(-90 60 60)"/>
    <text x="60" y="67" text-anchor="middle" fill="#EEF0F4" font-size="22" font-weight="600">${Math.round(v)}%</text></svg><div class="rn">${esc(name)}</div><div class="rs">${esc(sub)}</div></div>`;
}
function driver(s) {
  const h = s.hours, n = s.needs || {};               // FW-01
  // the log: off duty / driving through the in-game day so far (what the app knows: driving and not driving)
  const W = 1300, x0 = 120, X = m => x0 + m / 1440 * (W - x0 - 90);
  let g = "";
  for (let hh = 0; hh <= 24; hh++) { g += `<line x1="${X(hh * 60)}" x2="${X(hh * 60)}" y1="24" y2="184" stroke="rgba(255,255,255,${hh % 6 ? .04 : .1})"/>`;
    if (hh % 3 === 0) g += `<text x="${X(hh * 60)}" y="16" fill="#4D5566" font-size="11" text-anchor="middle">${hh === 0 || hh === 24 ? "0:00" : hh + ":00"}</text>`; }
  const rows = [t("off"), t("sleeper"), t("driving"), t("onduty")];
  rows.forEach((r, i) => g += `<line x1="${x0}" x2="${X(1440)}" y1="${24 + i * 40}" y2="${24 + i * 40}" stroke="rgba(255,255,255,.06)"/><text x="0" y="${49 + i * 40}" fill="#B7BECB" font-size="12.5">${esc(r)}</text>`);
  let drv = 0;
  const D = s.duty;
  if (D && D.on && D.now_of_day != null) {
    const ys = {off: 44, sleeper: 84, driving: 124, on: 164}, segs = [];
    Object.entries(D.rows).forEach(([r, list]) => list.forEach(([a, b]) => segs.push([a, b, ys[r]])));
    segs.sort((p, q) => p[0] - q[0]);
    if (segs.length) {
      let d = `M${X(segs[0][0])},${segs[0][2]}`;
      segs.forEach(([a, b, y]) => { d += ` L${X(a)},${y} L${X(b)},${y}`; });
      g += `<path d="${d}" fill="none" stroke="#4FE3A6" stroke-width="3" stroke-linejoin="round"/>`;
    }
    g += `<line x1="${X(D.now_of_day)}" x2="${X(D.now_of_day)}" y1="20" y2="188" stroke="#EEF0F4"/>`;
    ["off", "sleeper", "driving", "on"].forEach((r, i) => g += `<text x="${X(1440) + 18}" y="${49 + i * 40}" fill="${r === "driving" ? "#4FE3A6" : "#EEF0F4"}" font-size="13" font-weight="600">${hm(D.totals[r])}</text>`);
  } else if (h.known && h.today) {
    const yOff = 44, yDrv = 124; let pts = [[0, yOff]], cur = 0;
    h.today.forEach(([a, b]) => { pts.push([a, yOff], [a, yDrv], [b, yDrv], [b, yOff]); drv += b - a; });
    pts.push([h.now_of_day, pts[pts.length - 1][1]]);
    g += `<path d="M${pts.map(([m, y]) => `${X(m).toFixed(1)},${y}`).join(" L")}" fill="none" stroke="#4FE3A6" stroke-width="3" stroke-linejoin="round"/>`;
    g += `<line x1="${X(h.now_of_day)}" x2="${X(h.now_of_day)}" y1="20" y2="188" stroke="#EEF0F4"/>`;
    g += `<text x="${X(1440) + 18}" y="49" fill="#EEF0F4" font-size="13" font-weight="600">${hm(h.now_of_day - drv)}</text><text x="${X(1440) + 18}" y="129" fill="#4FE3A6" font-size="13" font-weight="600">${hm(drv)}</text>`;
  }
  $("#d_log").innerHTML = `<div class="tlh" style="margin-bottom:10px"><div class="eyebrow">${t("logbook")} · ${esc(s.game.date || "")}</div>
    ${h.known ? `<span class="pill p-${h.drive_left_signed < 0 ? "hot" : "go"}">${hm(h.drive_left_signed)} ${t("left")}</span>` : `<span class="pill p-mute">${t("hoursunknown")}</span>`}</div>
    <svg viewBox="0 0 ${W} 196" width="100%" font-family="Segoe UI, Inter, sans-serif">${g}</svg><div class="duty" id="duty2"></div>`;
  dutyChips(s, "#duty2");
  const wk = h.known ? [[t("day"), h.text.day, h.text.day_max, h.day / h.day_max, "#4FE3A6"], [t("week"), h.text.week, h.text.week_max, h.week / h.week_max, "#7AA7FF"],
    [t("two"), h.text.two_weeks, h.text.two_weeks_max, h.two_weeks / h.two_weeks_max, "#B59CFF"]] : [];
  $("#d_rings").innerHTML = `<div class="eyebrow">${t("driver")}${s.cond ? ` · <span style="color:var(--${lv(s.cond.level)})">${esc(s.cond.text)}</span>` : ""}</div>` +
    (n.on ? Object.entries(n.levels).map(([k, v]) => ring(t(k), v, v >= 95 ? "#FF6B57" : v >= n.warn ? "#FFB547" : COL[k], "")).join("") : `<p class="soft">–</p>`) +
    `<div class="wks">${wk.map(([a, b, c, f, col]) => `<div class="wk"><span class="mute">${a}</span><b>${b} <span class="mute" style="font-size:13px">/ ${c}</span></b><div class="bar"><i style="width:${Math.min(100, 100 * f)}%;background:${f >= 1 ? "#FF6B57" : col}"></i></div></div>`).join("")}</div>`;
  $("#d_sup").innerHTML = `<div class="eyebrow" style="margin-bottom:8px">${t("incab")}</div>` + (n.supplies || []).map(x =>
    `<div class="sl"><div><div>${esc(x.name)}</div><div class="s">${x.reach != null ? `${t("reach")} ${x.reach}/${x.cap}` : ""}${x.scap ? ` · ${t("stored")} ${x.stored}/${x.scap}` : ""}${x.bag ? ` · ${t("bag")} ✓` : ""}</div></div><b>${(x.reach || 0) + (x.stored || 0)}</b></div>`).join("") +
    (n.food_pending ? `<p class="pill p-warn" style="margin-top:10px">${t("foodw")}</p>` : "");
}

function truck(s) {
  const j = s.job;
  $("#k_job").innerHTML = `<div class="eyebrow">${t("load")}</div>` + (j.on ? `<div class="big" style="font-size:30px;margin-top:8px">${esc(j.from)} → ${esc(j.to)}</div>
    <div class="soft" style="margin-top:6px">${esc(j.cargo)} ${esc(j.mass)} · ${esc(j.truck)}</div>
    <div class="kv"><div><span>${t("pay")}</span><b>${usd0(j.pay)}</b></div><div><span>${t("due")}</span><b>${j.left}</b></div><div><span>${t("dist")}</span><b>${esc(j.dist)}</b></div></div>`
    : `<div class="big" style="font-size:30px;margin-top:8px">${t("noload")}</div><div class="soft" style="margin-top:6px">${esc(j.truck)}</div>`) +
    `<div class="row soft" style="margin-top:22px"><span>${t("fuel")}</span><b>${esc(j.fuel)}</b></div>`;
  const grp = {truck: t("tractor"), trailer: t("trailer")};
  $("#k_wear").innerHTML = `<div class="eyebrow">${t("parts")}</div><div class="wear">` + (j.wear || []).map(w => {
    const c = w.pct >= 15 ? "#FF6B57" : w.pct >= 5 ? "#FFB547" : "#4FE3A6";
    return `<div><div>${grp[w.group] || ""} · ${esc(w.part)}</div><div class="bar"><i style="width:${Math.max(2, w.pct)}%;background:${c}"></i></div></div><b style="color:${c};text-align:right">${w.pct}%</b>`;
  }).join("") + `</div>`;
}

function mapPage(s) {
  const el = $("#m_map"), m = s.map || {};
  if (m.opts && m.opts.map_on === false) { el.innerHTML = `<p class="soft" style="padding:24px">${esc(TL.S[TL.lang()].map_on[0])}: ${t("off2")}</p>`; el._map = null; }
  else TL.mapMount(el, s);
  const L = TL.lang(), lv2 = m.live;
  $("#m_side").innerHTML = `<div class="eyebrow">${t("live")}</div><div class="big">${esc(TL.liveText(s))}</div>
    <p class="soft" style="margin-top:12px">${esc(TL.gameWx(s))}</p>
    ${s.edition === "base" ? "" : `<div style="display:flex;gap:6px;margin-top:10px">${["app", "live", "off"].map(x => `<button class="dchip ${m.source === x ? "on" : ""}" data-src="${x}">${esc(TL.CHOICE[L][x])}</button>`).join("")}</div>`}
    <p class="mute" style="margin-top:14px;font-size:13px">${t("real")}</p>
    ${AHEAD(s)}
    <button class="btn btn-sec" id="m_c">${t("center")}</button>
    <div style="display:flex;gap:10px"><button class="btn btn-sec" id="m_zi">＋</button><button class="btn btn-sec" id="m_zo">－</button></div>
    ${s.edition === "base" ? "" : `<p class="mute" style="margin-top:16px;font-size:12.5px">${L === "ro" ? "Setările hărții: Setări → Vreme și lumină." : "Map settings: Settings → Weather & daylight."}</p>`}`;
  $$("#m_side [data-src]").forEach(b => b.onclick = () => TL.send({a: "set", key: "wx_source", value: b.dataset.src}));
  const mp = el._map; if (!mp) return;
  $("#m_c").onclick = () => { const tr = m.truck?.ll; if (tr) mp.center(tr[0], tr[1], 7); };

  $("#m_zi").onclick = () => mp.zoom(1); $("#m_zo").onclick = () => mp.zoom(-1);
}

// 0.69: every setting, from the app's one list (common/settings.js)
function settings(s) { TLSet.render($("#s_main"), s, {title: "Settings"}); }
function fleetPage(s) {
  TL.fleetMount($("#c_fleet"), s, {skin: "v6"});   // 0.74.11 Fleet F1 (common/fleet.js)
}
let addonOpen = null;               // the addon shown big (the maintainer 2026-11-03: "click it and it opens with everything")
const licKey = {};                  // a paid addon's licence key as typed (kept across redraws)
let licConfirm = null;              // "Move to another PC" asks once more
// the addons' own drawn icons (the Addons tab, and the promo spotlight in core.js)
const ADDON_ICON = {        // 2026-11-03: one set for every addon (the maintainer picked these over )
    weather: '<circle cx="8" cy="8" r="3"/><path d="M8 2.5V3.5M2.5 8h1M4.1 4.1l.7.7M11.9 4.1l-.7.7"/><path d="M7.5 20h9.5a4 4 0 0 0 .4-8A5.5 5.5 0 0 0 7 13.2 3.4 3.4 0 0 0 7.5 20z"/>',
    radio: '<rect x="3" y="9" width="18" height="11" rx="2"/><path d="M7 9 17 3.5"/><circle cx="8.5" cy="14.5" r="2.5"/><path d="M14 13h4M14 16.5h4"/>',
    walk: '<circle cx="13" cy="4.5" r="1.8"/><path d="M12.5 8 10.5 14 7.5 21M10.5 14l3.2 3 .8 4M7 11.5l2.5-3.5h3.5l2 3h2.5"/>',
    phone: '<rect x="6.5" y="2.5" width="11" height="19" rx="2.5"/><path d="M10.5 5.5h3M11 18.5h2"/>',
    tacho: '<circle cx="12" cy="13" r="8"/><path d="M12 5v1.8M5 13h1.8M17.2 13H19M7 8l1.2 1.2M17 8l-1.2 1.2M12 13l3.5-3.5"/><circle cx="12" cy="13" r="1"/>',
    gamesettings: '<path d="M4 6h3M11 6h9M4 12h9M17 12h3M4 18h1M9 18h11"/><circle cx="9" cy="6" r="2"/><circle cx="15" cy="12" r="2"/><circle cx="7" cy="18" r="2"/>',
    brakes: '<circle cx="11" cy="12" r="8"/><circle cx="11" cy="12" r="2.5"/><path d="M16.5 6.5h3A1.5 1.5 0 0 1 21 8v8a1.5 1.5 0 0 1-1.5 1.5h-3"/>',
    tire_wear: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4.5"/><path d="M12 3v2.5M5.6 5.6l1.8 1.8M3 12h2.5M5.6 18.4l1.8-1.8M12 21v-2.5"/>',
    truck_dirt: '<path d="M9 4s-4.5 5-4.5 8.5a4.5 4.5 0 0 0 9 0C13.5 9 9 4 9 4z"/><path d="M17 11s-2.5 2.8-2.5 4.7a2.5 2.5 0 0 0 5 0c0-1.9-2.5-4.7-2.5-4.7z"/><circle cx="16.5" cy="5" r="1"/><path d="M3 21h18"/>',
    motioncab: '<circle cx="12" cy="9" r="4"/><path d="M5 21c0-4 3.1-6.5 7-6.5s7 2.5 7 6.5M4.5 5.5a8 8 0 0 0 0 7M19.5 5.5a8 8 0 0 1 0 7"/>',
    economy: '<rect x="4" y="3" width="10" height="18" rx="1.5"/><rect x="6.5" y="6" width="5" height="4" rx=".5"/><path d="M14 9h2.5a1.5 1.5 0 0 1 1.5 1.5v6a1.5 1.5 0 0 0 3 0V8l-2.5-2.5M2.5 21h13"/>',
    hours: '<path d="M3 5h7a2 2 0 0 1 2 2v13a1.5 1.5 0 0 0-1.5-1.5H3z"/><path d="M5.5 9h4M5.5 12h4"/><circle cx="17.5" cy="15.5" r="4.5"/><path d="M17.5 13v2.5l1.8 1.2"/>',
    visuals: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2.5M12 19.5V22M2 12h2.5M19.5 12H22M4.9 4.9l1.8 1.8M17.3 17.3l1.8 1.8M4.9 19.1l1.8-1.8M17.3 6.7l1.8-1.8"/>',
    skies: '<path d="M3 4h18M5 8h14M8 12h10M10 16h6M11.5 20h2.5"/>',
    sleep: '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/><path d="M14 4h4l-4 4h4"/>',
    game_mods: '<path d="M12 3 3 7.5l9 4.5 9-4.5z"/><path d="M3 12l9 4.5 9-4.5M3 16.5l9 4.5 9-4.5"/>',
    save_editor: '<path d="M11 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h10l4 4v3"/><path d="M7 3v5h7V3"/><path d="M13 21l.5-3 6-6a1.8 1.8 0 0 1 2.5 2.5l-6 6z"/>',
    needs: '<path d="M4 9h12v6a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5z"/><path d="M16 11h1.5a2.5 2.5 0 0 1 0 5H16M8 3.5c-1 1 1 2 0 3M12 3.5c-1 1 1 2 0 3"/>',
    mechanical: '<path d="M19.5 4.5l-3 3 .5 2 2 .5 3-3a4.5 4.5 0 0 1-5.6 5.6L9 19a2 2 0 0 1-3-3l6.4-7.4A4.5 4.5 0 0 1 19.5 4.5z"/>',
    cb: '<rect x="7" y="3" width="10" height="12" rx="3"/><path d="M10 7h4M10 10h4M12 15v2a2 2 0 0 0 4 0 2 2 0 0 1 4 0v4"/>',
    law: '<path d="M12 3l7 3v5c0 4.5-3 8-7 10-4-2-7-5.5-7-10V6z"/><path d="M12 8.5l1.2 2.4 2.6.4-1.9 1.8.5 2.6-2.4-1.3-2.4 1.3.5-2.6-1.9-1.8 2.6-.4z"/>',
    // 2026-11-05 (the maintainer: "fix the addons without an icon"): the last three, and Physics its own (it had the brakes')
    qol: '<path d="M12 3l1.8 4.7 4.7 1.8-4.7 1.8L12 16l-1.8-4.7L5.5 9.5l4.7-1.8z"/><path d="M18.5 14.5l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8z"/><path d="M5 17l.5 1.5L7 19l-1.5.5L5 21l-.5-1.5L3 19l1.5-.5z"/>',
    openworld: '<path d="M3 6.5l6-2.5 6 2.5 6-2.5v13.5l-6 2.5-6-2.5-6 2.5z"/><path d="M9 4v13.5M15 6.5V20"/>',
    physics: '<path d="M9 7.5a3 3 0 1 1 6 0"/><path d="M6.5 7.5h11L20 20H4z"/><path d="M10 13.5h4M12 11.5v4"/>',
    test_addon: '<circle cx="8" cy="15.5" r="4.5"/><path d="M11.2 12.3 20 3.5M16.5 7l2.5 2.5M14 9.5l2 2"/>',
};
window.TLv6.icon = id => ADDON_ICON[id] || "";   // 2026-11-05: the promo spotlight (core.js) draws the same icons
function addonsPage(s) {
  // 0.74.26 (the maintainer: "every addon visible in the tab - install the free ones, buy the paid ones"): the whole catalog
  // (addon_catalog.py). 2026-11-03 (the maintainer: "a Tiles view with a picture and a description, each addon with what it
  // needs, or what you get with x+y+z - we know what works together, the players don't"): Tiles / List, each addon's
  // "Better with", and "Better together" (addon_catalog.COMBOS). Below, the installed packages and install from a file
  const el = $("#c_addons"), a = s.addons || {list: [], catalog: [], combos: []};
  let view = "tiles"; try { view = localStorage.getItem("v6addons") || "tiles"; } catch (e) {}
  const key = JSON.stringify(a) + view + (addonOpen || "") + (licConfirm || "");
  if (el.dataset.k === key) return; el.dataset.k = key;
  const list = a.list || [], cat = a.catalog || [], combos = a.combos || [];
  const names = Object.fromEntries(cat.map(x => [x.id, x.name]));
  const fs = a.free_status === "ats" ? "Close American Truck Simulator - installing / removing happens then, by itself."
    : a.free_status === "busy" ? "Working..." : (a.free_status || "").startsWith("error") ? a.free_status : "";
  const colour = x => x.kind === "paid" ? ["#E9C46A", "rgba(233,196,106,.16)"] : ["#5BD1D7", "rgba(91,209,215,.14)"];
  // the addon's own drawn icon (a picture from web/v6/addons/<id>.* replaces it when there is one)
  const ICON = ADDON_ICON;
  const art = (x, h) => x.image ? `<img src="${esc(x.image)}" alt="" style="width:100%;height:${h}px;object-fit:cover;display:block">`
    : `<div style="height:${h}px;display:grid;place-items:center;background:linear-gradient(135deg,${colour(x)[1]},rgba(255,255,255,.02))">${ICON[x.id]
      ? `<svg viewBox="0 0 24 24" width="${h * .5}" height="${h * .5}" fill="none" stroke="${colour(x)[0]}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">${ICON[x.id]}</svg>`
      : `<b style="font-size:${h * .35}px;color:${colour(x)[0]}">${esc(x.glyph || "")}</b>`}</div>`;
  const tile = x => `<div style="width:44px;height:44px;border-radius:12px;overflow:hidden;flex:none">${art(x, 44)}</div>`;
  // 2026-11-03 (licences.py): a paid addon - buy it, type its key once, then it is licensed on this PC
  const paidButton = x => !x.ready ? `<button class="key" disabled style="opacity:.55">Buy · soon</button>`
    : x.busy ? `<button class="key" disabled style="opacity:.7">Working...</button>`
    : x.licensed && !x.installed ? `<button class="key" data-lic="licence_download" data-id="${esc(x.id)}">Licensed · Download</button>`
    : x.licensed ? `<button class="key" data-lic="licence_deactivate" data-id="${esc(x.id)}">${licConfirm === x.id
        ? "Click again: move it off this PC" : "Licensed · Move to another PC"}</button>`
    // 2026-11-05 (the maintainer: "click it and it sends you to Polar to buy it"): Buy opens the checkout at once and the
    // addon's page with the key box, for the key Polar e-mails
    : x.buy ? `<button class="key" data-buy="${esc(x.id)}" data-show="1">${a.patreon && a.patreon.discount ? "Buy - 25% off" : "Buy"}</button>`
    : `<button class="key" data-open-key="${esc(x.id)}">Enter key</button>`;
  const keyBox = x => x.kind !== "paid" || !x.ready || x.licensed ? "" : `${sect("Licence")}
      <p class="soft" style="margin-top:6px;font-size:13px;line-height:1.5">${x.buy ? `Buy it once - Polar sends the licence key by e-mail. ` : ""}Type the key here: it works on up to 3 of your PCs.</p>
      <div style="display:flex;gap:8px;margin-top:10px;flex-wrap:wrap">
        <input data-key="${esc(x.id)}" placeholder="Licence key (from the Polar e-mail)" value="${esc(licKey[x.id] || "")}" spellcheck="false" autocomplete="off"
          style="flex:1;min-width:220px;padding:8px 10px;border-radius:8px;border:1px solid var(--line2);background:rgba(255,255,255,.04);color:var(--ink);font:inherit">
        <button class="key" data-lic="licence_activate" data-id="${esc(x.id)}">Activate</button>
        ${x.buy ? `<button class="key" data-buy="${esc(x.id)}">${a.patreon && a.patreon.discount ? "Buy - 25% off" : "Buy"}</button>` : ""}</div>`;
  const button = x => x.kind === "paid" ? paidButton(x)
    : !x.ready ? `<button class="key" disabled style="opacity:.55">${esc(x.blocked || "Coming soon")}</button>`   // FW-06: blocked = needs another addon
    : x.module ? `<button class="key" data-fm="${esc(x.id)}" data-on="${x.on ? 0 : 1}"${x.on ? "" : ' style="border-color:#4FE3A655;color:var(--ink)"'}>${x.on ? "Switch off" : "Switch on"}</button>`
    : `<button class="key" data-fa="${esc(x.id)}" data-on="${x.on ? 0 : 1}">${x.on ? "Installed · Remove" : "Install"}</button>`;
  // what it needs and what it is better with (the players cannot know - the maintainer)
  const mine = x => combos.filter(c => c.with.some(w => w.id === x.id));
  const chip = (text, on, tip) => `<span title="${esc(tip || "")}" style="display:inline-block;margin:6px 6px 0 0;padding:2px 9px;border-radius:999px;font-size:12px;
      border:1px solid ${on ? "rgba(79,227,166,.35)" : "var(--line2)"};color:${on ? "var(--go)" : "var(--ink2)"}">${esc(text)}</span>`;
  // 2026-11-05 (the maintainer: "active ones coloured differently from inactive ones, grey when it waits for a restart -
  // come with your own version"): one state per addon (addons_ui.addon_state), shown the same way on every card - a
  // coloured edge, a badge with a dot, the icon dimmed when off. Red only when something is wrong (it cannot work),
  // not for "off": off is a choice, not an error.
  const ST = {active: ["Active", "#4FE3A6"], pending: ["Restart to apply", "#F4B860"], off: ["Off", "#8A93A6"],
              blocked: ["Can't run", "#FF6B6B"], buy: ["Not owned", "#E9C46A"], soon: ["Coming soon", "#5C6475"]};
  const stOf = x => ST[x.state] ? x.state : (x.on ? "active" : "off");
  const stText = x => x.state === "pending" && x.kind === "paid" && x.licensed && !x.installed ? "Download waits"
    : x.state === "pending" && x.kind !== "paid" && !x.module && x.status ? (x.status === "an update waits" ? "Update waits" : "Waits for ATS to close")
    : x.state === "blocked" && x.blocked ? x.blocked : ST[stOf(x)][0];
  const badge = x => { const c = ST[stOf(x)][1];
    return `<span class="st-badge" style="display:inline-flex;align-items:center;gap:6px;padding:3px 9px;border-radius:999px;font-size:11.5px;font-weight:600;
      letter-spacing:.02em;color:${c};background:rgba(10,12,18,.72);border:1px solid ${c}55;white-space:nowrap">
      <i style="width:7px;height:7px;border-radius:50%;background:${c};${x.state === "pending" ? "animation:stpulse 1.4s ease-in-out infinite;" : ""}
      ${x.state === "active" ? `box-shadow:0 0 6px ${c};` : ""}"></i>${esc(stText(x))}</span>`; };
  const edge = x => { const c = ST[stOf(x)][1], s = stOf(x);
    return s === "soon" || s === "off" ? "" : `;border-color:${c}${s === "active" ? "66" : "88"};box-shadow:inset 3px 0 0 ${c}`; };
  const dim = x => stOf(x) === "off" || stOf(x) === "soon" ? "filter:grayscale(.85);opacity:.55;" : "";
  const status = x => x.status ? `<p class="soft" style="margin-top:4px;font-size:12px">${esc(x.status)}</p>` : "";
  // the maintainer 2026-11-03: "an addon built on documented real-life research says so - why, where the numbers come from"
  const sources = x => `<p class="soft" style="margin-top:6px;line-height:1.5;font-size:13px">${esc(x.basis.why)}</p>
      <ul style="margin:6px 0 0 16px;line-height:1.55;font-size:13px">${x.basis.sources.map((s, i) => `<li>${s.link
        ? `<a href="#" data-src="${esc(x.id)}" data-i="${i}" style="color:var(--sky)">${esc(s.label)}</a>` : esc(s.label)}</li>`).join("")}</ul>`;
  const label = x => `${x.kind === "paid" ? (x.test ? "paid · sandbox test, no real money" : "paid · price soon") : "free"} · ${esc(x.by)}`;
  const clamp = n => `display:-webkit-box;-webkit-line-clamp:${n};-webkit-box-orient:vertical;overflow:hidden`;
  const more = x => `<span class="addon-more" style="font-size:12px;color:var(--go)">${x.basis ? "Details · based on real life" : "Details"} ›</span>`;
  const row = x => `<div class="card" data-open="${esc(x.id)}" style="cursor:pointer;padding:16px 18px;margin-top:10px;display:flex;gap:14px;align-items:center${x.ready || x.kind === "paid" ? "" : ";opacity:.8"}${edge(x)}">
      <div style="${dim(x)}">${tile(x)}</div><div style="flex:1"><b style="font-size:15px">${esc(x.name)}</b> <span style="margin:0 4px">${badge(x)}</span> <span class="soft">· ${label(x)}</span>
        <p class="soft" style="margin-top:5px;line-height:1.45;${clamp(2)}">${esc(x.description)}</p>${status(x)}${more(x)}</div>${button(x)}</div>`;
  const card = x => `<div class="card" data-open="${esc(x.id)}" style="cursor:pointer;padding:0;overflow:hidden;display:flex;flex-direction:column${x.ready || x.kind === "paid" ? "" : ";opacity:.8"}${edge(x)}">
      <div style="position:relative"><div style="${dim(x)}">${art(x, 112)}</div><div style="position:absolute;top:10px;left:10px">${badge(x)}</div></div>
      <div style="padding:14px 16px;display:flex;flex-direction:column;gap:2px;flex:1">
        <b style="font-size:15px">${esc(x.name)}</b><span class="soft" style="font-size:12px">${label(x)}</span>
        <p class="soft" style="margin-top:6px;line-height:1.45;font-size:13px;${clamp(3)}">${esc(x.description)}</p>${status(x)}
        <div class="addon-foot" style="margin-top:auto;padding-top:12px;display:flex;align-items:center;justify-content:space-between;gap:8px">${button(x)}${more(x)}</div></div></div>`;
  const group = xs => view === "tiles"
    ? `<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:12px;margin-top:12px">${xs.map(card).join("")}</div>`
    : xs.map(row).join("");
  // the maintainer 2026-11-03: "once released, the paid ones first, bigger than the free ones, and very detailed"
  const feats = x => (x.features || []).length ? `<ul style="margin:10px 0 0 18px;line-height:1.55;font-size:13.5px">${x.features.map(f =>
      `<li style="margin-top:4px">${esc(f)}</li>`).join("")}</ul>` : "";
  const big = x => `<div class="card" data-open="${esc(x.id)}" style="cursor:pointer;padding:0;overflow:hidden;display:flex;flex-direction:column;border:1px solid rgba(233,196,106,.35)${edge(x)}">
      <div style="position:relative">${art(x, 190)}<div style="position:absolute;top:12px;left:12px">${badge(x)}</div></div>
      <div style="padding:18px 22px;display:flex;flex-direction:column;gap:2px;flex:1">
        <b style="font-size:19px">${esc(x.name)}</b><span class="soft" style="font-size:12.5px">${label(x)}</span>
        <p class="soft" style="margin-top:8px;line-height:1.5;font-size:14px">${esc(x.description)}</p>${feats(x)}${status(x)}
        <div class="addon-foot" style="margin-top:auto;padding-top:14px;display:flex;align-items:center;justify-content:space-between;gap:8px">${button(x)}${more(x)}</div></div></div>`;
  // the big view of one addon: everything we know about it
  const sect = t => `<div class="eyebrow" style="margin-top:18px">${t}</div>`;
  const detail = x => {
    const withMe = mine(x).map(c => { const o = c.with.filter(w => w.id !== x.id);
      return `<div style="margin-top:8px"><b style="font-size:13.5px">+ ${esc(o.map(w => w.name).join(" + "))}</b>
        <span style="font-size:12px;margin-left:6px;color:${c.active ? "var(--go)" : "var(--mute)"}">${c.active ? "Active"
          : o.some(w => !w.ready) ? "Coming" : "Switch on: " + esc(o.filter(w => !w.on).map(w => w.name).join(", "))}</span>
        <p class="soft" style="margin-top:3px;line-height:1.45;font-size:13px">${esc(c.gives)}</p></div>`; }).join("");
    const need = (x.requires || []).map(r => names[r] || r);
    return `<div data-close="1" style="position:fixed;inset:0;z-index:50;background:rgba(0,0,0,.6);display:flex;align-items:center;justify-content:center;padding:24px">
      <div style="position:relative;max-width:720px;width:100%;max-height:90vh;overflow:auto;padding:0;border-radius:16px;
        background:#11141c;border:1px solid var(--line2);box-shadow:0 20px 60px rgba(0,0,0,.6)">
        <button class="key" data-close="1" aria-label="Close" style="position:absolute;top:10px;right:10px;z-index:1">✕</button>
        ${art(x, 200)}<div style="padding:20px 24px 24px">
          <b style="font-size:21px">${esc(x.name)}</b> <span style="margin-left:6px;vertical-align:3px">${badge(x)}</span>
          <div class="soft" style="font-size:12.5px;margin-top:2px">${label(x)}</div>
          <p style="margin-top:12px;line-height:1.55;font-size:14.5px">${esc(x.description)}</p>
          ${(x.features || []).length ? sect("What you get") + feats(x) : ""}
          ${sect("Needs")}<p class="soft" style="margin-top:6px;font-size:13px">${need.length ? "Needs " + esc(need.join(", ")) : "Works on its own."}</p>
          ${withMe ? sect("Better together") + withMe : ""}
          ${x.basis ? sect("Based on real life") + sources(x) : ""}
          ${keyBox(x)}${status(x)}<div style="margin-top:18px">${keyBox(x) ? "" : button(x)}</div></div></div></div>`;
  };
  const bigGroup = xs => view === "tiles"
    ? `<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(420px,1fr));gap:14px;margin-top:12px">${xs.map(big).join("")}</div>`
    : xs.map(x => row(x).replace("</p>", "</p>" + feats(x))).join("");
  const together = combos.length ? `<h2 class="big" style="margin-top:26px">Better together</h2>
    <p class="soft" style="margin-top:6px">Every addon works on its own. These ones give more together.</p>
    ${combos.map(c => `<div class="card" style="padding:14px 18px;margin-top:10px">
      <div>${c.with.map(w => chip(w.name, w.on)).join(`<span class="soft" style="margin:0 4px 0 -2px">+</span>`)}
        <span style="float:right;font-size:12px;color:${c.active ? "var(--go)" : "var(--mute)"};margin-top:8px">${c.active ? "Active"
          : c.with.some(w => !w.ready) ? "Coming: " + esc(c.with.filter(w => !w.ready).map(w => w.name).join(", "))
          : "Switch on: " + esc(c.with.filter(w => !w.on).map(w => w.name).join(", "))}</span></div>
      <p class="soft" style="margin-top:8px;line-height:1.45">${esc(c.gives)}</p></div>`).join("")}` : "";
  const free = cat.filter(x => x.kind === "free"), paid = cat.filter(x => x.kind === "paid");
  // 2026-11-03 (the maintainer switched the Dev addon on at the bottom of the page and never saw this at the top): it stays
  // in sight while scrolling, in the accent colour, and once more under the installed packages
  const restartBar = sticky => a.pending ? `<div class="card" style="padding:14px 18px;margin-top:10px;display:flex;align-items:center;gap:12px;
        border-color:var(--go);${sticky ? "position:sticky;top:8px;z-index:5;background:#12161c;box-shadow:0 6px 18px rgba(0,0,0,.35)" : ""}">
        <span style="flex:1"><b>Restart the app to apply the change.</b></span><button class="key" data-ad="restart"
        style="border-color:var(--go);color:var(--ink)">Restart now</button></div>` : "";
  const restart = restartBar(true);
  const pkgs = list.length ? `<h2 class="big" style="margin-top:26px">Installed packages</h2>
      ${a.as_dev ? `<p class="soft" style="margin-top:6px">Running as the Dev addon of Trucker Life Base.</p>` : ""}
      ${list.map(x => `<div class="card" style="padding:16px 18px;margin-top:10px;display:flex;gap:14px;align-items:center">
        <div style="flex:1"><b style="font-size:15px">${esc(x.name)}</b> <span class="soft">${esc(x.version)}</span>
          ${x.description ? `<p class="soft" style="margin-top:5px;line-height:1.45">${esc(x.description)}</p>` : ""}</div>
        <button class="key" data-ad="toggle" data-id="${esc(x.id)}" data-on="${x.on ? 0 : 1}">${x.on ? "Active - switch off" : "Off - switch on"}</button></div>`).join("")}
      ${restartBar(false)}` : "";
  const sw = v => `<button class="key" data-view="${v}" style="${view === v ? "border-color:var(--go);color:var(--ink)" : ""}">${v === "tiles" ? "Tiles" : "List"}</button>`;
  const paidOn = paid.some(x => x.ready && !x.test);   // a paid addon released: the paid ones lead, big and detailed
  const paidHtml = `<h2 class="big"${paidOn ? "" : ' style="margin-top:26px"'}>Paid addons</h2>
    <p class="soft" style="margin-top:6px">Bought once, yours for life.${paidOn ? "" : ` The shop opens soon -
      <a href="#" data-l="discord" style="color:inherit">hear about it first on Discord</a>.`}</p>${paidOn ? bigGroup(paid) : group(paid)}`;
  const freeHtml = `<h2 class="big"${paidOn ? ' style="margin-top:26px"' : ""}>Free addons</h2>
    ${fs ? `<p class="soft" style="margin-top:6px">${esc(fs)}</p>` : ""}${group(free)}${together}`;
  // 2026-11-04 (the maintainer): the Patreon members get the new addons first (early_access.py, the Worker's /v1/patreon/*)
  const pt = a.patreon, ptEarly = pt ? Object.entries(pt.early || {}) : [];
  const patreon = pt ? `<div class="card" style="padding:16px 18px;margin-top:10px;display:flex;gap:14px;align-items:center">
      <div style="flex:1"><b style="font-size:15px">Patreon early access</b>
        <span class="soft" style="margin-left:6px">${pt.connected ? (pt.tier === "follower" ? "connected - free follower (news and screenshots on Patreon)" : pt.tier === "dev" ? "on - dev (every addon, paid too)" : pt.tier === "plus" ? "on - $5 member (early access + LAB + 25% off)" : "on - $3 member (early access + LAB)") + (pt.until ? ", renewed by itself, valid until " + esc(pt.until) : "") : "off"}</span>
        <p class="soft" style="margin-top:5px;line-height:1.45"><a href="#" data-pl="patreon" style="color:inherit">Trucker Life's Patreon</a>: <b>free</b> - the news and screenshots;
          <b>$3</b> - the new addons before everybody else and the LAB (the features still being tested);
          <b>$5</b> - the same, plus <b>25% off</b> every paid addon.${ptEarly.length ? " In early access now: " + ptEarly.map(([k, d]) => esc(k) + " (for everybody on " + esc(d) + ")").join(", ") + "." : ""}</p>
        ${pt.connected && pt.lab ? `<div style="margin-top:8px;display:flex;gap:10px;align-items:center">
          <span class="soft" style="flex:1">LAB: the features not confirmed in game yet, each off until you turn it on in Settings - ${pt.lab_on ? "<b>shown</b>" : "hidden"}</span>
          <button class="key" data-lab="${pt.lab_on ? 0 : 1}">${pt.lab_on ? "Hide the LAB" : "Show the LAB"}</button></div>` : ""}
        ${pt.connected && pt.tier !== "follower" ? `<div style="margin-top:8px;display:flex;gap:10px;align-items:center">
          <span class="soft" style="flex:1">${pt.name ? "Your Patreon name in the Supporters list: <b>" + esc(pt.name) + "</b>" : "Your Patreon name in the Supporters list: not shown"}</span>
          <button class="key" data-ptshow="${pt.name ? 0 : 1}">${pt.name ? "Hide my name" : "Show my name"}</button></div>` : ""}
        ${(pt.supporters || []).length ? `<p class="soft" style="margin-top:8px;line-height:1.45"><b>Supporters:</b>
          ${pt.supporters.map(esc).join(", ")} - thank you!</p>` : ""}
        ${pt.status ? `<p class="soft" style="margin-top:5px">${esc(pt.status)}</p>` : ""}</div>
      <button class="key" data-ad="${pt.connected ? "patreon_disconnect" : "patreon_connect"}"${pt.busy ? " disabled" : ""}>${pt.busy ? "Waiting for Patreon..." : pt.connected ? "Disconnect" : "Connect Patreon"}</button></div>` : "";
  el.innerHTML = `<div style="max-width:${view === "tiles" ? 1040 : 760}px;margin:24px auto">
    <div style="display:flex;align-items:center;gap:8px;justify-content:flex-end">${sw("tiles")}${sw("list")}</div>
    ${restart}${patreon}${paidOn ? paidHtml + freeHtml : freeHtml + paidHtml}
    ${pkgs}
    <button class="key" data-ad="install" style="margin:18px auto 0;display:block">Install an addon from a file</button>
    ${a.busy ? `<p class="soft" style="margin-top:12px;text-align:center">${esc(a.busy)}</p>` : ""}</div>
    ${addonOpen && cat.find(c => c.id === addonOpen) ? detail(cat.find(c => c.id === addonOpen)) : ""}`;
  const d = el.querySelector("[data-l]"); if (d) d.onclick = e => { e.preventDefault(); TL.send({a: "promo", what: "open", link: "discord"}); };
  // 2026-11-04 (the maintainer: "the name from Patreon, only a button: show my name on / off") - nothing is typed
  const ptShow = el.querySelector("[data-ptshow]");
  if (ptShow) ptShow.onclick = () => TL.send({a: "addon", what: "patreon_name", show: ptShow.dataset.ptshow === "1"});
  const labB = el.querySelector("[data-lab]");
  if (labB) labB.onclick = () => TL.send({a: "addon", what: "lab", on: labB.dataset.lab === "1"});
  el.querySelectorAll("[data-pl]").forEach(b => b.onclick = e => { e.preventDefault(); TL.send({a: "promo", what: "open", link: b.dataset.pl}); });
  el.querySelectorAll("[data-view]").forEach(b => b.onclick = () => { try { localStorage.setItem("v6addons", b.dataset.view); } catch (e) {} addonsPage(s); });
  el.querySelectorAll("[data-ad]").forEach(b => b.onclick = () => TL.send({a: "addon", what: b.dataset.ad, id: b.dataset.id, on: b.dataset.on === "1"}));
  el.querySelectorAll("[data-fa]").forEach(b => b.onclick = () => TL.send({a: "addon", what: "free", id: b.dataset.fa, on: b.dataset.on === "1"}));
  el.querySelectorAll("[data-fm]").forEach(b => b.onclick = () => TL.send({a: "addon", what: "module", id: b.dataset.fm, on: b.dataset.on === "1"}));
  el.querySelectorAll("[data-src]").forEach(b => b.onclick = e => { e.preventDefault(); TL.send({a: "addon", what: "source", id: b.dataset.src, i: +b.dataset.i}); });
  const show = id => { addonOpen = id; addonsPage(s); };
  el.querySelectorAll("[data-open-key]").forEach(b => b.onclick = () => show(b.dataset.openKey));
  el.querySelectorAll("[data-buy]").forEach(b => b.onclick = () => {
    TL.send({a: "addon", what: "buy", id: b.dataset.buy});
    if (b.dataset.show) show(b.dataset.buy);
  });
  const lic = (what, id) => {
    if (what === "licence_deactivate" && licConfirm !== id) { licConfirm = id; addonsPage(s); return; }
    licConfirm = null;
    TL.send({a: "addon", what, id, key: (licKey[id] || "").trim()});
  };
  el.querySelectorAll("[data-lic]").forEach(b => b.onclick = () => lic(b.dataset.lic, b.dataset.id));
  el.querySelectorAll("[data-key]").forEach(i => {
    i.oninput = () => { licKey[i.dataset.key] = i.value; };
    i.onkeydown = e => { if (e.key === "Enter") lic("licence_activate", i.dataset.key); };
  });
  el.querySelectorAll("[data-open]").forEach(c => c.onclick = e => { if (!e.target.closest("button, a, summary, input")) show(c.dataset.open); });
  el.querySelectorAll("[data-close]").forEach(c => c.onclick = e => { if (e.target === c) show(null); });
  if (!addonsPage.esc) { addonsPage.esc = true; document.addEventListener("keydown", e => { if (e.key === "Escape" && addonOpen) show(null); }); }
}
function calendarPage(s) { TL.calendarMount($("#c_cal"), s, {skin: "v6"}); }   // 0.73.98 (common/calendar.js)

// Ctrl K: pages, settings, in-game keys
let sel = 0, hits = [];
function palette(open) { $("#scrim").classList.toggle("on", open); if (open) { $("#q").value = ""; search(); setTimeout(() => $("#q").focus(), 10); } }
function search() {
  const q = $("#q").value.trim().toLowerCase(), L = TL.lang(), s = S; if (!s) return;
  hits = [];
  (s.edition === "base" ? ["shift", ...(s.map ? ["map"] : []), "calendar", "addons", "settings"] : ["shift", "wallet", "driver", "truck", "map", "addons", "settings"])
    .forEach(p => hits.push({g: "Pages", label: p === "addons" ? "Addons" : s.edition === "base" && p === "shift" ? "Dashboard" : t(p), run: () => go(p)}));
  const sch = TL.schemaData();
  if (sch) sch.features.forEach(f => {
    const pg = (sch.pages.find(p => p.id === f.page) || {}).name || "";
    hits.push({g: L === "ro" ? "Setări" : "Settings", label: f.title, sub: pg, run: () => { TLSet.open(f.id); go("settings"); }});
    f.fields.forEach(x => hits.push({g: L === "ro" ? "Setări" : "Settings", label: x.label, sub: f.title, run: () => { TLSet.open(f.id); go("settings"); }}));
  });
  if (s.edition !== "base") TL.KEYS.forEach(([k, a, en, ro]) => hits.push({g: L === "ro" ? "Taste" : "Keys", label: L === "ro" ? ro : en, sub: k, run: () => TL.send({a: "button", b: a})}));
  if (s.duty && s.duty.on) ["off", "sleeper", "on", "yard", "pc", "pretrip"].filter(x => (x !== "yard" || s.duty.yard) && (x !== "pc" || s.duty.pc) && (x !== "pretrip" || s.duty.pretrip)).forEach(x => hits.push({g: L === "ro" ? "Stare" : "Duty",
    label: s.duty.labels[x], sub: x === "pretrip" ? "⌫" : (s.duty.status === x ? "●" : ""), run: () => TL.duty(x)}));
  hits = hits.filter(h => !q || (h.label + " " + (h.sub || "")).toLowerCase().includes(q));
  sel = Math.min(sel, Math.max(0, hits.length - 1));
  let g = null, html = "";
  hits.slice(0, 14).forEach((h, i) => { if (h.g !== g) { html += `<div class="grp eyebrow">${esc(h.g)}</div>`; g = h.g; }
    html += `<div class="it ${i === sel ? "sel" : ""}" data-i="${i}"><div class="ic p-mute">${esc((h.label || "?")[0])}</div><div>${esc(h.label)}</div><div class="r mute">${esc(h.sub || "")}</div></div>`; });
  $("#res").innerHTML = html;
  $$("#res .it").forEach(e => e.onclick = () => { hits[+e.dataset.i].run(); palette(false); });
}
$("#cmdk").onclick = () => palette(true);
$("#q").oninput = () => { sel = 0; search(); };
$("#scrim").onclick = e => { if (e.target.id === "scrim") palette(false); };
document.addEventListener("keydown", e => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); palette(!$("#scrim").classList.contains("on")); }
  if (!$("#scrim").classList.contains("on")) return;
  if (e.key === "Escape") palette(false);
  if (e.key === "ArrowDown") { sel = Math.min(sel + 1, hits.length - 1); search(); }
  if (e.key === "ArrowUp") { sel = Math.max(sel - 1, 0); search(); }
  if (e.key === "Enter" && hits[sel]) { hits[sel].run(); palette(false); }
});

// 0.74.26: a page that must fit the window scales down to it (never a scroll bar; the window has a minimum size)
const FIT = new Set(["shift", "wallet", "driver", "truck", "fleet", "calendar"]);   // the Addons catalog scrolls (the maintainer 2026-11-02)
function fitPage() {
  const pg = document.querySelector(".page.on"), mn = document.querySelector("main");
  if (!pg || !mn) return;
  pg.classList.toggle("fit", FIT.has(page));
  if (!FIT.has(page)) { pg.style.zoom = ""; return; }
  pg.style.zoom = "1";
  const cs = getComputedStyle(mn), availH = mn.clientHeight - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom);
  const need = pg.scrollHeight;
  const k = need > availH + 1 ? Math.max(0.5, availH / need) : 1;
  pg.style.zoom = k < 1 ? String(Math.floor(k * 1000) / 1000) : "";
}
addEventListener("resize", () => requestAnimationFrame(fitPage));

let shown = 0;
function toast(s) {
  const m = (s.messages || []).filter(x => x.at > shown).pop(); if (!m) return;
  shown = m.at; const el = $("#toast"); el.textContent = m.text; el.style.borderColor = m.style === "bad" ? "var(--hot)" : m.style === "good" ? "var(--go)" : "";
  el.classList.add("on"); clearTimeout(el._t); el._t = setTimeout(() => el.classList.remove("on"), 4500);
}
function render(s) {
  if (!TL.mapAllowed(s)) { const el = $("#m_map"); if (el?._map) { el.innerHTML = ""; el._map = null; }
    if (page === "map") { S = s; go("shift"); return; } }
  S = s; document.documentElement.lang = s.lang; header(s); toast(s);
  if (BASE() && BASE_GONE.includes(page)) { go("shift"); return; }
  ({shift, wallet, driver, truck, map: mapPage, calendar: calendarPage, fleet: fleetPage, addons: addonsPage, settings})[page](s);
  fitPage();
}
TL.start(render);
go(page);
})();
