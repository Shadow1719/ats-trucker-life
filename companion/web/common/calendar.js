// 0.73.98: the game calendar ('s design, approved): past days = what was RECORDED, future days = ESTIMATES
// (market projection, climate normal) - never confused: estimates are hatched, dashed and marked "≈ EST.".
// One component for every skin: TL.calendarMount(el, s, {skin}). The month comes from /api/calendar (calendar_view.py).
(() => {
const st = {ym: null, sel: null, data: null, at: 0, busy: false, err: "", wtab: "temp", unit: "C"};   // kept across re-renders (v7 redraws every second)
const RO = () => TL.lang() === "ro";
try { if (localStorage.getItem("tl_unit") === "F") st.unit = "F"; } catch (e) { /* no storage: °C */ }
const W = (en, ro) => RO() ? ro : en;
const MON = [["MON", "LUN"], ["TUE", "MAR"], ["WED", "MIE"], ["THU", "JOI"], ["FRI", "VIN"], ["SAT", "SÂM"], ["SUN", "DUM"]];
const LVL = {dead: ["Dead", "Mort"], slow: ["Slow", "Lent"], normal: ["Normal", "Normal"], good: ["Good", "Bun"]};
const SKY = {clear: "☼", cloudy: "☁", fog: "≋", rain: "☂", snow: "❄", storm: "⚡"};
const usd = c => "$" + Math.round(Math.abs(c) / 100).toLocaleString("en-US");
const esc = TL.esc;

function ym(d) { return d.slice(0, 7); }
function shift(m, k) { let [y, mo] = m.split("-").map(Number); mo += k; while (mo < 1) { mo += 12; y--; } while (mo > 12) { mo -= 12; y++; }
  return `${y}-${String(mo).padStart(2, "0")}`; }

async function load(m, redraw) {
  if (st.busy) return;
  st.busy = true;
  try {
    const k = TL.token || "";
    const r = await fetch(`/api/calendar?k=${encodeURIComponent(k)}&m=${encodeURIComponent(m || "")}`, {cache: "no-store"});
    const d = await r.json();
    if (d.error) st.err = d.error; else { st.data = d; st.err = ""; st.ym = `${d.year}-${String(d.month).padStart(2, "0")}`;
      if (!st.sel || ym(st.sel) !== st.ym) st.sel = (d.today && ym(d.today) === st.ym) ? d.today : `${st.ym}-01`; }
  } catch (e) { st.err = String(e); }
  st.at = Date.now(); st.busy = false;
  redraw();
}

// 0.74.10: weather icons (own SVG, one style for every skin; colours from the skin's ink / accents)
const SUN = `<circle cx="16" cy="16" r="6" fill="#FFC23D"/><g stroke="#FFC23D" stroke-width="2" stroke-linecap="round">${
  [0, 45, 90, 135, 180, 225, 270, 315].map(a => { const r = a * Math.PI / 180;
    return `<line x1="${16 + 9 * Math.cos(r)}" y1="${16 + 9 * Math.sin(r)}" x2="${16 + 12 * Math.cos(r)}" y2="${16 + 12 * Math.sin(r)}"/>`; }).join("")}</g>`;
const CLOUD = (y = 0, c = "#B9C2D0") => `<path d="M9 ${24 + y}h15a5 5 0 0 0 0-10a7 7 0 0 0-13-2a5 5 0 0 0-2 12z" fill="${c}"/>`;
function icon(sky, code) {
  let g;
  if (sky === "clear" && code !== 1) g = SUN;
  else if (sky === "clear" || code === 2 || sky === "partly") g = `<g transform="translate(-5,-5) scale(.8)">${SUN}</g>` + CLOUD(2);
  else if (sky === "cloudy") g = CLOUD(-2, "#9AA4B4") + CLOUD(3);
  else if (sky === "fog") g = CLOUD(-5) + `<g stroke="#9AA4B4" stroke-width="2" stroke-linecap="round"><line x1="6" y1="24" x2="26" y2="24"/><line x1="9" y1="28" x2="23" y2="28"/></g>`;
  else if (sky === "rain") g = CLOUD(-4) + `<g stroke="#5AA9FF" stroke-width="2" stroke-linecap="round"><line x1="11" y1="24" x2="9" y2="29"/><line x1="17" y1="24" x2="15" y2="29"/><line x1="23" y1="24" x2="21" y2="29"/></g>`;
  else if (sky === "snow") g = CLOUD(-4) + `<g fill="#DDEBFF"><circle cx="10" cy="26" r="1.8"/><circle cx="16" cy="29" r="1.8"/><circle cx="22" cy="26" r="1.8"/></g>`;
  else if (sky === "storm") g = CLOUD(-4, "#7D8696") + `<path d="M17 20l-5 7h4l-2 5l6-8h-4l2-4z" fill="#FFC23D"/>`;
  else g = SUN;
  return `<svg class="wxi" viewBox="0 0 32 32" aria-hidden="true">${g}</svg>`;
}
// a climate normal has no sky: the likeliest one
function skyOf(wx) {
  if (!wx) return null;
  if (wx.sky) return wx.sky;
  if ((wx.snow_pct || 0) >= 35) return "snow";
  if ((wx.thunder_pct || 0) >= 30) return "storm";
  if ((wx.wet_pct || 0) >= 45) return "rain";
  if ((wx.clear_pct || 0) >= 45) return "clear";
  return "partly";
}

// 0.74.10 (the maintainer: "something like this" - a Google-style weather card): now, a chart (temperature / precipitation /
// wind) over the next game days, and the days with their icon and high / low. The real forecast where the truck is.
const tC = c => c == null ? "–" : Math.round(st.unit === "F" ? c * 9 / 5 + 32 : c);
const sp = k => k == null ? "–" : st.unit === "F" ? `${Math.round(k / 1.609)} mph` : `${Math.round(k)} km/h`;
function dayName(iso, today) {
  return today ? W("Today", "Azi") : new Date(iso + "T12:00:00").toLocaleDateString(RO() ? "ro-RO" : "en-US", {weekday: "short"});
}
function chart(ser, today) {
  if (!ser.length) return `<p class="mu sm" style="padding:8px 0">${W("No hourly forecast here (offline, or no city yet).", "Fără prognoză pe ore aici.")}</p>`;
  const val = x => st.wtab === "temp" ? (x.temp == null ? null : (st.unit === "F" ? x.temp * 9 / 5 + 32 : x.temp))
    : st.wtab === "wind" ? (x.wind == null ? null : (st.unit === "F" ? x.wind / 1.609 : x.wind)) : x.pprob;
  const vs = ser.map(val), ok = vs.filter(v => v != null);
  if (!ok.length) return "";
  const Wd = 360, H = 88, top = 18, bot = 18;
  let lo = Math.min(...ok), hi = Math.max(...ok);
  if (st.wtab === "rain") { lo = 0; hi = 100; } else if (hi - lo < 6) { const m = (hi + lo) / 2; lo = m - 3; hi = m + 3; }
  const X = i => 8 + i * (Wd - 16) / Math.max(1, ser.length - 1), Y = v => top + (1 - (v - lo) / (hi - lo || 1)) * (H - top - bot);
  const col = {temp: "#F5B82E", rain: "#5AA9FF", wind: "#9AD06A"}[st.wtab];
  const pts = vs.map((v, i) => v == null ? null : [X(i), Y(v)]).filter(Boolean);
  const line = pts.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join(" ");
  const area = `${line} L${pts[pts.length - 1][0].toFixed(1)} ${H - bot} L${pts[0][0].toFixed(1)} ${H - bot} Z`;
  let lab = "";
  vs.forEach((v, i) => { if (v != null && i % 4 === 0) lab += `<text x="${X(i)}" y="${Y(v) - 5}" text-anchor="middle" class="cv">${Math.round(v)}${st.wtab === "rain" ? "%" : ""}</text>`; });
  const day0 = Math.floor(ser[0].gt / 1440);                 // game days from today: the day names under the chart
  const firstNew = ser.findIndex((x, i) => i && Math.floor(x.gt / 1440) !== Math.floor(ser[i - 1].gt / 1440));
  ser.forEach((x, i) => { const k = Math.floor(x.gt / 1440) - day0;
    if (today && ((i === 0 && (firstNew < 0 || firstNew >= 3)) || (i && k !== Math.floor(ser[i - 1].gt / 1440) - day0))) {
      const iso = new Date(new Date(today + "T12:00:00").getTime() + k * 864e5).toISOString().slice(0, 10);
      lab += `<line x1="${X(i)}" y1="${top - 4}" x2="${X(i)}" y2="${H - bot}" class="cg"/><text x="${X(i) + 3}" y="${H - 4}" class="cx">${esc(dayName(iso, k === 0))}</text>`; } });
  return `<svg class="wch" viewBox="0 0 ${Wd} ${H}"><path d="${area}" fill="${col}" fill-opacity=".18"/>
    <path d="${line}" fill="none" stroke="${col}" stroke-width="2"/>${lab}</svg>`;
}
function weatherCard(data) {
  const o = data.outlook || [], n = data.wx_now, ser = data.wx_series || [];
  if (!o.length && !n) return "";
  const unit = `<div class="wu"><a data-u="C" class="${st.unit === "C" ? "on" : ""}">°C</a>|<a data-u="F" class="${st.unit === "F" ? "on" : ""}">°F</a></div>`;
  let h = `<div class="wxc">`;
  if (n) h += `<div class="wn">${icon(n.sky, n.code)}<div class="wt">${tC(n.temp)}</div>${unit}
      <div class="wm">${W("Precipitation", "Precipitații")}: ${n.pprob ?? "–"}%<br>${W("Humidity", "Umiditate")}: ${n.hum ?? "–"}%<br>${W("Wind", "Vânt")}: ${sp(n.wind)}</div>
      <div class="wr"><b>${W("Weather", "Vremea")}</b><span>${esc(data.where || "")}</span><span>${esc(RO() ? n.ro : n.en)}</span></div></div>
    <div class="wtb">${[["temp", W("Temperature", "Temperatură")], ["rain", W("Precipitation", "Precipitații")], ["wind", W("Wind", "Vânt")]]
      .map(([k, l]) => `<a data-t="${k}" class="${st.wtab === k ? "on" : ""}">${l}</a>`).join("")}</div>${chart(ser, data.today)}`;
  else h += `<div class="wr0"><b>${W("Weather", "Vremea")}</b><span class="mu">${esc(data.where || "")}${data.where ? " · " : ""}${W("climate normals - no live forecast now", "norme climatice - fără prognoză live acum")}</span>${unit}</div>`;
  h += `<div class="wds">${o.map(x => { const w = x.wx;
    return `<div class="wd2 ${x.date === st.sel ? "sel" : ""} ${w && w.kind !== "forecast" ? "clim" : ""} ${w && w.freezing ? "frz" : ""}" data-d="${x.date}"
      title="${w ? esc(w.kind === "forecast" ? (w.en || "") + (w.pprob != null ? ` · ${w.pprob}%` : "") : W("Climate normal", "Normă climatică")) : ""}">
      <div class="on">${esc(dayName(x.date, x.today))}</div>${w ? icon(skyOf(w), w.code) : ""}
      <div class="ot">${w && w.high_c != null ? `<b>${tC(w.high_c)}°</b> ${tC(w.low_c)}°` : "–"}</div></div>`; }).join("")}</div></div>`;
  return h;
}

function cell(d) {
  const est = d.state === "estimate", today = d.state === "today";
  let lines = "";
  if (d.state === "recorded" || today) {
    if (d.jobs) lines += `<div class="ln">${d.jobs} ${W(d.jobs > 1 ? "deliveries" : "delivery", d.jobs > 1 ? "livrări" : "livrare")}</div>`;
    if (d.n) lines += `<div class="ln ${d.net >= 0 ? "pos" : "neg"}">${d.net >= 0 ? "+" : "−"}${usd(d.net)} net</div>`;
    else if (today) lines += `<div class="ln mu">${W("Open day", "Zi în curs")}</div>`;
  }
  if (est || today) {
    if (d.wx && est) lines += `<div class="ln wl ${d.wx.freezing ? "neg" : "mu"}">${icon(skyOf(d.wx), d.wx.code)}${d.wx.high_c}° / ${d.wx.low_c}°${d.wx.freezing ? " ❄" : ""}</div>`;
    if (d.market) lines += `<div class="ln mk m-${d.market.level}">${est ? "≈ " : ""}${W(...LVL[d.market.level] || [d.market.level, d.market.level])}</div>`;
  }
  if ((d.log || []).length) lines += `<div class="ln mu">✎ ${d.log.length} ${W(d.log.length > 1 ? "notes" : "note", d.log.length > 1 ? "note" : "notă")}</div>`;
  (d.events || []).slice(0, 1).forEach(e => { lines += `<div class="ln ev">• ${esc(e)}</div>`; });
  if (d.weekend && !(d.events || []).length) lines += `<div class="ln mu">• ${W("Weekend", "Weekend")}</div>`;
  const mark = today ? `<span class="mk2">✓</span>` : d.state === "recorded" && d.n ? `<span class="mk2">✓</span>` : est ? `<span class="est">≈ EST.</span>` : "";
  return `<div class="c s-${d.state} ${d.in_month ? "" : "out"} ${d.date === st.sel ? "sel" : ""}" data-d="${d.date}">
    <div class="dn"><b class="${today ? "td" : ""}">${d.day}</b>${mark}</div>${lines}</div>`;
}

function detail(d, data) {
  if (!d) return "";
  const dt = new Date(d.date + "T12:00:00");
  const name = dt.toLocaleDateString(RO() ? "ro-RO" : "en-US", {weekday: "long", month: "short", day: "numeric"});
  const est = d.state === "estimate", far = d.state === "far";
  let h = `<span class="badge ${est || far ? "b-est" : "b-rec"}">${est || far ? "≈ " + W("ESTIMATED", "ESTIMAT") : "✓ " + W("RECORDED", "ÎNREGISTRAT") + (d.state === "today" ? W(" · SO FAR", " · PÂNĂ ACUM") : "")}</span>
    <h3>${esc(name)}</h3><div class="sub">${d.date.slice(0, 4)}${(d.events || []).length ? " · " + d.events.map(esc).join(" · ") : ""}${d.weekend ? " · " + W("Weekend", "Weekend") : ""}</div>`;
  if (d.state === "recorded" || d.state === "today") {
    if (!d.n && !(d.log || []).length) h += `<div class="sec"><p class="mu">${W("Nothing recorded for this day.", "Nimic înregistrat în ziua asta.")}</p></div>`;
    else if (d.n) {
      h += `<div class="sec"><div class="eb">${W("Daily balance · gameplay", "Bilanțul zilei · joc")}</div>
        <div class="bigv ${d.net >= 0 ? "pos" : "neg"}">${d.net >= 0 ? "+" : "−"}${usd(d.net)}</div>
        <div class="kv"><span>${W("Income", "Venit")}</span><b>${usd(d.earned)}</b></div>
        <div class="kv"><span>${W("Expenses", "Cheltuieli")}</span><b>−${usd(d.spent)}</b></div>
        <div class="mu sm">${Object.entries(d.by_cat || {}).sort((a, b) => b[1] - a[1]).map(([c, v]) => `${esc((TL.CAT?.[c] || [c, c])[RO() ? 1 : 0])} ${usd(v)}`).join(" · ")}</div></div>`;
      h += `<div class="sec"><div class="eb">${W("Recorded", "Înregistrat")}</div>${d.entries.map(e => `<div class="ev2"><span class="tm">${esc(e.time)}</span>
        <span>${esc(e.note || (TL.CAT?.[e.cat] || [e.cat])[0])}${e.where ? `<i> · ${esc(e.where)}</i>` : ""}</span><b class="${e.income ? "pos" : ""}">${e.income ? "+" : "−"}${usd(e.cents)}</b></div>`).join("")}</div>`;
    }
  }
  if ((d.log || []).length) {                                  // 0.73.99: the day log (Settings > Calendar)
    const IC = {road: "⛟", pretrip: "✓", job: "▣", money: "$", rest: "☾", needs: "☕", weather: "☂", cb: "📻", game: "⚙"};
    h += `<div class="sec"><div class="eb">${W("Day log", "Jurnalul zilei")} · ${d.log.length}</div>${d.log.map(x => `<div class="ev2 lg2 st-${esc(x.style)}"><span class="tm">${esc(x.time)}</span>
      <span>${IC[x.kind] || "•"} ${esc(x.text)}</span><b></b></div>`).join("")}</div>`;
  }
  if (d.market || d.wx) {
    h += `<div class="sec">`;
    if (d.wx && d.wx.kind === "forecast") h += `<div class="eb">${W("Forecast · real, at the truck", "Prognoză · reală, la camion")}</div>
      <div class="kv"><span class="wl">${icon(skyOf(d.wx), d.wx.code)} ${esc(RO() ? d.wx.ro : d.wx.en)}</span><b>${d.wx.high_c}° / ${d.wx.low_c}°C</b></div>
      ${d.wx.pprob != null ? `<div class="kv"><span>${W("Chance of precipitation", "Șansă de precipitații")}</span><b>${d.wx.pprob}%</b></div>` : ""}
      ${d.wx.mm ? `<div class="kv"><span>${W("Precipitation", "Precipitații")}</span><b>${d.wx.mm} mm</b></div>` : ""}
      <div class="kv"><span>${W("Wind / gusts", "Vânt / rafale")}</span><b>${d.wx.wind_kmh} / ${d.wx.gust_kmh} km/h</b></div>
      ${d.wx.freezing ? `<p class="sm neg">❄ ${W("Near or below freezing with precipitation: icy roads possible.", "Aproape sau sub zero cu precipitații: posibil polei.")}</p>` : ""}
      <p class="mu sm">${W("The real hourly forecast where the truck is now, on the game clock (one game day ≈ 76 real minutes).", "Prognoza reală pe ore unde e camionul acum, pe ceasul jocului (o zi de joc ≈ 76 de minute reale).")}</p>`;
    else if (d.wx) h += `<div class="eb">${W("Climate normal", "Normă climatică")} · ${esc(d.wx.station || data.station || "")}</div>
      <div class="kv"><span>${W("High / low", "Max / min")}</span><b>${d.wx.high_c}° / ${d.wx.low_c}°C</b></div>
      <div class="kv"><span>${W("Wet days", "Zile cu precipitații")}</span><b>${d.wx.wet_pct}%</b></div>
      ${d.wx.snow_pct ? `<div class="kv"><span>${W("Snow", "Zăpadă")}</span><b>${d.wx.snow_pct}%</b></div>` : ""}
      ${d.wx.thunder_pct ? `<div class="kv"><span>${W("Thunder", "Furtună")}</span><b>${d.wx.thunder_pct}%</b></div>` : ""}
      <p class="mu sm">${W("The month's average for this region - not a forecast.", "Media lunii pentru regiune - nu e prognoză.")}</p>`;
    if (d.market) h += `<div class="eb" style="margin-top:12px">${d.market.rolled ? W("Market today", "Piața azi") : W("Market · projected", "Piața · proiecție")}</div>
      <div class="kv"><span>${W("Level", "Nivel")}</span><b class="m-${d.market.level}">${d.market.rolled ? "" : "≈ "}${W(...LVL[d.market.level] || [d.market.level, d.market.level])}</b></div>
      <p class="mu sm">${d.market.rolled ? W("The day the market model rolled for this session.", "Ziua aleasă de modelul pieței pentru sesiunea asta.")
        : W("From the market's odds and the weekday pattern - not job offers.", "Din șansele pieței și tiparul zilelor - nu oferte de curse.")}</p>`;
    h += `</div>`;
    if (est) {
      const nx = (data.days || []).find(x => x.date > d.date && x.state === "estimate" && x.market && x.market.level === "good")
        || (data.days || []).find(x => x.date > d.date && x.state === "estimate" && x.market && x.market.level === "normal" && !x.weekend);
      if (nx) h += `<div class="sec"><div class="eb">${W("Next estimated opportunity", "Următoarea oportunitate estimată")}</div><p>${esc(nx.date)} · ${W(...LVL[nx.market.level])}</p></div>`;
    }
  }
  if (far) h += `<div class="sec"><p class="mu">${W("Too far ahead for an estimate.", "Prea departe pentru o estimare.")}</p></div>`;
  return h;
}

TL.calendarMount = function (el, s, opt = {}) {
  if (!el) return;
  const redraw = () => TL.calendarMount(el, TL.state || s, opt);
  const want = st.ym || (s.game?.date ? ym(s.game.date) : "");
  if ((!st.data || Date.now() - st.at > 30000) && !st.busy) load(want, redraw);
  const d = st.data;
  if (!d) { el.innerHTML = `<div class="tlc ${opt.skin || ""}"><p class="mu" style="padding:20px">${st.err ? esc(st.err) : W("Loading the calendar…", "Se încarcă calendarul…")}</p></div>`; return; }
  const sig = [st.at, st.sel, TL.lang(), opt.skin].join("|");
  if (el._calSig === sig && el.firstChild) return;            // nothing new: keep the page (and its scroll) as it is
  el._calSig = sig;
  const sel = d.days.find(x => x.date === st.sel) || d.days.find(x => x.state === "today");
  el.innerHTML = `<div class="tlc ${opt.skin || ""}"><div class="cal">
      <div class="hd"><div><h2>${esc(d.title)}</h2><div class="sub">${W("Game calendar", "Calendarul jocului")}${d.station ? " · " + esc(d.station) : ""}</div></div>
        <div class="nv"><button data-n="today">${W("Today", "Azi")}</button><button data-n="-1">←</button><button data-n="1">→</button></div></div>
      <div class="lg"><span><i class="k-rec"></i>✓ ${W("Recorded", "Înregistrat")}</span><span><i class="k-est"></i>≈ ${W("Estimated", "Estimat")}</span><span>• ${W("Calendar event", "Eveniment")}</span></div>
      <div class="gr">${MON.map(m => `<div class="wd">${W(...m)}</div>`).join("")}${d.days.map(cell).join("")}</div>
      <div class="ft"><span>${W("Past & today: recorded activity only", "Trecut și azi: doar ce s-a înregistrat")}</span><span>${W("Future: estimates", "Viitor: estimări")}</span></div>
    </div><div class="side">${weatherCard(d)}<div class="dt">${detail(sel, d)}</div></div></div>`;
  if (opt.skin === "v6") {                                    // 0.74.10 (the maintainer): the whole calendar on the page, no scroll
    const fit = () => { const top = el.getBoundingClientRect().top; if (top > 0) el.firstChild.style.height = Math.max(420, innerHeight - top - 18) + "px"; };
    fit();
    if (!el._calFit) { el._calFit = true; addEventListener("resize", () => { if (el.firstChild) fit(); }); }
    el.firstChild.classList.add("fit");
  }
  el.querySelectorAll(".wtb a[data-t]").forEach(a => a.onclick = () => { st.wtab = a.dataset.t; el._calSig = ""; redraw(); });
  el.querySelectorAll(".wu a[data-u]").forEach(a => a.onclick = () => { st.unit = a.dataset.u; try { localStorage.setItem("tl_unit", st.unit); } catch (e) { /* no storage */ } el._calSig = ""; redraw(); });
  el.querySelectorAll(".c[data-d], .wd2[data-d]").forEach(c => c.onclick = () => { st.sel = c.dataset.d; if (ym(st.sel) !== st.ym) load(ym(st.sel), redraw); else redraw(); });
  el.querySelectorAll(".nv button").forEach(b => b.onclick = () => {
    const n = b.dataset.n;
    if (n === "today") { st.sel = d.today; load(d.today ? ym(d.today) : "", redraw); }
    else load(shift(st.ym, Number(n)), redraw);
  });
};
})();
