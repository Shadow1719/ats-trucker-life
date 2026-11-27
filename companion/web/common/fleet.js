// 0.74.11 Fleet F1 (docs/plan/FLEET_ROADMAP.md): the game's own fleet - the same drivers, trucks and garages as the
// vanilla Company menu ("My Drivers"), read from the newest save, with the game's own per-day log. Read-only.
// One component for every skin: TL.fleetMount(el, s, {skin}). Data: /api/fleet (fleet_snapshot.py).
(() => {
const st = {data: null, at: 0, busy: false, sel: null, win: "7"};
const esc = TL.esc;
const usd = v => v == null ? "–" : (v < 0 ? "−$" : "$") + Math.round(Math.abs(v)).toLocaleString("en-US");
const pm = v => v == null ? "N/A" : (v < 0 ? "−$" : "$") + Math.abs(v).toFixed(2);
const mi = km => km == null ? "–" : Math.round(km / 1.609344).toLocaleString("en-US");
const SK = [["adr", "ADR / hazmat"], ["long_dist", "Long distance"], ["heavy", "Heavy cargo"], ["fragile", "Fragile"],
  ["urgent", "Just in time"], ["mechanical", "Ecodriving"]];

async function load(redraw) {
  if (st.busy) return;
  st.busy = true;
  try {
    const k = TL.token || "";
    const r = await fetch(`/api/fleet?k=${encodeURIComponent(k)}`, {cache: "no-store"});
    st.data = await r.json();
  } catch (e) { st.data = {error: String(e)}; }
  st.at = Date.now(); st.busy = false;
  redraw();
}

function skills(sk) {
  return `<div class="fsk">${SK.map(([k, l]) => `<div class="r"><span>${l}</span><i>${[0, 1, 2, 3, 4, 5]
    .map(n => `<b class="${n < (sk[k] || 0) ? "on" : ""}"></b>`).join("")}</i></div>`).join("")}</div>`;
}

function detail(d, data) {
  if (!d) return `<p class="mu">Pick a driver.</p>`;
  const L = d.log || {};
  const days = (d.days || []).slice().reverse();
  return `<div class="eb">${d.player ? "You" : "Driver"}</div><h3>${esc(d.name)}</h3>
    <div class="sub">${esc(d.garage || "no garage")}${d.truck ? " · " + esc(d.truck) : ""}${d.policy ? " · training: " + esc(d.policy.replace("_", " ")) : ""}</div>
    <div class="fk"><div><span>Profit / mile</span><b>${pm(L.per_mile)}</b></div>
      <div><span>Profit / day</span><b>${usd(L.per_day)}</b></div><div><span>Miles</span><b>${mi(L.distance_km)}</b></div>
      <div><span>XP</span><b>${d.xp == null ? "–" : d.xp.toLocaleString("en-US")}</b></div></div>
    ${skills(d.skills || {})}
    <div class="eb" style="margin-top:12px">The game's log · last ${days.length} entries</div>
    <table class="fdl"><tr><th>Day</th><th>Miles</th><th>Revenue</th><th>Wage</th><th>Fuel</th><th>Maint.</th></tr>
      ${days.map(x => `<tr><td>${x.day ?? "–"}</td><td>${mi(x.distance_km)}</td><td class="pos">${usd(x.revenue)}</td><td>${usd(x.wage)}</td><td>${usd(x.fuel)}</td><td>${usd(x.maintenance)}</td></tr>`).join("")
        || `<tr><td colspan="6" class="mu">Nothing logged yet.</td></tr>`}</table>
    <p class="mu sm">Hiring, dismissing, relocating and training stay in the game's Company menu - Trucker Life reads the
      result from the next save. Real pay and real costs come in F2.</p>`;
}

TL.fleetMount = function (el, s, opt = {}) {
  if (!el) return;
  const redraw = () => TL.fleetMount(el, TL.state || s, opt);
  if ((!st.data || Date.now() - st.at > 20000) && !st.busy) load(redraw);
  const d = st.data;
  if (!d) { el.innerHTML = `<div class="tlf ${opt.skin || ""}"><p class="mu" style="padding:20px">Loading the fleet…</p></div>`; return; }
  const sig = [st.at, st.sel, st.win, opt.skin].join("|");
  if (el._flSig === sig && el.firstChild) return;
  el._flSig = sig;
  if (d.error) { el.innerHTML = `<div class="tlf ${opt.skin || ""}"><div class="fc"><h2>Fleet</h2><p class="mu">${esc(d.error)}</p></div></div>`; return; }
  const drv = d.drivers || [];
  if (!st.sel || !drv.find(x => x.id === st.sel)) st.sel = (drv.find(x => !x.player) || drv[0] || {}).id;
  const sel = drv.find(x => x.id === st.sel);
  const when = d.save_mtime ? new Date(d.save_mtime * 1000).toLocaleTimeString("en-US", {hour: "2-digit", minute: "2-digit"}) : "";
  el.innerHTML = `<div class="tlf ${opt.skin || ""}">
    <div class="fmain">
      <div class="fc fh"><div><h2>Fleet</h2><div class="sub">${esc(d.profile || "")}${d.hq ? " · HQ " + esc(d.hq) : ""} · read from ${esc(d.save || "")} ${when}
        <span class="chip">read-only · F1</span></div></div>
        <div class="fm"><span>Bank</span><b>${usd(d.money)}</b>${d.loans ? `<span class="mu">loans ${usd(d.loans)}</span>` : ""}</div></div>
      ${(d.alerts || []).length ? `<div class="fc fal"><div class="eb">Needs you · ${d.alerts.length}</div>${d.alerts.map(a => `<div class="al al-${a.level}">
        <b>${esc(a.who)}</b> ${esc(a.text)}<div class="mu sm">${esc(a.fix)}</div></div>`).join("")}</div>` : ""}
      <div class="fg">${(d.garages || []).map(g => `<div class="fc gar"><div class="eb">${g.city === d.hq ? "HQ · " : ""}Garage</div><h4>${esc(g.city)}</h4>
        <div class="mu sm">${g.trucks} trucks · ${g.drivers} drivers · ${g.trailers} trailers · size ${g.size}</div>
        <div class="kv"><span>Profit / day</span><b>${usd(g.log.per_day)}</b></div><div class="kv"><span>Productivity</span><b>${Math.round((g.productivity || 0) * 100)}%</b></div></div>`).join("")
        || `<div class="fc"><p class="mu">No garage yet.</p></div>`}</div>
      <div class="fc"><div class="fth"><div class="eb">My drivers · ${drv.length}</div>
        <div class="fw">${["7", "30", "90"].map(w => `<a data-w="${w}" class="${st.win === w ? "on" : ""}">${w} days</a>`).join("")}</div></div>
        <table class="ft"><tr><th>#</th><th>Name</th><th>Truck</th><th>Garage</th><th>XP</th><th>Miles</th><th>Profit</th><th>$ / mile</th><th>Days worked</th></tr>
        ${drv.map((x, i) => { const h = (x.hist || {})[st.win] || {}; return `<tr data-id="${esc(x.id)}" class="${x.id === st.sel ? "sel" : ""}"><td>${i + 1}</td><td>${x.player ? "● " : ""}${esc(x.name)}</td>
          <td>${esc(x.truck || "–")}</td><td>${esc(x.garage || "–")}</td><td>${x.xp == null ? "–" : x.xp.toLocaleString("en-US")}</td><td>${mi(h.distance_km)}</td>
          <td class="${(h.profit || 0) < 0 ? "neg" : ""}">${usd(h.profit)}</td><td>${pm(h.per_mile)}</td><td>${h.active_days ?? "–"}${h.covered && h.covered < +st.win ? `<span class="mu"> / ${h.covered} kept</span>` : ""}</td></tr>`; }).join("")}</table>
        <p class="mu sm">The game keeps only its last days; Trucker Life keeps every day it has seen since the Fleet page was first read.</p></div>
      <div class="fc"><div class="eb">Trucks · ${(d.trucks || []).length}</div>
        <table class="ft"><tr><th>Plate</th><th>Model</th><th>Garage</th><th>Odometer</th><th>Engine</th><th>Chassis</th><th>Cabin</th><th>$ / mile</th></tr>
        ${(d.trucks || []).map(t => `<tr><td>${esc(t.plate || "–")}</td><td>${esc((t.model || "").replace(".", " "))}</td><td>${esc(t.garage || "–")}</td>
          <td>${mi(t.odometer_km)} mi</td><td>${t.wear.engine}%</td><td>${t.wear.chassis}%</td><td>${t.wear.cabin}%</td>
          <td>${pm(t.log.per_mile)}</td></tr>`).join("")}</table></div>
    </div>
    <div class="fc fd">${detail(sel, d)}</div></div>`;
  el.querySelectorAll(".ft tr[data-id]").forEach(r => r.onclick = () => { st.sel = r.dataset.id; redraw(); });
  el.querySelectorAll(".fw a[data-w]").forEach(a => a.onclick = () => { st.win = a.dataset.w; el._flSig = ""; redraw(); });
};
})();
